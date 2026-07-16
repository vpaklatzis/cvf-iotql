"""Native Issue 008 proof for canonical metrics and post-cutoff causality."""

from __future__ import annotations

import hashlib
import json
import shutil
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path, PurePosixPath
from uuid import uuid4

import pytest

from cvf_iotql.backends.base import BackendError, DatasetArtifact
from cvf_iotql.backends.kql.config import KustoSettings, load_kusto_settings
from cvf_iotql.backends.kql.docker import DockerComposeController
from cvf_iotql.backends.kql.execution import KustoBackend
from cvf_iotql.backends.kql.smoke import wait_until_healthy
from cvf_iotql.domain import TelemetryEvent
from cvf_iotql.evaluation import (
    BehaviorFailureCategory,
    CausalAuditRecord,
    EpisodeRole,
    EvaluationCase,
    EvaluationCaseKind,
    EvaluationIdentity,
    EvaluationRecord,
    LabelInterval,
    ObservationWindow,
    QueryOutputEnvelope,
    evaluate_interval_attempt,
    execute_causal_replay,
    load_evaluation_policy,
    run_post_cutoff_perturbation_audit,
    write_evaluation_jsonl,
)
from cvf_iotql.generation import (
    GeneratedPilot,
    GenerationProvenance,
    ScenarioFamily,
    generate_pilot,
    load_generator_config,
    serialize_telemetry_csv,
    write_pilot_artifacts,
)
from cvf_iotql.query_fixtures import (
    CANONICAL_QUERY_FIXTURES,
    FixtureRole,
    HiddenBehaviorCase,
    load_issue006_expectations,
    validate_expectations_against_pilot,
)

pytestmark = [pytest.mark.integration, pytest.mark.kusto]

EXPECTATIONS_PATH = Path("tests/fixtures/evaluation/issue-006-pilot-v1.json")
EXPECTED_DEFECT_CATEGORIES = {
    "kql-state-temperature-missing-state-defective-v1": (
        BehaviorFailureCategory.FALSE_ALERT,
        BehaviorFailureCategory.MALICIOUS_PRESERVATION_FAILURE,
        BehaviorFailureCategory.MISSED_ANOMALY,
    ),
    "kql-device-rate-fleet-defective-v1": (
        BehaviorFailureCategory.MALICIOUS_PRESERVATION_FAILURE,
        BehaviorFailureCategory.MISSED_ANOMALY,
    ),
    "kql-missing-flow-zero-defective-v1": (
        BehaviorFailureCategory.MALICIOUS_PRESERVATION_FAILURE,
        BehaviorFailureCategory.MISSED_ANOMALY,
    ),
}


