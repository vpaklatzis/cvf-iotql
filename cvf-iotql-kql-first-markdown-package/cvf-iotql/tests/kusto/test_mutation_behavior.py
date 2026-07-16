"""Native hidden-interval behavior checks for all controlled KQL mutations."""

from __future__ import annotations

import shutil
import time
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path, PurePosixPath
from uuid import uuid4

import pytest

from cvf_iotql.backends.base import BackendError, DatasetArtifact
from cvf_iotql.backends.kql.config import KustoSettings, load_kusto_settings
from cvf_iotql.backends.kql.docker import DockerComposeController
from cvf_iotql.backends.kql.execution import KustoBackend
from cvf_iotql.backends.kql.smoke import wait_until_healthy
from cvf_iotql.domain import HiddenAnomalyInterval
from cvf_iotql.generation import (
    GeneratedPilot,
    GenerationProvenance,
    ScenarioFamily,
    generate_pilot,
    load_generator_config,
    write_pilot_artifacts,
)
from cvf_iotql.mutations import (
    MUTATION_CATALOG,
    PRINCIPLE_BY_MUTATION_CODE,
    SOURCE_FIXTURE_BY_ID,
    ContextCaseKind,
    MutationCode,
    MutationError,
)
from cvf_iotql.query_fixtures import EXPECTED_OUTPUT_COLUMNS

pytestmark = [pytest.mark.integration, pytest.mark.kusto]


@dataclass(frozen=True, slots=True)
class PrivateNormalCase:
    """One generated interval that the canonical and safe behavior must avoid."""

    device_id: str
    start: datetime
    end: datetime


EXPECTED_LABEL_ALERT = {
    MutationCode.WRONG_GROUPING: False,
    MutationCode.WRONG_TIME_BIN: False,
    MutationCode.MISSING_AS_ZERO: False,
    MutationCode.MISSING_OPERATING_STATE_CONTEXT: True,
    MutationCode.GLOBAL_THRESHOLD: True,
    MutationCode.WRONG_TIMESTAMP: False,
}
EXPECTED_NORMAL_ALERT = {
    MutationCode.WRONG_GROUPING: False,
    MutationCode.WRONG_TIME_BIN: False,
    MutationCode.MISSING_AS_ZERO: False,
    MutationCode.MISSING_OPERATING_STATE_CONTEXT: True,
    MutationCode.GLOBAL_THRESHOLD: True,
    MutationCode.WRONG_TIMESTAMP: False,
}


