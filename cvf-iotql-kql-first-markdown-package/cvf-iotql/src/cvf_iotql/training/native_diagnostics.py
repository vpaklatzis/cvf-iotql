"""Disposable query-visible Kusto fixture for engineering-only model diagnostics."""

from __future__ import annotations

import hashlib
import re
import shutil
import time
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path, PurePosixPath
from typing import Final

from cvf_iotql.backends.base import DatasetArtifact, IngestionResult
from cvf_iotql.backends.kql.config import KustoSettings
from cvf_iotql.backends.kql.docker import DockerComposeController
from cvf_iotql.backends.kql.execution import KustoBackend
from cvf_iotql.backends.kql.smoke import wait_until_healthy
from cvf_iotql.generation import (
    generate_pilot,
    load_generator_config,
    serialize_telemetry_csv,
)

_SAFE_RUN_ID: Final = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}\Z")
_CONTAINER_ROOT: Final = PurePosixPath("/kustodata/generated/issue-015g-native")
_COUNT_QUERY: Final = "IoTTelemetry | summarize Rows=count()"


class NativeDiagnosticError(RuntimeError):
    """Raised when a disposable native diagnostic fixture is unsafe or incomplete."""


@dataclass(frozen=True, slots=True)
class MaterializedNativePilot:
    """One mounted telemetry artifact with no serialized hidden-label companion."""

    run_id: str
    dataset_id: str
    generator_config_sha256: str
    visible_directory: Path
    dataset: DatasetArtifact
    analysis_start: datetime
    analysis_end: datetime

    def evidence(self) -> dict[str, object]:
        """Return model-independent custody evidence for a native run sidecar."""
        return {
            "fixture_policy_id": "issue-015g-query-visible-pilot-v1",
            "dataset_id": self.dataset_id,
            "generator_config_sha256": self.generator_config_sha256,
            "telemetry_path": self.dataset.host_path.as_posix(),
            "telemetry_container_path": self.dataset.container_path.as_posix(),
            "telemetry_sha256": self.dataset.sha256,
            "expected_rows": self.dataset.expected_rows,
            "analysis_start_utc": _utc_text(self.analysis_start),
            "analysis_end_utc": _utc_text(self.analysis_end),
            "event_time_interval": "half_open_[analysis_start,analysis_end)",
            "availability_cutoff": "IngestionTime <= analysis_end",
            "query_visible_artifact_count": 1,
            "hidden_label_artifact_created": False,
            "hidden_label_artifact_loaded": False,
            "final_test_artifact_loaded": False,
        }


@dataclass(frozen=True, slots=True)
class NativePilotSession:
    """Initialized disposable Kusto database and its exact ingestion evidence."""

    backend: KustoBackend
    database: str
    materialized: MaterializedNativePilot
    ingestion: IngestionResult
    observed_rows: int
    container_started_by_session: bool

    def evidence(self) -> dict[str, object]:
        """Return correctness-only native setup evidence without timing fields."""
        return {
            **self.materialized.evidence(),
            "database": self.database,
            "table": self.materialized.dataset.table,
            "mapping_reference": self.materialized.dataset.mapping_reference,
            "ingestion_request_id": self.ingestion.request_id,
            "rows_ingested": self.ingestion.rows_ingested,
            "observed_rows": self.observed_rows,
            "exact_row_count_verified": (
                self.observed_rows == self.materialized.dataset.expected_rows
            ),
            "container_started_by_session": self.container_started_by_session,
            "performance_benchmark": False,
        }


def materialize_query_visible_pilot(
    run_id: str,
    *,
    generator_config_path: Path = Path("configs/scenarios/pilot.toml"),
    generated_root: Path = Path("data/generated/issue-015g-native"),
) -> MaterializedNativePilot:
    """Write only deterministic telemetry under the emulator's read-only mount."""
    _require_safe_run_id(run_id)
    config = load_generator_config(generator_config_path)
    pilot = generate_pilot(config)
    payload = serialize_telemetry_csv(pilot.telemetry)
    visible_directory = generated_root / run_id
    if visible_directory.exists():
        raise NativeDiagnosticError(
            f"native diagnostic telemetry already exists: {visible_directory}"
        )
    visible_directory.mkdir(parents=True)
    telemetry_path = visible_directory / "iot_telemetry.csv"
    telemetry_path.write_bytes(payload)
    dataset = DatasetArtifact(
        host_path=telemetry_path,
        container_path=_CONTAINER_ROOT / run_id / telemetry_path.name,
        table="IoTTelemetry",
        format="csv",
        mapping_reference="IoTTelemetryCsvMapping",
        expected_rows=len(pilot.telemetry),
        sha256=hashlib.sha256(payload).hexdigest(),
    )
    return MaterializedNativePilot(
        run_id=run_id,
        dataset_id=pilot.dataset_id,
        generator_config_sha256=pilot.config_sha256,
        visible_directory=visible_directory,
        dataset=dataset,
        analysis_start=config.start_time,
        analysis_end=config.start_time + timedelta(minutes=30),
    )


