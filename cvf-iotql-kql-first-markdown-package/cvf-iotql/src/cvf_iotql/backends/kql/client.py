"""Small typed HTTP client for the local Kusto emulator's v1 REST API."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Protocol, cast
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import uuid4

from cvf_iotql.backends.base import BackendError, BackendErrorCode, QueryResult


@dataclass(frozen=True, slots=True)
class HttpRequest:
    """Transport-neutral HTTP request used for dependency injection."""

    url: str
    body: bytes
    headers: Mapping[str, str]
    timeout_seconds: float


@dataclass(frozen=True, slots=True)
class HttpResponse:
    """Transport-neutral HTTP response."""

    status: int
    headers: Mapping[str, str]
    body: bytes


class HttpTransport(Protocol):
    """Minimal transport contract required by the Kusto client."""

    def post(self, request: HttpRequest) -> HttpResponse:
        """Send one POST request."""


class UrllibTransport:
    """Standard-library HTTP transport with normalized connection errors."""

    def post(self, request: HttpRequest) -> HttpResponse:
        http_request = Request(
            request.url,
            data=request.body,
            headers=dict(request.headers),
            method="POST",
        )
        try:
            with urlopen(http_request, timeout=request.timeout_seconds) as response:
                headers = {
                    name.lower(): value for name, value in response.headers.items()
                }
                return HttpResponse(
                    status=response.status,
                    headers=headers,
                    body=response.read(),
                )
        except HTTPError as error:
            headers = {name.lower(): value for name, value in error.headers.items()}
            return HttpResponse(
                status=error.code,
                headers=headers,
                body=error.read(),
            )
        except TimeoutError as error:
            raise BackendError(
                BackendErrorCode.TIMEOUT,
                f"Kusto request timed out after {request.timeout_seconds:g} seconds",
                retryable=True,
            ) from error
        except URLError as error:
            if isinstance(error.reason, TimeoutError):
                raise BackendError(
                    BackendErrorCode.TIMEOUT,
                    f"Kusto request timed out after {request.timeout_seconds:g} seconds",
                    retryable=True,
                ) from error
            reason = _single_line(str(error.reason))
            raise BackendError(
                BackendErrorCode.UNAVAILABLE,
                f"Kusto endpoint unavailable at {request.url}: {reason}",
                retryable=True,
            ) from error
        except OSError as error:
            reason = _single_line(str(error))
            raise BackendError(
                BackendErrorCode.UNAVAILABLE,
                f"Kusto endpoint unavailable at {request.url}: {reason}",
                retryable=True,
            ) from error


@dataclass(frozen=True, slots=True)
class KustoTable:
    """One rectangular table decoded from a v1 Kusto response."""

    name: str
    columns: tuple[str, ...]
    rows: tuple[Mapping[str, object], ...]


@dataclass(frozen=True, slots=True)
class ParsedResponse:
    """All decoded tables plus the request correlation identifier."""

    tables: tuple[KustoTable, ...]
    request_id: str


@dataclass(slots=True)
class KustoHttpClient:
    """Unauthenticated client restricted to a configured local emulator."""

    endpoint: str
    default_timeout_seconds: float
    transport: HttpTransport = field(default_factory=UrllibTransport)

    def management(
        self,
        command: str,
        *,
        database: str | None = None,
        timeout_seconds: float | None = None,
    ) -> QueryResult:
        """Execute one trusted management command."""
        response = self._post(
            path="/v1/rest/mgmt",
            csl=command,
            database=database,
            timeout_seconds=timeout_seconds,
            properties=None,
            read_only=False,
        )
        return _primary_result(response)

    def query(
        self,
        query: str,
        *,
        database: str,
        timeout_seconds: float | None = None,
        parameters: Mapping[str, str] | None = None,
    ) -> QueryResult:
        """Execute one read-only query with restrictive request properties."""
        timeout = (
            self.default_timeout_seconds if timeout_seconds is None else timeout_seconds
        )
        options: dict[str, object] = {
            "queryconsistency": "strongconsistency",
            "request_external_data_disabled": True,
            "request_external_table_disabled": True,
            "request_impersonation_disabled": True,
            "request_readonly": True,
            "request_readonly_hardline": True,
            "request_remote_entities_disabled": True,
            "request_sandboxed_execution_disabled": True,
            "results_error_reporting_placement": "end_of_dataset",
            "servertimeout": _timespan(timeout),
        }
        properties: dict[str, object] = {
            "Options": options,
            "Parameters": dict(parameters or {}),
        }
        response = self._post(
            path="/v1/rest/query",
            csl=query,
            database=database,
            timeout_seconds=timeout,
            properties=properties,
            read_only=True,
        )
        return _primary_result(response)

    def _post(
        self,
        *,
        path: str,
        csl: str,
        database: str | None,
        timeout_seconds: float | None,
        properties: Mapping[str, object] | None,
        read_only: bool,
    ) -> ParsedResponse:
        timeout = (
            self.default_timeout_seconds if timeout_seconds is None else timeout_seconds
        )
        if timeout <= 0:
            raise BackendError(
                BackendErrorCode.CONFIGURATION,
                "Kusto request timeout must be positive",
            )

        request_id = f"cvf-iotql;{uuid4()}"
        payload: dict[str, object] = {"csl": csl}
        if database is not None:
            payload["db"] = database
        if properties is not None:
            payload["properties"] = json.dumps(
                properties,
                separators=(",", ":"),
                sort_keys=True,
            )

        headers = {
            "Accept": "application/json",
            "Content-Type": "application/json; charset=utf-8",
            "x-ms-app": "cvf-iotql",
            "x-ms-client-request-id": request_id,
        }
        if read_only:
            headers["x-ms-readonly"] = "true"

        response = self.transport.post(
            HttpRequest(
                url=f"{self.endpoint}{path}",
                body=json.dumps(payload, separators=(",", ":")).encode("utf-8"),
                headers=headers,
                timeout_seconds=timeout,
            )
        )
        response_request_id = _header(response.headers, "x-ms-client-request-id")
        effective_request_id = response_request_id or request_id
        if response.status != 200:
            code, retryable = _http_error_category(response.status)
            detail = _failure_detail(response.body)
            raise BackendError(
                code,
                f"Kusto HTTP {response.status}: {detail}",
                retryable=retryable,
            )

        parsed = _parse_tables(response.body, request_id=effective_request_id)
        _raise_for_partial_failure(parsed)
        return parsed


def _parse_tables(body: bytes, *, request_id: str) -> ParsedResponse:
    try:
        decoded = json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise BackendError(
            BackendErrorCode.INVALID_RESPONSE,
            "Kusto returned a non-JSON response",
        ) from error
    if not isinstance(decoded, Mapping):
        raise BackendError(
            BackendErrorCode.INVALID_RESPONSE,
            "Kusto response root must be a JSON object",
        )

    raw_tables = decoded.get("Tables")
    if not isinstance(raw_tables, list):
        raise BackendError(
            BackendErrorCode.INVALID_RESPONSE,
            "Kusto response is missing the Tables array",
        )

    tables: list[KustoTable] = []
    for table_index, raw_table in enumerate(raw_tables):
        tables.append(_parse_table(raw_table, table_index=table_index))
    return ParsedResponse(tables=tuple(tables), request_id=request_id)


def _parse_table(raw_table: object, *, table_index: int) -> KustoTable:
    if not isinstance(raw_table, Mapping):
        raise _invalid_table(table_index, "must be a JSON object")
    name = raw_table.get("TableName")
    raw_columns = raw_table.get("Columns")
    raw_rows = raw_table.get("Rows")
    if not isinstance(name, str):
        raise _invalid_table(table_index, "has no string TableName")
    if not isinstance(raw_columns, list) or not isinstance(raw_rows, list):
        raise _invalid_table(table_index, "must contain Columns and Rows arrays")

    columns: list[str] = []
    for raw_column in raw_columns:
        if not isinstance(raw_column, Mapping):
            raise _invalid_table(table_index, "contains an invalid column")
        column_name = raw_column.get("ColumnName")
        if not isinstance(column_name, str) or not column_name:
            raise _invalid_table(table_index, "contains an unnamed column")
        if column_name in columns:
            raise _invalid_table(table_index, f"duplicates column {column_name!r}")
        columns.append(column_name)

    rows: list[Mapping[str, object]] = []
    for raw_row in raw_rows:
        if not isinstance(raw_row, list) or len(raw_row) != len(columns):
            raise _invalid_table(table_index, "contains a row with the wrong width")
        rows.append(dict(zip(columns, cast(list[object], raw_row), strict=True)))
    return KustoTable(name=name, columns=tuple(columns), rows=tuple(rows))


def _raise_for_partial_failure(response: ParsedResponse) -> None:
    for table in response.tables:
        if table.name.casefold() != "querystatus":
            continue
        for row in table.rows:
            severity = row.get("Severity")
            if isinstance(severity, bool) or not isinstance(severity, int | float):
                continue
            if severity <= 2:
                description = row.get("StatusDescription")
                detail = (
                    _single_line(description)
                    if isinstance(description, str)
                    else "partial query failure"
                )
                raise BackendError(BackendErrorCode.QUERY_ERROR, detail)


def _primary_result(response: ParsedResponse) -> QueryResult:
    metadata_names = {"@extendedproperties", "querystatus", "tableofcontents"}
    table = next(
        (
            candidate
            for candidate in response.tables
            if candidate.name.casefold() not in metadata_names
        ),
        None,
    )
    if table is None:
        return QueryResult(columns=(), rows=(), request_id=response.request_id)
    return QueryResult(
        columns=table.columns,
        rows=table.rows,
        request_id=response.request_id,
    )


def _failure_detail(body: bytes) -> str:
    try:
        decoded = json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError):
        decoded = None
    message = _find_message(decoded)
    if message is None:
        message = body.decode("utf-8", errors="replace") or "request failed"
    return _single_line(message)[:500]


def _find_message(value: object) -> str | None:
    if isinstance(value, Mapping):
        for key in ("message", "Message", "@message", "error", "Error"):
            if key not in value:
                continue
            candidate = value[key]
            if isinstance(candidate, str):
                return candidate
            nested = _find_message(candidate)
            if nested is not None:
                return nested
    return None


def _http_error_category(status: int) -> tuple[BackendErrorCode, bool]:
    if status in (408, 504):
        return BackendErrorCode.TIMEOUT, True
    if status in (502, 503, 520):
        return BackendErrorCode.UNAVAILABLE, True
    if status == 400:
        return BackendErrorCode.QUERY_ERROR, False
    return BackendErrorCode.HTTP_ERROR, status >= 500


def _header(headers: Mapping[str, str], name: str) -> str | None:
    folded_name = name.casefold()
    for header_name, value in headers.items():
        if header_name.casefold() == folded_name:
            return value
    return None


def _invalid_table(table_index: int, detail: str) -> BackendError:
    return BackendError(
        BackendErrorCode.INVALID_RESPONSE,
        f"Kusto response table {table_index} {detail}",
    )


def _timespan(seconds: float) -> str:
    whole_seconds = max(1, int(seconds))
    hours, remainder = divmod(whole_seconds, 3600)
    minutes, remaining_seconds = divmod(remainder, 60)
    return f"{hours:02d}:{minutes:02d}:{remaining_seconds:02d}"


def _single_line(value: str) -> str:
    return " ".join(value.split())
