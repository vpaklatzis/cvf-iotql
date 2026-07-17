"""Unit tests for exact-count smoke orchestration without Docker or Kusto."""

import csv
from dataclasses import dataclass, field
from datetime import UTC, datetime

import pytest

from cvf_iotql.backends.base import (
    DatasetArtifact,
    HealthStatus,
    IngestionResult,
    QueryResult,
)
from cvf_iotql.backends.kql.config import load_kusto_settings
from cvf_iotql.backends.kql.schema import sha256_file
from cvf_iotql.backends.kql.smoke import (
    SmokeFailure,
    load_smoke_fixture,
    run_managed_smoke,
    run_smoke,
)


@dataclass(slots=True)
class FakeSmokeBackend:
    health_statuses: list[HealthStatus] = field(
        default_factory=lambda: [HealthStatus(True, "http://127.0.0.1:8080", "healthy")]
    )
    total_counts: tuple[int, int] = (4, 2)
    causal_counts: tuple[int, int] = (2, 2)
    initialized: list[str] = field(default_factory=list)
    detached: list[str] = field(default_factory=list)

    def healthcheck(self) -> HealthStatus:
        if len(self.health_statuses) > 1:
            return self.health_statuses.pop(0)
        return self.health_statuses[0]

    def initialize(self, *, database: str | None = None) -> None:
        assert database is not None
        self.initialized.append(database)

    def ingest(
        self,
        dataset: DatasetArtifact,
        *,
        database: str | None = None,
    ) -> IngestionResult:
        assert database is not None
        return IngestionResult(
            table=dataset.table,
            source_sha256=dataset.sha256,
            rows_ingested=dataset.expected_rows,
            request_id="ingest-request",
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
        del query, database, timeout_seconds, analysis_end
        rows, devices = (
            self.total_counts if analysis_start is None else self.causal_counts
        )
        return QueryResult(
            columns=("Rows", "Devices"),
            rows=({"Rows": rows, "Devices": devices},),
            request_id="count-request",
        )

    def detach_database(self, database: str) -> None:
        self.detached.append(database)


@dataclass(slots=True)
class FakeController:
    up_calls: int = 0
    down_calls: list[bool] = field(default_factory=list)

    def up(self) -> None:
        self.up_calls += 1

    def down(self, *, remove_volumes: bool = False) -> None:
        self.down_calls.append(remove_volumes)


def test_committed_smoke_manifest_is_synthetic_and_hash_addressed() -> None:
    settings = load_kusto_settings("configs/backends/kusto.toml")
    fixture = load_smoke_fixture(settings.fixture_manifest)

    assert fixture.dataset.host_path.name == "iot_telemetry.csv"
    assert fixture.dataset.expected_rows == 4
    assert fixture.expected_devices == 2
    assert len(fixture.dataset.sha256) == 64
    assert "label" not in fixture.dataset.container_path.as_posix().casefold()


def test_manifest_expectations_are_derived_from_committed_csv() -> None:
    settings = load_kusto_settings("configs/backends/kusto.toml")
    fixture = load_smoke_fixture(settings.fixture_manifest)
    with fixture.dataset.host_path.open(newline="", encoding="utf-8") as stream:
        rows = list(csv.reader(stream))

    assert rows
    assert all(len(row) == 18 for row in rows)
    assert len(rows) == fixture.dataset.expected_rows
    assert len({row[2] for row in rows}) == fixture.expected_devices
    causal_rows = [
        row
        for row in rows
        if fixture.analysis_start
        <= datetime.fromisoformat(row[0].replace("Z", "+00:00")).astimezone(UTC)
        < fixture.analysis_end
        and datetime.fromisoformat(row[1].replace("Z", "+00:00")).astimezone(UTC)
        <= fixture.analysis_end
    ]
    assert len(causal_rows) == fixture.expected_causal_rows
    assert len({row[2] for row in causal_rows}) == fixture.expected_causal_devices
    assert sha256_file(fixture.dataset.host_path) == fixture.dataset.sha256


def test_smoke_verifies_exact_total_and_causal_counts_and_detaches() -> None:
    settings = load_kusto_settings("configs/backends/kusto.toml")
    backend = FakeSmokeBackend()

    result = run_smoke(settings, backend=backend, database="smoke_db")

    assert (result.rows, result.devices) == (4, 2)
    assert (result.causal_rows, result.causal_devices) == (2, 2)
    assert backend.initialized == ["smoke_db"]
    assert backend.detached == ["smoke_db"]


def test_smoke_failure_still_detaches_database() -> None:
    settings = load_kusto_settings("configs/backends/kusto.toml")
    backend = FakeSmokeBackend(total_counts=(5, 2))

    with pytest.raises(SmokeFailure, match="expected rows=4, observed 5"):
        run_smoke(settings, backend=backend, database="smoke_db")

    assert backend.detached == ["smoke_db"]


def test_managed_smoke_leaves_existing_healthy_endpoint_running() -> None:
    settings = load_kusto_settings("configs/backends/kusto.toml")
    backend = FakeSmokeBackend()
    controller = FakeController()
    messages: list[str] = []

    run_managed_smoke(
        settings,
        backend=backend,
        controller=controller,
        report=messages.append,
    )

    assert controller.up_calls == 0
    assert controller.down_calls == []
    assert any("Using healthy local Kusto endpoint" in message for message in messages)


def test_managed_smoke_starts_and_cleans_unavailable_endpoint() -> None:
    settings = load_kusto_settings("configs/backends/kusto.toml")
    endpoint = "http://127.0.0.1:8080"
    backend = FakeSmokeBackend(
        health_statuses=[
            HealthStatus(False, endpoint, "unavailable"),
            HealthStatus(True, endpoint, "healthy"),
        ]
    )
    controller = FakeController()

    run_managed_smoke(
        settings,
        backend=backend,
        controller=controller,
        monotonic=lambda: 0.0,
        sleep=lambda _: None,
    )

    assert controller.up_calls == 1
    assert controller.down_calls == [True]
