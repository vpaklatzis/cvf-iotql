"""Exact-count smoke workflow shared by CLI and native integration tests."""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Protocol, cast
from uuid import uuid4

from cvf_iotql.backends.base import (
    BackendError,
    BackendErrorCode,
    DatasetArtifact,
    HealthStatus,
    IngestionResult,
    QueryResult,
)
from cvf_iotql.backends.kql.config import KustoSettings
from cvf_iotql.backends.kql.docker import DockerComposeController
from cvf_iotql.backends.kql.execution import KustoBackend
from cvf_iotql.domain._validation import require_utc

_COUNT_QUERY = """\
IoTTelemetry
| summarize Rows = count(), Devices = dcount(DeviceId)
"""


class SmokeFailure(RuntimeError):
    """Raised when the native engine returns unexpected fixture behavior."""


class SmokeBackend(Protocol):
    """Backend operations required by the smoke workflow."""

    def healthcheck(self) -> HealthStatus: ...

    def initialize(self, *, database: str | None = None) -> None: ...

    def ingest(
        self,
        dataset: DatasetArtifact,
        *,
        database: str | None = None,
    ) -> IngestionResult: ...

    def execute(
        self,
        query: str,
        *,
        database: str | None = None,
        timeout_seconds: float | None = None,
        analysis_start: datetime | None = None,
        analysis_end: datetime | None = None,
    ) -> QueryResult: ...

    def detach_database(self, database: str) -> None: ...


class LifecycleController(Protocol):
    """Container operations required by managed smoke."""

    def up(self) -> None: ...

    def down(self, *, remove_volumes: bool = False) -> None: ...


@dataclass(frozen=True, slots=True)
class SmokeFixture:
    """Validated smoke expectations loaded from the committed manifest."""

    dataset: DatasetArtifact
    expected_devices: int
    analysis_start: datetime
    analysis_end: datetime
    expected_causal_rows: int
    expected_causal_devices: int


@dataclass(frozen=True, slots=True)
class SmokeResult:
    """Exact infrastructure observations; not experiment metrics."""

    database: str
    rows: int
    devices: int
    causal_rows: int
    causal_devices: int
    source_sha256: str


