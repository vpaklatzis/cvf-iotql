"""Unit tests for schema, ingestion, causal wrapping, and health behavior."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

import pytest

from cvf_iotql.backends.base import (
    BackendError,
    BackendErrorCode,
    DatasetArtifact,
    QueryResult,
)
from cvf_iotql.backends.kql.config import KustoSettings, load_kusto_settings
from cvf_iotql.backends.kql.execution import KustoBackend
from cvf_iotql.backends.kql.schema import sha256_file


@dataclass(slots=True)
class FakeClient:
    query_results: list[QueryResult] = field(default_factory=list)
    management_commands: list[tuple[str, str | None]] = field(default_factory=list)
    queries: list[tuple[str, str, Mapping[str, str] | None]] = field(
        default_factory=list
    )
    management_error: BackendError | None = None
    ingestion_has_errors: bool = False

    def management(
        self,
        command: str,
        *,
        database: str | None = None,
        timeout_seconds: float | None = None,
    ) -> QueryResult:
        del timeout_seconds
        if self.management_error is not None:
            raise self.management_error
        self.management_commands.append((command, database))
        if command == ".show databases":
            return QueryResult(
                columns=("DatabaseName",), rows=(), request_id="show-databases"
            )
        if command.startswith(".ingest") and self.ingestion_has_errors:
            return QueryResult(
                columns=("HasErrors",),
                rows=({"HasErrors": True},),
                request_id="management-request",
            )
        return QueryResult(columns=(), rows=(), request_id="management-request")

    def query(
        self,
        query: str,
        *,
        database: str,
        timeout_seconds: float | None = None,
        parameters: Mapping[str, str] | None = None,
    ) -> QueryResult:
        del timeout_seconds
        self.queries.append((query, database, parameters))
        if not self.query_results:
            return QueryResult(columns=(), rows=(), request_id="query-request")
        return self.query_results.pop(0)


def settings() -> KustoSettings:
    return load_kusto_settings("configs/backends/kusto.toml")


def count_result(value: int) -> QueryResult:
    return QueryResult(
        columns=("Count",),
        rows=({"Count": value},),
        request_id=f"count-{value}",
    )


def test_initialize_uses_only_committed_query_visible_schema_scripts() -> None:
    client = FakeClient()
    backend = KustoBackend(settings(), client=client)

    backend.initialize(database="smoke_db")

    commands = [command for command, _ in client.management_commands]
    assert commands[0] == ".show databases"
    assert commands[1].startswith(".create database smoke_db persist")
    assert ".create-merge table IoTTelemetry" in commands[2]
    assert "IoTTelemetryCsvMapping" in commands[3]
    assert all(
        "Hidden" not in command and "Label" not in command for command in commands
    )


def test_causal_execution_wraps_table_and_binds_utc_parameters() -> None:
    client = FakeClient(
        query_results=[QueryResult(("Rows",), ({"Rows": 1},), "query-request")]
    )
    backend = KustoBackend(settings(), client=client)
    analysis_start = datetime(2026, 1, 14, 10, 0, tzinfo=UTC)
    analysis_end = datetime(2026, 1, 14, 10, 2, tzinfo=UTC)

    backend.execute(
        "IoTTelemetry | count",
        database="smoke_db",
        analysis_start=analysis_start,
        analysis_end=analysis_end,
    )

    query, database, parameters = client.queries[0]
    assert database == "smoke_db"
    assert 'let IoTTelemetry = table("IoTTelemetry")' in query
    assert "EventTime < analysis_end" in query
    assert "IngestionTime <= analysis_end" in query
    assert parameters == {
        "analysis_start": "datetime(2026-01-14T10:00:00.000000Z)",
        "analysis_end": "datetime(2026-01-14T10:02:00.000000Z)",
    }


def test_causal_execution_requires_both_bounds() -> None:
    backend = KustoBackend(settings(), client=FakeClient())

    with pytest.raises(BackendError, match="must be supplied together"):
        backend.execute(
            "IoTTelemetry | count",
            analysis_end=datetime(2026, 1, 14, 10, 2, tzinfo=UTC),
        )


def test_ingestion_verifies_hash_and_observed_row_delta(tmp_path: Path) -> None:
    source = tmp_path / "fixture.csv"
    source.write_text("value\n", encoding="utf-8")
    dataset = DatasetArtifact(
        host_path=source,
        container_path=PurePosixPath("/kustodata/fixtures/fixture.csv"),
        table="IoTTelemetry",
        format="csv",
        mapping_reference="IoTTelemetryCsvMapping",
        expected_rows=1,
        sha256=sha256_file(source),
    )
    client = FakeClient(query_results=[count_result(0), count_result(1)])
    backend = KustoBackend(settings(), client=client)

    result = backend.ingest(dataset, database="smoke_db")

    assert result.rows_ingested == 1
    assert result.source_sha256 == dataset.sha256
    ingest_command = client.management_commands[0][0]
    assert '@"/kustodata/fixtures/fixture.csv"' in ingest_command
    assert 'ingestionMappingReference="IoTTelemetryCsvMapping"' in ingest_command


def test_ingestion_rejects_hash_mismatch(tmp_path: Path) -> None:
    source = tmp_path / "fixture.csv"
    source.write_text("value\n", encoding="utf-8")
    dataset = DatasetArtifact(
        host_path=source,
        container_path=PurePosixPath("/kustodata/fixtures/fixture.csv"),
        table="IoTTelemetry",
        format="csv",
        mapping_reference="IoTTelemetryCsvMapping",
        expected_rows=1,
        sha256="0" * 64,
    )

    with pytest.raises(BackendError, match="hash mismatch"):
        KustoBackend(settings(), client=FakeClient()).ingest(dataset)


def test_ingestion_surfaces_native_ingestion_error(tmp_path: Path) -> None:
    source = tmp_path / "fixture.csv"
    source.write_text("value\n", encoding="utf-8")
    dataset = DatasetArtifact(
        host_path=source,
        container_path=PurePosixPath("/kustodata/fixtures/fixture.csv"),
        table="IoTTelemetry",
        format="csv",
        mapping_reference="IoTTelemetryCsvMapping",
        expected_rows=1,
        sha256=sha256_file(source),
    )
    client = FakeClient(query_results=[count_result(0)], ingestion_has_errors=True)

    with pytest.raises(BackendError, match="reported an error") as error_info:
        KustoBackend(settings(), client=client).ingest(dataset)

    assert error_info.value.code is BackendErrorCode.INGESTION


def test_healthcheck_normalizes_unavailable_endpoint() -> None:
    unavailable = BackendError(
        BackendErrorCode.UNAVAILABLE,
        "connection refused",
        retryable=True,
    )
    backend = KustoBackend(settings(), client=FakeClient(management_error=unavailable))

    status = backend.healthcheck()

    assert status.healthy is False
    assert status.endpoint == "http://127.0.0.1:8080"
    assert "unavailable" in status.detail
