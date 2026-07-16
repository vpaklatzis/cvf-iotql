"""Tests for invariants represented by the bootstrap domain placeholders."""

from dataclasses import fields, replace
from datetime import UTC, datetime, timedelta
from math import inf

import pytest

from cvf_iotql.domain import (
    ExperimentManifest,
    FeedbackEpisode,
    HiddenAnomalyInterval,
    OperatingStateInterval,
    QueryExecutionResult,
    TelemetryEvent,
)

START = datetime(2026, 1, 14, 10, 0, tzinfo=UTC)
END = START + timedelta(minutes=5)


def make_telemetry_event(*, event_time: datetime = START) -> TelemetryEvent:
    return TelemetryEvent(
        event_time=event_time,
        ingestion_time=event_time + timedelta(seconds=2),
        device_id="device-a8f2c1",
        asset_type="sterilizer",
        asset_role="thermal_process_unit",
        site_id="site-01",
        production_line="line-01",
        metric="temperature",
        value=82.0,
        unit="degC",
        operating_mode="cooling",
        control_setpoint=30.0,
        maintenance_window_active=False,
        firmware_version="synthetic-1",
        network_zone="lab-zone",
        data_quality="good",
        sequence_number=1,
        scenario_id="scn-a8f2c1",
    )


def make_feedback_episode(
    *, do_not_apply_when: tuple[str, ...] = ("temperature is high during cooling",)
) -> FeedbackEpisode:
    return FeedbackEpisode(
        episode_id="episode-001",
        diagnosis=("missing_operating_state_context",),
        critique="Condition expected temperature on fresh operating state.",
        apply_when=("asset type is sterilizer",),
        do_not_apply_when=do_not_apply_when,
        desired_changes=("partition by device",),
        evidence_references=("result-001",),
        analyst_confidence=0.9,
        provenance="human_reviewed",
        created_at=START,
        query_before="IoTTelemetry | summarize avg(Value)",
        query_after="IoTTelemetry | summarize avg(Value) by DeviceId",
        annotator_id="annotator-hash-01",
        reviewer_id="reviewer-hash-01",
    )


def test_telemetry_requires_utc_event_and_ingestion_times() -> None:
    naive_time = datetime(2026, 1, 14, 10, 0)

    with pytest.raises(ValueError, match="event_time must be timezone-aware"):
        make_telemetry_event(event_time=naive_time)


def test_telemetry_rejects_ingestion_before_event_time() -> None:
    event = make_telemetry_event()

    with pytest.raises(ValueError, match="cannot precede"):
        replace(event, ingestion_time=START - timedelta(seconds=1))


def test_telemetry_rejects_nonfinite_values() -> None:
    event = make_telemetry_event()

    with pytest.raises(ValueError, match="value must be finite"):
        replace(event, value=inf)


def test_query_visible_telemetry_has_no_hidden_label_fields() -> None:
    telemetry_fields = {field.name for field in fields(TelemetryEvent)}
    hidden_fields = {field.name for field in fields(HiddenAnomalyInterval)}

    assert {"label_id", "anomaly_start", "anomaly_end", "anomaly_type"}.isdisjoint(
        telemetry_fields
    )
    assert "label_id" in hidden_fields
    assert "anomaly_type" in hidden_fields


def test_operating_state_interval_uses_non_empty_half_open_boundaries() -> None:
    with pytest.raises(ValueError, match="start must be earlier than end"):
        OperatingStateInterval(
            device_id="device-a8f2c1",
            state="cooling",
            start=START,
            end=START,
            source="scenario_oracle",
            visible_to_query=True,
        )


def test_feedback_requires_non_applicability_scope() -> None:
    with pytest.raises(
        ValueError, match="do_not_apply_when must contain at least one item"
    ):
        make_feedback_episode(do_not_apply_when=())


def test_query_execution_result_preserves_validity_gate_order() -> None:
    with pytest.raises(ValueError, match="execution_valid requires query_valid"):
        QueryExecutionResult(
            query_artifact_id="query-001",
            query_valid=False,
            execution_valid=True,
            output_schema_valid=False,
            error_category="query_invalid",
        )


def test_invalid_query_execution_result_requires_error_category() -> None:
    with pytest.raises(ValueError, match="invalid result requires an error_category"):
        QueryExecutionResult(
            query_artifact_id="query-001",
            query_valid=False,
            execution_valid=False,
            output_schema_valid=False,
        )


def test_manifest_forbids_emulator_performance_benchmark_claim() -> None:
    with pytest.raises(ValueError, match="emulator cannot be used for benchmarking"):
        ExperimentManifest(
            experiment_id="experiment-001",
            run_id="run-001",
            created_at_utc=START,
            status="planned",
            owner="researcher",
            purpose="bootstrap validation only",
            git_commit="not-recorded-for-placeholder",
            git_dirty=True,
            python_version="3.11",
            seeds=(1,),
            emulator_used=True,
            performance_benchmark=True,
        )