def load_smoke_fixture(path: Path) -> SmokeFixture:
    """Load and strictly validate the committed synthetic fixture manifest."""
    try:
        decoded = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise BackendError(
            BackendErrorCode.CONFIGURATION,
            f"smoke fixture manifest does not exist: {path}",
        ) from error
    except OSError as error:
        detail = error.strerror or type(error).__name__
        raise BackendError(
            BackendErrorCode.CONFIGURATION,
            f"cannot read smoke fixture manifest {path}: {detail}",
        ) from error
    except json.JSONDecodeError as error:
        raise BackendError(
            BackendErrorCode.CONFIGURATION,
            f"invalid JSON in smoke fixture manifest {path}: {error}",
        ) from error
    if not isinstance(decoded, Mapping):
        raise BackendError(
            BackendErrorCode.CONFIGURATION,
            "smoke fixture manifest root must be a JSON object",
        )
    manifest = cast(Mapping[str, object], decoded)
    required = {
        "schema_version",
        "source",
        "table",
        "host_path",
        "container_path",
        "format",
        "mapping_reference",
        "expected_rows",
        "expected_devices",
        "sha256",
        "causal_window",
    }
    _check_keys(manifest, required, location="manifest")
    if _integer(manifest, "schema_version", location="manifest") != 2:
        raise _manifest_error("manifest.schema_version must be 2")
    if _string(manifest, "source", location="manifest") != "synthetic":
        raise _manifest_error("manifest.source must be 'synthetic'")
    if _string(manifest, "format", location="manifest") != "csv":
        raise _manifest_error("manifest.format must be 'csv'")

    host_path = _relative_path(
        _string(manifest, "host_path", location="manifest"),
        field_name="manifest.host_path",
    )
    container_path = PurePosixPath(
        _string(manifest, "container_path", location="manifest")
    )
    expected_rows = _nonnegative_integer(manifest, "expected_rows", location="manifest")
    expected_devices = _nonnegative_integer(
        manifest, "expected_devices", location="manifest"
    )
    if expected_devices > expected_rows:
        raise _manifest_error("expected_devices cannot exceed expected_rows")

    raw_causal_window = manifest["causal_window"]
    if not isinstance(raw_causal_window, Mapping):
        raise _manifest_error("manifest.causal_window must be a JSON object")
    causal_window = cast(Mapping[str, object], raw_causal_window)
    _check_keys(
        causal_window,
        {
            "analysis_start",
            "analysis_end",
            "event_time_interval",
            "availability_cutoff_field",
            "expected_rows",
            "expected_devices",
        },
        location="manifest.causal_window",
    )
    if (
        _string(
            causal_window,
            "event_time_interval",
            location="manifest.causal_window",
        )
        != "[analysis_start, analysis_end)"
    ):
        raise _manifest_error("causal event_time_interval must be half-open")
    if (
        _string(
            causal_window,
            "availability_cutoff_field",
            location="manifest.causal_window",
        )
        != "IngestionTime <= analysis_end"
    ):
        raise _manifest_error("causal availability cutoff must use IngestionTime")
    analysis_start = _utc_datetime(
        _string(causal_window, "analysis_start", location="manifest.causal_window"),
        field_name="manifest.causal_window.analysis_start",
    )
    analysis_end = _utc_datetime(
        _string(causal_window, "analysis_end", location="manifest.causal_window"),
        field_name="manifest.causal_window.analysis_end",
    )
    if analysis_start > analysis_end:
        raise _manifest_error("causal analysis_start must not exceed analysis_end")
    expected_causal_rows = _nonnegative_integer(
        causal_window, "expected_rows", location="manifest.causal_window"
    )
    expected_causal_devices = _nonnegative_integer(
        causal_window, "expected_devices", location="manifest.causal_window"
    )
    if expected_causal_rows > expected_rows:
        raise _manifest_error("causal expected_rows cannot exceed total expected_rows")
    if expected_causal_devices > expected_causal_rows:
        raise _manifest_error(
            "causal expected_devices cannot exceed causal expected_rows"
        )

    return SmokeFixture(
        dataset=DatasetArtifact(
            host_path=host_path,
            container_path=container_path,
            table=_string(manifest, "table", location="manifest"),
            format="csv",
            mapping_reference=_string(
                manifest, "mapping_reference", location="manifest"
            ),
            expected_rows=expected_rows,
            sha256=_string(manifest, "sha256", location="manifest"),
        ),
        expected_devices=expected_devices,
        analysis_start=analysis_start,
        analysis_end=analysis_end,
        expected_causal_rows=expected_causal_rows,
        expected_causal_devices=expected_causal_devices,
    )


def run_smoke(
    settings: KustoSettings,
    *,
    backend: SmokeBackend | None = None,
    database: str | None = None,
) -> SmokeResult:
    """Initialize, ingest, query, verify, and detach one disposable database."""
    active_backend = backend or KustoBackend(settings)
    fixture = load_smoke_fixture(settings.fixture_manifest)
    database_name = database or _smoke_database(settings.database)
    primary_failure: BaseException | None = None
    try:
        active_backend.initialize(database=database_name)
        ingestion = active_backend.ingest(fixture.dataset, database=database_name)
        rows, devices = _count_values(
            active_backend.execute(_COUNT_QUERY, database=database_name)
        )
        _expect("rows", rows, fixture.dataset.expected_rows)
        _expect("devices", devices, fixture.expected_devices)

        causal_rows, causal_devices = _count_values(
            active_backend.execute(
                _COUNT_QUERY,
                database=database_name,
                analysis_start=fixture.analysis_start,
                analysis_end=fixture.analysis_end,
            )
        )
        _expect("causal rows", causal_rows, fixture.expected_causal_rows)
        _expect("causal devices", causal_devices, fixture.expected_causal_devices)
        return SmokeResult(
            database=database_name,
            rows=rows,
            devices=devices,
            causal_rows=causal_rows,
            causal_devices=causal_devices,
            source_sha256=ingestion.source_sha256,
        )
    except BaseException as error:
        primary_failure = error
        raise
    finally:
        try:
            active_backend.detach_database(database_name)
        except BackendError:
            if primary_failure is None:
                raise