def test_all_mutations_exhibit_declared_hidden_interval_behavior() -> None:
    """Execute canonical/mutated pairs and classify private interval behavior."""
    base_config = load_generator_config(Path("configs/scenarios/pilot.toml"))
    config = replace(
        base_config,
        seed=207007,
        timing=replace(
            base_config.timing,
            ingestion_delay_seconds=600,
            ingestion_jitter_seconds=5,
        ),
    )
    pilot = generate_pilot(config)
    labels_by_family = {
        scenario.family: scenario.hidden_labels[0] for scenario in pilot.scenarios
    }
    normal_cases = _normal_cases(pilot)
    generated_root = Path("data/generated/integration-mutations")
    hidden_root = Path("data/labels/integration-mutations")
    written = write_pilot_artifacts(
        pilot,
        provenance=GenerationProvenance(
            generated_at_utc=datetime(2026, 7, 17, 16, 0, tzinfo=UTC),
            generator_git_commit="mutation-integration-test",
            git_dirty=True,
        ),
        generated_root=generated_root,
        hidden_label_root=hidden_root,
        container_root=PurePosixPath("/kustodata/generated/integration-mutations"),
    )
    settings = load_kusto_settings(Path("configs/backends/kusto.toml"))
    analysis_start = config.start_time
    analysis_end = analysis_start + timedelta(minutes=30)

    try:
        with _managed_database(settings, written.dataset_artifact) as active:
            backend, database = active
            for mutation in MUTATION_CATALOG:
                source_id = mutation.source_preconditions.canonical_source.fixture_id
                source = SOURCE_FIXTURE_BY_ID[source_id].artifact
                source_result = backend.execute(
                    source.query_text,
                    database=database,
                    analysis_start=analysis_start,
                    analysis_end=analysis_end,
                )
                mutated = mutation.apply(source, seed=7007)
                mutated_result = backend.execute(
                    mutated.artifact.query_text,
                    database=database,
                    analysis_start=analysis_start,
                    analysis_end=analysis_end,
                )

                family = _family_for_code(mutation.code)
                label = labels_by_family[family]
                normal_case = normal_cases[family]
                assert source_result.columns == EXPECTED_OUTPUT_COLUMNS
                assert mutated_result.columns == EXPECTED_OUTPUT_COLUMNS
                assert len(source_result.rows) == 1
                assert source_result.rows != mutated_result.rows

                # Canonical sources are the applicable near twins: each retains
                # the intended private anomaly and avoids its named normal case.
                assert _alerts_label(source_result.rows, label)
                assert not _alerts_normal(source_result.rows, normal_case)

                # The named non-applicable near twin is not an allowlisted
                # canonical source. Rejection leaves its native source output
                # and hidden classifications unchanged.
                principle = PRINCIPLE_BY_MUTATION_CODE[mutation.code]
                near_twin_case = principle.case(
                    ContextCaseKind.NON_APPLICABLE_NEAR_TWIN
                )
                near_twin = replace(source, artifact_id=near_twin_case.case_id)
                assert not mutation.applicable(near_twin)
                with pytest.raises(MutationError):
                    mutation.apply(near_twin, seed=7007)
                preserved_result = backend.execute(
                    near_twin.query_text,
                    database=database,
                    analysis_start=analysis_start,
                    analysis_end=analysis_end,
                )
                assert preserved_result.columns == source_result.columns
                assert preserved_result.rows == source_result.rows
                assert _alerts_label(preserved_result.rows, label)
                assert not _alerts_normal(preserved_result.rows, normal_case)

                # Mutated behavior is classified against private intervals,
                # never by querying or joining hidden labels in Kusto.
                assert (
                    _alerts_label(mutated_result.rows, label)
                    is EXPECTED_LABEL_ALERT[mutation.code]
                )
                assert (
                    _alerts_normal(mutated_result.rows, normal_case)
                    is EXPECTED_NORMAL_ALERT[mutation.code]
                )

                if mutation.code in {
                    MutationCode.WRONG_GROUPING,
                    MutationCode.WRONG_TIME_BIN,
                    MutationCode.MISSING_AS_ZERO,
                }:
                    assert mutated_result.rows == ()
                elif mutation.code in {
                    MutationCode.MISSING_OPERATING_STATE_CONTEXT,
                    MutationCode.GLOBAL_THRESHOLD,
                }:
                    assert len(mutated_result.rows) == 2
                elif mutation.code is MutationCode.WRONG_TIMESTAMP:
                    assert len(mutated_result.rows) == len(source_result.rows) == 1
                    assert _row_datetime(
                        mutated_result.rows[0], "AnomalyStart"
                    ) == label.anomaly_start + timedelta(minutes=10)
                    assert _row_datetime(
                        mutated_result.rows[0], "AnomalyEnd"
                    ) == label.anomaly_end + timedelta(minutes=10)
                    assert _row_datetime(
                        mutated_result.rows[0], "AnomalyStart"
                    ) >= label.anomaly_end + timedelta(
                        seconds=label.tolerance_after_seconds
                    )
    finally:
        shutil.rmtree(written.query_visible_directory, ignore_errors=True)
        shutil.rmtree(written.hidden_label_directory, ignore_errors=True)


def _family_for_code(code: MutationCode) -> ScenarioFamily:
    if code in {
        MutationCode.WRONG_GROUPING,
        MutationCode.WRONG_TIME_BIN,
        MutationCode.WRONG_TIMESTAMP,
    }:
        return ScenarioFamily.DEVICE_RATE_FLEET_AGGREGATION
    if code is MutationCode.MISSING_AS_ZERO:
        return ScenarioFamily.MISSING_TELEMETRY_VS_ZERO
    return ScenarioFamily.STATE_DEPENDENT_TEMPERATURE


