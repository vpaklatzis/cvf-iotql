"""Native Kusto proof for canonical issue-006 query and behavior fixtures."""

from __future__ import annotations

import shutil
import time
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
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
    GenerationProvenance,
    generate_pilot,
    load_generator_config,
    write_pilot_artifacts,
)
from cvf_iotql.query_fixtures import (
    CANONICAL_QUERY_FIXTURES,
    HiddenBehaviorCase,
    load_issue006_expectations,
    validate_expectations_against_pilot,
)

pytestmark = [pytest.mark.integration, pytest.mark.kusto]

EXPECTATIONS_PATH = Path("tests/fixtures/evaluation/issue-006-pilot-v1.json")


def test_canonical_queries_match_native_outputs_and_hidden_behavior() -> None:
    """Execute every fixture and prove its declared private interval behavior."""
    config = load_generator_config(Path("configs/scenarios/pilot.toml"))
    pilot = generate_pilot(config)
    expectations = load_issue006_expectations(EXPECTATIONS_PATH)
    validate_expectations_against_pilot(expectations, pilot)
    labels_by_id = {label.label_id: label for label in pilot.hidden_labels}

    generated_root = Path("data/generated/integration-query-fixtures")
    hidden_root = Path("data/labels/integration-query-fixtures")
    written = write_pilot_artifacts(
        pilot,
        provenance=GenerationProvenance(
            generated_at_utc=datetime(2026, 7, 17, 15, 0, tzinfo=UTC),
            generator_git_commit="issue-006-integration-test",
            git_dirty=True,
        ),
        generated_root=generated_root,
        hidden_label_root=hidden_root,
        container_root=PurePosixPath("/kustodata/generated/integration-query-fixtures"),
    )
    settings = load_kusto_settings(Path("configs/backends/kusto.toml"))

    try:
        with _managed_database(settings, written.dataset_artifact) as active:
            backend, database = active
            for fixture in CANONICAL_QUERY_FIXTURES:
                expected = expectations.outputs_by_fixture_id[fixture.fixture_id]
                result = backend.execute(
                    fixture.artifact.query_text,
                    database=database,
                    analysis_start=expectations.analysis_start,
                    analysis_end=expectations.analysis_end,
                )
                assert result.columns == expectations.output_columns
                assert result.rows == tuple(
                    row.as_native_mapping() for row in expected.rows
                )

                family_cases = (
                    case
                    for case in expectations.behavior_cases
                    if case.scenario_family is fixture.scenario_family
                )
                observed_mismatches = {
                    case.case_id
                    for case in family_cases
                    if _case_mismatch(case, result.rows, labels_by_id)
                }
                assert observed_mismatches == set(expected.expected_mismatch_case_ids)
    finally:
        shutil.rmtree(written.query_visible_directory, ignore_errors=True)
        shutil.rmtree(written.hidden_label_directory, ignore_errors=True)


def _case_mismatch(
    case: HiddenBehaviorCase,
    rows: tuple[Mapping[str, object], ...],
    labels_by_id: Mapping[str, HiddenAnomalyInterval],
) -> bool:
    tolerance_before = 0
    tolerance_after = 0
    if case.label_id is not None:
        label = labels_by_id[case.label_id]
        tolerance_before = label.tolerance_before_seconds
        tolerance_after = label.tolerance_after_seconds
    interval_start = case.start - timedelta(seconds=tolerance_before)
    interval_end = case.end + timedelta(seconds=tolerance_after)
    observed_alert = any(
        row.get("DeviceId") == case.device_id
        and _row_datetime(row, "AnomalyStart") < interval_end
        and interval_start < _row_datetime(row, "AnomalyEnd")
        for row in rows
    )
    return observed_alert is not case.expected_alert


def _row_datetime(row: Mapping[str, object], column: str) -> datetime:
    value = row.get(column)
    if not isinstance(value, str):
        raise AssertionError(f"{column} must be a native Kusto datetime string")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() != timedelta(0):
        raise AssertionError(f"{column} must be UTC")
    return parsed


@contextmanager
def _managed_database(
    settings: KustoSettings,
    dataset: DatasetArtifact,
) -> Iterator[tuple[KustoBackend, str]]:
    backend = KustoBackend(settings)
    controller = DockerComposeController(settings)
    database = f"{settings.database[:40]}_fixtures_{uuid4().hex[:8]}"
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