def run_managed_smoke(
    settings: KustoSettings,
    *,
    backend: SmokeBackend | None = None,
    controller: LifecycleController | None = None,
    report: Callable[[str], None] = print,
    monotonic: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> SmokeResult:
    """Connect to a healthy endpoint or start and clean up local Compose."""
    active_backend = backend or KustoBackend(settings)
    active_controller = controller or DockerComposeController(settings)
    status = active_backend.healthcheck()
    started_container = False
    primary_failure: BaseException | None = None
    try:
        if status.healthy:
            report(f"Using healthy local Kusto endpoint: {status.endpoint}")
        else:
            report(
                f"Local Kusto endpoint unavailable at {status.endpoint}; "
                "attempting Docker Compose startup"
            )
            active_controller.up()
            started_container = True
            wait_until_healthy(
                active_backend,
                timeout_seconds=settings.startup_timeout_seconds,
                poll_seconds=settings.health_poll_seconds,
                monotonic=monotonic,
                sleep=sleep,
            )
            report(f"Local Kusto endpoint is healthy: {status.endpoint}")

        result = run_smoke(settings, backend=active_backend)
        report(
            "Kusto smoke correctness checks passed: "
            f"rows={result.rows}, devices={result.devices}, "
            f"causal_rows={result.causal_rows}, "
            f"causal_devices={result.causal_devices}"
        )
        return result
    except BaseException as error:
        primary_failure = error
        raise
    finally:
        if started_container:
            try:
                active_controller.down(remove_volumes=True)
                report("Stopped harness-started Kusto container and removed its volume")
            except RuntimeError:
                if primary_failure is None:
                    raise


def wait_until_healthy(
    backend: SmokeBackend,
    *,
    timeout_seconds: float,
    poll_seconds: float,
    monotonic: Callable[[], float],
    sleep: Callable[[float], None],
) -> None:
    deadline = monotonic() + timeout_seconds
    last_status = backend.healthcheck()
    while not last_status.healthy and monotonic() < deadline:
        sleep(poll_seconds)
        last_status = backend.healthcheck()
    if not last_status.healthy:
        raise BackendError(
            BackendErrorCode.UNAVAILABLE,
            f"Kusto endpoint remained unavailable at {last_status.endpoint}: "
            f"{last_status.detail}",
            retryable=True,
        )


def _count_values(result: QueryResult) -> tuple[int, int]:
    if len(result.rows) != 1:
        raise SmokeFailure(f"count query returned {len(result.rows)} rows, expected 1")
    row = result.rows[0]
    return _required_result_int(row, "Rows"), _required_result_int(row, "Devices")


def _required_result_int(row: Mapping[str, object], key: str) -> int:
    value = row.get(key)
    if isinstance(value, bool) or not isinstance(value, int):
        raise SmokeFailure(f"count query did not return integer column {key}")
    return value


def _expect(name: str, actual: int, expected: int) -> None:
    if actual != expected:
        raise SmokeFailure(f"expected {name}={expected}, observed {actual}")


def _smoke_database(prefix: str) -> str:
    bounded_prefix = prefix[:48].rstrip("_")
    return f"{bounded_prefix}_smoke_{uuid4().hex[:8]}"


def _check_keys(
    section: Mapping[str, object], required: set[str], *, location: str
) -> None:
    actual = set(section)
    missing = sorted(required - actual)
    unknown = sorted(actual - required)
    if missing:
        raise _manifest_error(f"{location} is missing fields: {', '.join(missing)}")
    if unknown:
        raise _manifest_error(f"{location} has unknown fields: {', '.join(unknown)}")


def _string(section: Mapping[str, object], key: str, *, location: str) -> str:
    value = section[key]
    if not isinstance(value, str) or not value.strip():
        raise _manifest_error(f"{location}.{key} must be a non-empty string")
    return value


def _integer(section: Mapping[str, object], key: str, *, location: str) -> int:
    value = section[key]
    if isinstance(value, bool) or not isinstance(value, int):
        raise _manifest_error(f"{location}.{key} must be an integer")
    return value


def _nonnegative_integer(
    section: Mapping[str, object], key: str, *, location: str
) -> int:
    value = _integer(section, key, location=location)
    if value < 0:
        raise _manifest_error(f"{location}.{key} must be non-negative")
    return value


def _relative_path(value: str, *, field_name: str) -> Path:
    path = Path(value)
    windows_path = PureWindowsPath(value)
    if (
        path.is_absolute()
        or windows_path.is_absolute()
        or path == Path(".")
        or ".." in path.parts
        or ".." in windows_path.parts
    ):
        raise _manifest_error(f"{field_name} must be repository-relative")
    return path


def _utc_datetime(value: str, *, field_name: str) -> datetime:
    try:
        timestamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
        require_utc(timestamp, field_name=field_name)
    except ValueError as error:
        raise _manifest_error(str(error)) from error
    return timestamp


def _manifest_error(message: str) -> BackendError:
    return BackendError(BackendErrorCode.CONFIGURATION, message)
