"""Native KQL backend implementation for local emulator correctness tests."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Protocol

from cvf_iotql.backends.base import (
    BackendError,
    BackendErrorCode,
    DatasetArtifact,
    HealthStatus,
    IngestionResult,
    QueryResult,
    ValidationResult,
)
from cvf_iotql.backends.kql.client import KustoHttpClient
from cvf_iotql.backends.kql.config import (
    KustoConfigurationError,
    KustoSettings,
    require_identifier,
)
from cvf_iotql.backends.kql.schema import (
    MAPPING_SCRIPT,
    TABLE_SCRIPT,
    load_schema_script,
    render_database_script,
    sha256_file,
    validate_container_path,
)
from cvf_iotql.backends.kql.validation import (
    references_iot_telemetry,
    validate_kql,
)
from cvf_iotql.domain._validation import require_utc


class KustoClient(Protocol):
    """Methods used from the REST client, isolated for unit tests."""

    def management(
        self,
        command: str,
        *,
        database: str | None = None,
        timeout_seconds: float | None = None,
    ) -> QueryResult: ...

    def query(
        self,
        query: str,
        *,
        database: str,
        timeout_seconds: float | None = None,
        parameters: Mapping[str, str] | None = None,
    ) -> QueryResult: ...


class KustoBackend:
    """Correctness-only KQL adapter for one local emulator endpoint."""

    def __init__(
        self,
        settings: KustoSettings,
        *,
        client: KustoClient | None = None,
    ) -> None:
        self.settings = settings
        self.client: KustoClient = (
            client
            if client is not None
            else KustoHttpClient(
                endpoint=settings.endpoint,
                default_timeout_seconds=settings.request_timeout_seconds,
            )
        )

    def healthcheck(self) -> HealthStatus:
        """Check `.show cluster` and normalize endpoint failures."""
        try:
            self.client.management(
                ".show cluster",
                timeout_seconds=self.settings.request_timeout_seconds,
            )
        except BackendError as error:
            return HealthStatus(
                healthy=False,
                endpoint=self.settings.endpoint,
                detail=f"{error.code.value}: {error}",
            )
        return HealthStatus(
            healthy=True,
            endpoint=self.settings.endpoint,
            detail="local Kusto emulator management endpoint is healthy",
        )

    def initialize(self, *, database: str | None = None) -> None:
        """Create a database if needed, then initialize table and mapping."""
        database_name = self._database(database)
        if not self.database_exists(database_name):
            self.client.management(
                render_database_script(self.settings.schema_scripts_dir, database_name),
                timeout_seconds=self.settings.request_timeout_seconds,
            )
        for script_name in (TABLE_SCRIPT, MAPPING_SCRIPT):
            self.client.management(
                load_schema_script(self.settings.schema_scripts_dir, script_name),
                database=database_name,
                timeout_seconds=self.settings.request_timeout_seconds,
            )

    def database_exists(self, database: str) -> bool:
        """Return whether the local emulator already exposes a database."""
        database_name = self._database(database)
        result = self.client.management(
            ".show databases",
            timeout_seconds=self.settings.request_timeout_seconds,
        )
        return any(
            row.get("DatabaseName") == database_name
            or row.get("Database") == database_name
            for row in result.rows
        )

    def detach_database(self, database: str) -> None:
        """Detach a disposable emulator database without deleting host files."""
        database_name = self._database(database)
        if self.database_exists(database_name):
            self.client.management(
                f".detach database {database_name}",
                timeout_seconds=self.settings.request_timeout_seconds,
            )

    def ingest(
        self,
        dataset: DatasetArtifact,
        *,
        database: str | None = None,
    ) -> IngestionResult:
        """Ingest one hash-verified local CSV and verify the row-count delta."""
        database_name = self._database(database)
        self._validate_dataset(dataset)
        source_hash = sha256_file(dataset.host_path)
        if source_hash != dataset.sha256.lower():
            raise BackendError(
                BackendErrorCode.INGESTION,
                f"ingestion source hash mismatch for {dataset.host_path}",
            )

        before_count = self._table_count(dataset.table, database=database_name)
        command = (
            f'.ingest into table {dataset.table} (@"{dataset.container_path}") '
            f'with (format="{dataset.format}", '
            f'ingestionMappingReference="{dataset.mapping_reference}")'
        )
        response = self.client.management(
            command,
            database=database_name,
            timeout_seconds=self.settings.request_timeout_seconds,
        )
        if any(row.get("HasErrors") is True for row in response.rows):
            raise BackendError(
                BackendErrorCode.INGESTION,
                "Kusto reported an error while ingesting the local fixture",
            )
        after_count = self._table_count(dataset.table, database=database_name)
        rows_ingested = after_count - before_count
        if rows_ingested != dataset.expected_rows:
            raise BackendError(
                BackendErrorCode.INGESTION,
                f"expected {dataset.expected_rows} ingested rows but observed "
                f"{rows_ingested}",
            )
        return IngestionResult(
            table=dataset.table,
            source_sha256=source_hash,
            rows_ingested=rows_ingested,
            request_id=response.request_id,
        )

    def execute(
        self,
        query: str,
        *,
        database: str | None = None,
        timeout_seconds: float | None = None,
        analysis_start: datetime | None = None,
        analysis_end: datetime | None = None,
    ) -> QueryResult:
        """Validate and execute one native read-only KQL query."""
        database_name = self._database(database)
        validation = self.validate(query)
        if not validation.valid:
            details = "; ".join(issue.message for issue in validation.issues)
            raise BackendError(BackendErrorCode.VALIDATION, details)

        if (analysis_start is None) != (analysis_end is None):
            raise BackendError(
                BackendErrorCode.VALIDATION,
                "analysis_start and analysis_end must be supplied together",
            )
        parameters: Mapping[str, str] | None = None
        executable_query = query
        if analysis_start is not None and analysis_end is not None:
            executable_query, parameters = _causal_query(
                query,
                analysis_start=analysis_start,
                analysis_end=analysis_end,
            )

        return self.client.query(
            executable_query,
            database=database_name,
            timeout_seconds=(
                self.settings.request_timeout_seconds
                if timeout_seconds is None
                else timeout_seconds
            ),
            parameters=parameters,
        )

    def validate(self, query: str) -> ValidationResult:
        """Apply conservative local KQL policy checks."""
        return validate_kql(query)

    def _table_count(self, table: str, *, database: str) -> int:
        try:
            require_identifier(table, field_name="table")
        except KustoConfigurationError as error:
            raise BackendError(BackendErrorCode.CONFIGURATION, str(error)) from error
        result = self.execute(f"{table} | count", database=database)
        if len(result.rows) != 1:
            raise BackendError(
                BackendErrorCode.INVALID_RESPONSE,
                f"count query for {table} returned {len(result.rows)} rows",
            )
        value = result.rows[0].get("Count")
        if isinstance(value, bool) or not isinstance(value, int):
            raise BackendError(
                BackendErrorCode.INVALID_RESPONSE,
                f"count query for {table} did not return an integer Count",
            )
        return value

    def _database(self, database: str | None) -> str:
        value = database or self.settings.database
        try:
            require_identifier(value, field_name="database")
        except KustoConfigurationError as error:
            raise BackendError(BackendErrorCode.CONFIGURATION, str(error)) from error
        return value

    @staticmethod
    def _validate_dataset(dataset: DatasetArtifact) -> None:
        for field_name, value in (
            ("table", dataset.table),
            ("mapping_reference", dataset.mapping_reference),
        ):
            try:
                require_identifier(value, field_name=field_name)
            except KustoConfigurationError as error:
                raise BackendError(
                    BackendErrorCode.CONFIGURATION, str(error)
                ) from error
        validate_container_path(dataset.container_path)
        if dataset.format != "csv":
            raise BackendError(
                BackendErrorCode.CONFIGURATION,
                "only CSV fixture ingestion is supported",
            )
        if dataset.expected_rows < 0:
            raise BackendError(
                BackendErrorCode.CONFIGURATION,
                "expected_rows must be non-negative",
            )
        if len(dataset.sha256) != 64 or any(
            character not in "0123456789abcdefABCDEF" for character in dataset.sha256
        ):
            raise BackendError(
                BackendErrorCode.CONFIGURATION,
                "dataset sha256 must contain 64 hexadecimal characters",
            )


def _causal_query(
    query: str,
    *,
    analysis_start: datetime,
    analysis_end: datetime,
) -> tuple[str, Mapping[str, str]]:
    try:
        require_utc(analysis_start, field_name="analysis_start")
        require_utc(analysis_end, field_name="analysis_end")
    except ValueError as error:
        raise BackendError(BackendErrorCode.VALIDATION, str(error)) from error
    if analysis_start > analysis_end:
        raise BackendError(
            BackendErrorCode.VALIDATION,
            "analysis_start must not be later than analysis_end",
        )
    if not references_iot_telemetry(query):
        raise BackendError(
            BackendErrorCode.VALIDATION,
            "causal execution requires an IoTTelemetry table reference",
        )

    wrapper = (
        "declare query_parameters "
        "(analysis_start:datetime, analysis_end:datetime);\n"
        'let IoTTelemetry = table("IoTTelemetry")\n'
        "| where EventTime >= analysis_start and EventTime < analysis_end\n"
        "| where IngestionTime <= analysis_end;\n"
        f"{query}"
    )
    parameters = {
        "analysis_start": _datetime_literal(analysis_start),
        "analysis_end": _datetime_literal(analysis_end),
    }
    return wrapper, parameters


def _datetime_literal(value: datetime) -> str:
    timestamp = value.isoformat(timespec="microseconds").replace("+00:00", "Z")
    return f"datetime({timestamp})"