def test_canonical_pilot_queries_produce_frozen_native_evaluation_records(
    tmp_path: Path,
) -> None:
    """Run validity, causal, interval, correction, and failure checks natively."""
    config = load_generator_config(Path("configs/scenarios/pilot.toml"))
    pilot = generate_pilot(config)
    expectations = load_issue006_expectations(EXPECTATIONS_PATH)
    validate_expectations_against_pilot(expectations, pilot)
    policy = load_evaluation_policy()
    generated_root = Path("data/generated/integration-evaluation")
    hidden_root = Path("data/labels/integration-evaluation")
    container_root = PurePosixPath("/kustodata/generated/integration-evaluation")
    written = write_pilot_artifacts(
        pilot,
        provenance=GenerationProvenance(
            generated_at_utc=datetime(2026, 7, 17, 18, 0, tzinfo=UTC),
            generator_git_commit="issue-008-integration-test",
            git_dirty=True,
        ),
        generated_root=generated_root,
        hidden_label_root=hidden_root,
        container_root=container_root,
    )
    settings = load_kusto_settings(Path("configs/backends/kusto.toml"))
    records: list[EvaluationRecord] = []

    try:
        with _managed_database(settings, written.dataset_artifact) as active:
            backend, database = active
            audit = _run_native_post_cutoff_audit(
                backend,
                database=database,
                pilot=pilot,
                visible_directory=written.query_visible_directory,
                visible_container_directory=written.dataset_artifact.container_path.parent,
                analysis_start=expectations.analysis_start,
                analysis_end=expectations.analysis_end,
            )
            assert audit.passed
            assert audit.causal_result_unchanged
            assert audit.retrospective_control_changed

            scenarios_by_family = {
                scenario.family: scenario for scenario in pilot.scenarios
            }
            for fixture in CANONICAL_QUERY_FIXTURES:
                scenario = scenarios_by_family[fixture.scenario_family]
                expected_output = expectations.outputs_by_fixture_id[fixture.fixture_id]
                attempt = execute_causal_replay(
                    backend,
                    QueryOutputEnvelope(artifacts=(fixture.artifact,)),
                    database=database,
                    analysis_start=expectations.analysis_start,
                    analysis_end=expectations.analysis_end,
                    policy=policy,
                )
                assert attempt.result is not None
                assert attempt.result.columns == expectations.output_columns
                assert attempt.result.rows == tuple(
                    row.as_native_mapping() for row in expected_output.rows
                )

                labels = tuple(
                    LabelInterval.from_hidden(label) for label in scenario.hidden_labels
                )
                cases = tuple(
                    _evaluation_case(case, scenario_id=scenario.scenario_id)
                    for case in expectations.behavior_cases
                    if case.scenario_family is fixture.scenario_family
                )
                windows = tuple(
                    ObservationWindow(
                        scenario_id=scenario.scenario_id,
                        device_id=device.device_id,
                        start=expectations.analysis_start,
                        end=expectations.analysis_end,
                    )
                    for device in scenario.devices
                )
                record = evaluate_interval_attempt(
                    EvaluationIdentity(
                        record_id=f"evaluation-{fixture.fixture_id}",
                        experiment_id="issue-008-native-pilot",
                        episode_id=f"episode-{fixture.fixture_id}",
                        pair_id=f"pair-{fixture.scenario_family.value}",
                        method=fixture.role.value,
                        model_id="not-applicable-canonical-fixture",
                        training_seed=None,
                        generation_seed=config.seed,
                        query_artifact_id=fixture.fixture_id,
                        feedback_principle=(
                            fixture.diagnosis
                            or f"{fixture.scenario_family.value}_known_good"
                        ),
                        episode_role=EpisodeRole.APPLICABLE,
                    ),
                    attempt,
                    scenario_id=scenario.scenario_id,
                    labels=labels,
                    cases=cases,
                    observation_windows=windows,
                    policy=policy,
                    causal_audit=audit,
                    artifact_paths=(("native_expectations", str(EXPECTATIONS_PATH)),),
                )
                assert record.behavioral_credit_eligible
                assert record.interval_metrics is not None
                if fixture.role is FixtureRole.KNOWN_GOOD:
                    assert record.correction_success is True
                    assert record.behavior_correct
                    assert record.interval_metrics.interval_precision == 1.0
                    assert record.interval_metrics.interval_recall == 1.0
                    assert record.interval_metrics.duplicate_alert_count == 0
                    assert record.contextual_assessment.failure_categories == ()
                else:
                    assert record.correction_success is False
                    assert not record.behavior_correct
                    assert (
                        record.contextual_assessment.failure_categories
                        == (EXPECTED_DEFECT_CATEGORIES[fixture.fixture_id])
                    )
                    assert record.interval_metrics.interval_recall == 0.0
                records.append(record)

        output_path = tmp_path / "issue-008-evaluation.jsonl"
        write_evaluation_jsonl(output_path, records)
        decoded = [
            json.loads(line)
            for line in output_path.read_text(encoding="utf-8").splitlines()
        ]
        assert len(decoded) == len(CANONICAL_QUERY_FIXTURES)
        assert all(item["policy_sha256"] == policy.config_sha256 for item in decoded)
        assert all(item["query_valid"] for item in decoded)
        assert all(item["execution_valid"] for item in decoded)
        assert all(item["output_schema_valid"] for item in decoded)
        assert "composite_score" not in output_path.read_text(encoding="utf-8")
    finally:
        shutil.rmtree(written.query_visible_directory, ignore_errors=True)
        shutil.rmtree(written.hidden_label_directory, ignore_errors=True)


