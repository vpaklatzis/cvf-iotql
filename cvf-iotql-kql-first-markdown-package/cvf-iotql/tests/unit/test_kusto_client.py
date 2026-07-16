"""Unit tests for Kusto REST framing, safety properties, and errors."""

import json
from dataclasses import dataclass, field
from typing import Never, cast

import pytest

import cvf_iotql.backends.kql.client as client_module
from cvf_iotql.backends.base import BackendError, BackendErrorCode
from cvf_iotql.backends.kql.client import (
    HttpRequest,
    HttpResponse,
    KustoHttpClient,
    UrllibTransport,
)


@dataclass(slots=True)
class FakeTransport:
    response: HttpResponse
    requests: list[HttpRequest] = field(default_factory=list)

    def post(self, request: HttpRequest) -> HttpResponse:
        self.requests.append(request)
        return self.response


def table_response(
    *,
    name: str = "Table_0",
    columns: tuple[str, ...] = ("Count",),
    rows: tuple[tuple[object, ...], ...] = ((4,),),
    status: int = 200,
) -> HttpResponse:
    body = {
        "Tables": [
            {
                "TableName": name,
                "Columns": [
                    {"ColumnName": column, "DataType": "Int64"} for column in columns
                ],
                "Rows": [list(row) for row in rows],
            }
        ]
    }
    return HttpResponse(
        status=status,
        headers={"x-ms-client-request-id": "response-request-id"},
        body=json.dumps(body).encode(),
    )


def test_query_uses_read_only_properties_parameters_and_timeout() -> None:
    transport = FakeTransport(table_response())
    client = KustoHttpClient(
        endpoint="http://127.0.0.1:8080",
        default_timeout_seconds=15,
        transport=transport,
    )

    result = client.query(
        "IoTTelemetry | count",
        database="db",
        timeout_seconds=7,
        parameters={"analysis_end": "datetime(2026-01-14T10:00:00Z)"},
    )

    assert result.rows == ({"Count": 4},)
    assert result.request_id == "response-request-id"
    request = transport.requests[0]
    assert request.url.endswith("/v1/rest/query")
    assert request.timeout_seconds == 7
    assert request.headers["x-ms-readonly"] == "true"
    payload = cast(dict[str, object], json.loads(request.body))
    properties = cast(dict[str, object], json.loads(cast(str, payload["properties"])))
    options = cast(dict[str, object], properties["Options"])
    parameters = cast(dict[str, object], properties["Parameters"])
    assert options["request_readonly_hardline"] is True
    assert options["request_external_data_disabled"] is True
    assert options["request_remote_entities_disabled"] is True
    assert options["servertimeout"] == "00:00:07"
    assert parameters["analysis_end"] == "datetime(2026-01-14T10:00:00Z)"


def test_management_uses_management_endpoint_without_readonly_header() -> None:
    transport = FakeTransport(table_response())
    client = KustoHttpClient(
        endpoint="http://127.0.0.1:8080",
        default_timeout_seconds=15,
        transport=transport,
    )

    client.management(".show cluster")

    request = transport.requests[0]
    assert request.url.endswith("/v1/rest/mgmt")
    assert "x-ms-readonly" not in request.headers


def test_nonpositive_explicit_timeout_is_rejected() -> None:
    client = KustoHttpClient(
        endpoint="http://127.0.0.1:8080",
        default_timeout_seconds=15,
        transport=FakeTransport(table_response()),
    )

    with pytest.raises(BackendError, match="timeout must be positive") as error_info:
        client.query("IoTTelemetry | count", database="db", timeout_seconds=0)

    assert error_info.value.code is BackendErrorCode.CONFIGURATION


def test_http_query_error_is_normalized_without_query_text() -> None:
    response = HttpResponse(
        status=400,
        headers={},
        body=json.dumps({"error": {"message": "Bad query"}}).encode(),
    )
    client = KustoHttpClient(
        endpoint="http://127.0.0.1:8080",
        default_timeout_seconds=15,
        transport=FakeTransport(response),
    )

    with pytest.raises(BackendError) as error_info:
        client.query("secret-query-text", database="db")

    assert error_info.value.code is BackendErrorCode.QUERY_ERROR
    assert "Bad query" in str(error_info.value)
    assert "secret-query-text" not in str(error_info.value)


def test_malformed_response_is_normalized() -> None:
    client = KustoHttpClient(
        endpoint="http://127.0.0.1:8080",
        default_timeout_seconds=15,
        transport=FakeTransport(HttpResponse(200, {}, b"not-json")),
    )

    with pytest.raises(BackendError) as error_info:
        client.management(".show cluster")

    assert error_info.value.code is BackendErrorCode.INVALID_RESPONSE


def test_query_status_partial_failure_is_not_given_behavioral_credit() -> None:
    response = table_response(
        name="QueryStatus",
        columns=("Severity", "StatusDescription"),
        rows=((2, "Execution failed after HTTP 200"),),
    )
    client = KustoHttpClient(
        endpoint="http://127.0.0.1:8080",
        default_timeout_seconds=15,
        transport=FakeTransport(response),
    )

    with pytest.raises(BackendError, match="Execution failed") as error_info:
        client.query("IoTTelemetry | count", database="db")

    assert error_info.value.code is BackendErrorCode.QUERY_ERROR


def test_standard_transport_normalizes_socket_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def raise_timeout(*args: object, **kwargs: object) -> Never:
        raise TimeoutError

    monkeypatch.setattr(client_module, "urlopen", raise_timeout)
    transport = UrllibTransport()

    with pytest.raises(BackendError) as error_info:
        transport.post(
            HttpRequest(
                url="http://127.0.0.1:8080/v1/rest/mgmt",
                body=b"{}",
                headers={},
                timeout_seconds=3,
            )
        )

    assert error_info.value.code is BackendErrorCode.TIMEOUT
    assert error_info.value.retryable is True


def test_standard_transport_normalizes_connection_reset(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def raise_connection_reset(*args: object, **kwargs: object) -> Never:
        raise ConnectionResetError(104, "Connection reset by peer")

    monkeypatch.setattr(client_module, "urlopen", raise_connection_reset)
    transport = UrllibTransport()

    with pytest.raises(BackendError) as error_info:
        transport.post(
            HttpRequest(
                url="http://127.0.0.1:8080/v1/rest/mgmt",
                body=b"{}",
                headers={},
                timeout_seconds=3,
            )
        )

    assert error_info.value.code is BackendErrorCode.UNAVAILABLE
    assert error_info.value.retryable is True
    assert "Connection reset by peer" in str(error_info.value)