def _normal_cases(pilot: GeneratedPilot) -> Mapping[ScenarioFamily, PrivateNormalCase]:
    config = pilot.config
    scenarios = {scenario.family: scenario for scenario in pilot.scenarios}
    temperature_label = scenarios[
        ScenarioFamily.STATE_DEPENDENT_TEMPERATURE
    ].hidden_labels[0]
    rate_scenario = scenarios[ScenarioFamily.DEVICE_RATE_FLEET_AGGREGATION]
    rate_label = rate_scenario.hidden_labels[0]
    unaffected_rate_device = next(
        device.device_id
        for device in rate_scenario.devices
        if device.device_id != rate_label.device_id
    )
    missing_label = scenarios[ScenarioFamily.MISSING_TELEMETRY_VS_ZERO].hidden_labels[0]
    temperature_sterilizing_start = config.start_time + timedelta(
        minutes=config.temperature.first_idle_minutes
        + config.temperature.heating_minutes
    )
    temperature_sterilizing_end = temperature_sterilizing_start + timedelta(
        minutes=config.temperature.sterilizing_minutes
    )
    shutdown_start = config.start_time + timedelta(
        minutes=config.missingness.shutdown_start_offset_minutes
    )
    shutdown_end = shutdown_start + timedelta(
        minutes=config.missingness.shutdown_duration_minutes
    )
    return {
        ScenarioFamily.STATE_DEPENDENT_TEMPERATURE: PrivateNormalCase(
            device_id=temperature_label.device_id,
            start=temperature_sterilizing_start,
            end=temperature_sterilizing_end,
        ),
        ScenarioFamily.DEVICE_RATE_FLEET_AGGREGATION: PrivateNormalCase(
            device_id=unaffected_rate_device,
            start=rate_label.anomaly_start,
            end=rate_label.anomaly_end,
        ),
        ScenarioFamily.MISSING_TELEMETRY_VS_ZERO: PrivateNormalCase(
            device_id=missing_label.device_id,
            start=shutdown_start,
            end=shutdown_end,
        ),
    }


def _alerts_label(
    rows: tuple[Mapping[str, object], ...],
    label: HiddenAnomalyInterval,
) -> bool:
    start = label.anomaly_start - timedelta(seconds=label.tolerance_before_seconds)
    end = label.anomaly_end + timedelta(seconds=label.tolerance_after_seconds)
    return _alerts_interval(
        rows,
        device_id=label.device_id,
        start=start,
        end=end,
    )


def _alerts_normal(
    rows: tuple[Mapping[str, object], ...],
    case: PrivateNormalCase,
) -> bool:
    return _alerts_interval(
        rows,
        device_id=case.device_id,
        start=case.start,
        end=case.end,
    )


def _alerts_interval(
    rows: tuple[Mapping[str, object], ...],
    *,
    device_id: str,
    start: datetime,
    end: datetime,
) -> bool:
    return any(
        row.get("DeviceId") == device_id
        and _row_datetime(row, "AnomalyStart") < end
        and start < _row_datetime(row, "AnomalyEnd")
        for row in rows
    )


def _row_datetime(row: Mapping[str, object], column: str) -> datetime:
    value = row.get(column)
    if not isinstance(value, str):
        raise AssertionError(f"{column} must be a Kusto datetime string")
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


@contextmanager
def _managed_database(
    settings: KustoSettings,
    dataset: DatasetArtifact,
) -> Iterator[tuple[KustoBackend, str]]:
    backend = KustoBackend(settings)
    controller = DockerComposeController(settings)
    database = f"{settings.database[:40]}_mutation_{uuid4().hex[:8]}"
    started_container = False
    initialized = False
    primary_failure: BaseException | None = None
    try:
        status = backend.healthcheck()
        if not status.healthy:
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
        backend.ingest(dataset, database=database)
        yield backend, database
    except BaseException as error:
        primary_failure = error
        raise
    finally:
        if initialized:
            try:
                backend.detach_database(database)
            except BackendError:
                if primary_failure is None:
                    raise
        if started_container:
            try:
                controller.down(remove_volumes=True)
            except RuntimeError:
                if primary_failure is None:
                    raise