@contextmanager
def managed_native_pilot(
    settings: KustoSettings,
    *,
    run_id: str,
) -> Iterator[NativePilotSession]:
    """Initialize, verify, yield, and detach one disposable local Kusto database."""
    materialized = materialize_query_visible_pilot(run_id)
    controller = DockerComposeController(settings)
    backend = KustoBackend(settings)
    database = _database_name(settings.database, run_id)
    started_container = False
    initialized = False
    active_error: BaseException | None = None
    cleanup_errors: list[str] = []
    try:
        controller.ensure_prerequisites(require_eula=True)
        if not backend.healthcheck().healthy:
            controller.up()
            started_container = True
            wait_until_healthy(
                backend,
                timeout_seconds=settings.startup_timeout_seconds,
                poll_seconds=settings.health_poll_seconds,
                monotonic=time.monotonic,
                sleep=time.sleep,
            )
        backend.initialize(database=database)
        initialized = True
        ingestion = backend.ingest(materialized.dataset, database=database)
        observed_rows = _observed_row_count(
            backend.execute(_COUNT_QUERY, database=database)
        )
        if ingestion.rows_ingested != materialized.dataset.expected_rows:
            raise NativeDiagnosticError(
                "native ingestion count differs from the committed generator output"
            )
        if observed_rows != materialized.dataset.expected_rows:
            raise NativeDiagnosticError(
                "native table count differs from the query-visible telemetry row count"
            )
        yield NativePilotSession(
            backend=backend,
            database=database,
            materialized=materialized,
            ingestion=ingestion,
            observed_rows=observed_rows,
            container_started_by_session=started_container,
        )
    except BaseException as error:
        active_error = error
        raise
    finally:
        if initialized:
            try:
                backend.detach_database(database)
            except Exception as error:  # cleanup must preserve the primary failure
                cleanup_errors.append(
                    f"database detach: {type(error).__name__}: {error}"
                )
        if started_container:
            try:
                controller.down(remove_volumes=False)
            except Exception as error:  # cleanup must preserve the primary failure
                cleanup_errors.append(
                    f"container shutdown: {type(error).__name__}: {error}"
                )
        try:
            shutil.rmtree(materialized.visible_directory)
        except FileNotFoundError:
            pass
        except OSError as error:
            cleanup_errors.append(
                f"visible fixture removal: {type(error).__name__}: {error}"
            )
        if cleanup_errors and active_error is None:
            raise NativeDiagnosticError("; ".join(cleanup_errors))


def native_fixture_sidecar(
    session: NativePilotSession,
    *,
    run_id: str,
    outcome_path: Path,
    outcome_sha256: str,
    outcome_status: str,
) -> Mapping[str, object]:
    """Bind native setup custody to an immutable model-run outcome."""
    return {
        "schema_version": 1,
        "artifact_kind": "issue_015g_native_fixture_sidecar",
        "run_id": run_id,
        "native_fixture": session.evidence(),
        "outcome": {
            "path": outcome_path.as_posix(),
            "sha256": outcome_sha256,
            "status": outcome_status,
        },
        "classification": {
            "engineering_only": True,
            "scientific_comparison_eligible": False,
            "warm_start_eligible": False,
            "research_result": False,
            "performance_benchmark": False,
        },
    }


def _observed_row_count(result: object) -> int:
    rows = getattr(result, "rows", None)
    if not isinstance(rows, tuple) or len(rows) != 1:
        raise NativeDiagnosticError("native count query did not return exactly one row")
    row = rows[0]
    if not isinstance(row, Mapping) or set(row) != {"Rows"}:
        raise NativeDiagnosticError("native count query returned unexpected columns")
    value = row["Rows"]
    if isinstance(value, bool) or not isinstance(value, int):
        raise NativeDiagnosticError("native count result is not an integer")
    return value


def _database_name(prefix: str, run_id: str) -> str:
    suffix = hashlib.sha256(run_id.encode("utf-8")).hexdigest()[:12]
    return f"{prefix[:42]}_i15g_{suffix}"


def _require_safe_run_id(run_id: str) -> None:
    if _SAFE_RUN_ID.fullmatch(run_id) is None:
        raise NativeDiagnosticError("run_id is unsafe for a local fixture path")


def _utc_text(value: datetime) -> str:
    return value.isoformat().replace("+00:00", "Z")