def _run_native_post_cutoff_audit(
    backend: KustoBackend,
    *,
    database: str,
    pilot: GeneratedPilot,
    visible_directory: Path,
    visible_container_directory: PurePosixPath,
    analysis_start: datetime,
    analysis_end: datetime,
) -> CausalAuditRecord:
    rate_fixture = next(
        fixture
        for fixture in CANONICAL_QUERY_FIXTURES
        if fixture.fixture_id == "kql-device-rate-good-v1"
    )
    events = _post_cutoff_rate_events(pilot, analysis_end=analysis_end)
    payload = serialize_telemetry_csv(events)
    host_path = visible_directory / "post_cutoff_perturbation.csv"
    host_path.write_bytes(payload)
    dataset = DatasetArtifact(
        host_path=host_path,
        container_path=visible_container_directory / host_path.name,
        table="IoTTelemetry",
        format="csv",
        mapping_reference="IoTTelemetryCsvMapping",
        expected_rows=len(events),
        sha256=hashlib.sha256(payload).hexdigest(),
    )
    forbidden = tuple(label.label_id.encode("utf-8") for label in pilot.hidden_labels)
    assert not any(token in payload for token in forbidden)

    def ingest_perturbation() -> None:
        backend.ingest(dataset, database=database)

    return run_post_cutoff_perturbation_audit(
        execute_causal=lambda: backend.execute(
            rate_fixture.artifact.query_text,
            database=database,
            analysis_start=analysis_start,
            analysis_end=analysis_end,
        ),
        execute_retrospective_control=lambda: backend.execute(
            rate_fixture.artifact.query_text,
            database=database,
        ),
        apply_perturbation=ingest_perturbation,
        perturbation_event_times=tuple(event.event_time for event in events),
        analysis_start=analysis_start,
        analysis_end=analysis_end,
    )


def _post_cutoff_rate_events(
    pilot: GeneratedPilot, *, analysis_end: datetime
) -> tuple[TelemetryEvent, ...]:
    scenario = next(
        item
        for item in pilot.scenarios
        if item.family is ScenarioFamily.DEVICE_RATE_FLEET_AGGREGATION
    )
    label = scenario.hidden_labels[0]
    template = next(
        event
        for event in scenario.telemetry
        if event.device_id == label.device_id and event.metric == "messages_per_minute"
    )
    events = tuple(
        replace(
            template,
            event_time=analysis_end + timedelta(minutes=offset),
            ingestion_time=analysis_end + timedelta(minutes=offset, seconds=5),
            value=100.0,
            sequence_number=100_000 + offset,
        )
        for offset in (1, 2, 3)
    )
    assert all(event.event_time > analysis_end for event in events)
    return events


def _evaluation_case(case: HiddenBehaviorCase, *, scenario_id: str) -> EvaluationCase:
    return EvaluationCase(
        case_id=case.case_id,
        kind=EvaluationCaseKind(case.kind.value),
        scenario_id=scenario_id,
        device_id=case.device_id,
        start=case.start,
        end=case.end,
        expected_alert=case.expected_alert,
        label_id=case.label_id,
    )


@contextmanager
def _managed_database(
    settings: KustoSettings,
    dataset: DatasetArtifact,
) -> Iterator[tuple[KustoBackend, str]]:
    backend = KustoBackend(settings)
    controller = DockerComposeController(settings)
    database = f"{settings.database[:40]}_evaluation_{uuid4().hex[:8]}"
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
