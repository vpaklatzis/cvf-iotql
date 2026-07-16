"""Frozen policy, schema normalization, and machine-record tests."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from cvf_iotql.backends.base import QueryResult
from cvf_iotql.evaluation import (
    BehaviorFailureCategory,
    CausalAuditRecord,
    EpisodeRole,
    EvaluationCase,
    EvaluationCaseKind,
    EvaluationIdentity,
    EvaluationPolicyError,
    ExecutionAttempt,
    LabelInterval,
    ObservationWindow,
    PointKey,
    ResultKind,
    ResultSchemaError,
    canonical_json_bytes,
    evaluate_interval_attempt,
    evaluate_point_attempt,
    load_evaluation_policy,
    normalize_query_result,
    write_evaluation_jsonl,
)

BASE = datetime(2026, 1, 14, 10, 0, tzinfo=UTC)
EXPECTED_POLICY_SHA256 = (
    "ca798f2ef5c63e852c95dff438c5a63bf96f366cf3ed9cfe935e52b4cdc35970"
)


def _native_result(*, end_minutes: int = 10) -> QueryResult:
    return QueryResult(
        columns=("DeviceId", "AnomalyStart", "AnomalyEnd", "Score", "Reason"),
        rows=(
            {
                "DeviceId": "device-a",
                "AnomalyStart": "2026-01-14T10:00:00Z",
                "AnomalyEnd": f"2026-01-14T10:{end_minutes:02d}:00Z",
                "Score": 2.5,
                "Reason": "frozen_test_reason",
            },
        ),
        request_id="request-a",
    )


def _attempt(result: QueryResult | None = None) -> ExecutionAttempt:
    active_result = result or _native_result()
    return ExecutionAttempt(
        query_artifact_id="query-a",
        query_sha256="1" * 64,
        output_envelope_valid=True,
        static_policy_valid=True,
        query_valid=True,
        execution_valid=True,
        causal_bounds_valid=True,
        analysis_start=BASE,
        analysis_end=BASE + timedelta(minutes=30),
        result=active_result,
        error_category=None,
        issues=(),
    )


def _audit() -> CausalAuditRecord:
    return CausalAuditRecord(
        analysis_start=BASE,
        analysis_end=BASE + timedelta(minutes=30),
        earliest_perturbation_time=BASE + timedelta(minutes=31),
        baseline_causal_sha256="a" * 64,
        perturbed_causal_sha256="a" * 64,
        baseline_retrospective_sha256="b" * 64,
        perturbed_retrospective_sha256="c" * 64,
        causal_result_unchanged=True,
        retrospective_control_changed=True,
        passed=True,
    )


def _identity() -> EvaluationIdentity:
    return EvaluationIdentity(
        record_id="record-a",
        experiment_id="experiment-a",
        episode_id="episode-a",
        pair_id="pair-a",
        method="canonical",
        model_id="not-applicable",
        training_seed=None,
        generation_seed=170042,
        query_artifact_id="query-a",
        feedback_principle="state_context",
        episode_role=EpisodeRole.APPLICABLE,
    )


def _label() -> LabelInterval:
    return LabelInterval(
        label_id="label-a",
        scenario_id="scenario-a",
        device_id="device-a",
        start=BASE,
        end=BASE + timedelta(minutes=10),
    )


def _cases() -> tuple[EvaluationCase, ...]:
    return (
        EvaluationCase(
            case_id="case-intended",
            kind=EvaluationCaseKind.INTENDED_ANOMALY,
            scenario_id="scenario-a",
            device_id="device-a",
            start=BASE,
            end=BASE + timedelta(minutes=10),
            expected_alert=True,
            label_id="label-a",
        ),
        EvaluationCase(
            case_id="case-normal",
            kind=EvaluationCaseKind.NORMAL,
            scenario_id="scenario-a",
            device_id="device-a",
            start=BASE + timedelta(minutes=20),
            end=BASE + timedelta(minutes=25),
            expected_alert=False,
        ),
    )


def _window() -> ObservationWindow:
    return ObservationWindow(
        scenario_id="scenario-a",
        device_id="device-a",
        start=BASE,
        end=BASE + timedelta(minutes=30),
    )


def test_frozen_pilot_policy_has_stable_hash_and_primary_values() -> None:
    first = load_evaluation_policy()
    second = load_evaluation_policy()

    assert first == second
    assert first.config_sha256 == EXPECTED_POLICY_SHA256
    assert first.minimum_interval_iou == 0.5
    assert first.point_bin_width_seconds == 60
    assert first.require_post_cutoff_perturbation


def test_policy_loader_rejects_unknown_or_invalid_values(tmp_path: Path) -> None:
    unknown = tmp_path / "unknown.toml"
    unknown.write_text(
        Path("configs/evaluation/pilot.toml").read_text(encoding="utf-8")
        + "unknown = true\n",
        encoding="utf-8",
    )
    with pytest.raises(EvaluationPolicyError, match="extra"):
        load_evaluation_policy(unknown)

    invalid = tmp_path / "invalid.toml"
    invalid.write_text(
        Path("configs/evaluation/pilot.toml")
        .read_text(encoding="utf-8")
        .replace("minimum_interval_iou = 0.5", "minimum_interval_iou = 0.0"),
        encoding="utf-8",
    )
    with pytest.raises(EvaluationPolicyError, match="minimum_interval_iou"):
        load_evaluation_policy(invalid)


def test_interval_and_point_native_results_normalize_to_half_open_intervals() -> None:
    policy = load_evaluation_policy()
    interval = normalize_query_result(
        _native_result(),
        query_artifact_id="query-a",
        scenario_id="scenario-a",
        result_kind=ResultKind.INTERVAL,
        policy=policy,
    )[0]
    assert interval.start == BASE
    assert interval.end == BASE + timedelta(minutes=10)

    point_result = QueryResult(
        columns=("DeviceId", "AnomalyTime", "Score", "Reason"),
        rows=(
            {
                "DeviceId": "device-a",
                "AnomalyTime": BASE,
                "Score": None,
                "Reason": None,
            },
        ),
        request_id="request-point",
    )
    point = normalize_query_result(
        point_result,
        query_artifact_id="query-point",
        scenario_id="scenario-a",
        result_kind=ResultKind.POINT,
        policy=policy,
    )[0]
    assert point.start == BASE
    assert point.end == BASE + timedelta(seconds=60)
    assert point.score is None
    assert point.reason is None


def test_malformed_result_schema_and_non_half_open_rows_fail() -> None:
    policy = load_evaluation_policy()
    wrong_columns = QueryResult(
        columns=("DeviceId",), rows=(), request_id="request-wrong"
    )
    with pytest.raises(ResultSchemaError, match="columns"):
        normalize_query_result(
            wrong_columns,
            query_artifact_id="query-a",
            scenario_id="scenario-a",
            result_kind=ResultKind.INTERVAL,
            policy=policy,
        )
    with pytest.raises(ResultSchemaError, match="earlier"):
        normalize_query_result(
            _native_result(end_minutes=0),
            query_artifact_id="query-a",
            scenario_id="scenario-a",
            result_kind=ResultKind.INTERVAL,
            policy=policy,
        )


def test_valid_attempt_produces_required_machine_fields_without_composite(
    tmp_path: Path,
) -> None:
    policy = load_evaluation_policy()
    record = evaluate_interval_attempt(
        _identity(),
        _attempt(),
        scenario_id="scenario-a",
        labels=(_label(),),
        cases=_cases(),
        observation_windows=(_window(),),
        policy=policy,
        causal_audit=_audit(),
        artifact_paths=(("raw_result", "raw/query-a.json"),),
    )

    assert record.behavioral_credit_eligible
    assert record.behavior_correct
    assert record.correction_success is True
    assert record.interval_metrics is not None
    assert record.interval_metrics.interval_precision == 1.0
    assert record.interval_metrics.interval_recall == 1.0
    payload = record.as_dict()
    for required in (
        "experiment_id",
        "episode_id",
        "method",
        "model_id",
        "query_valid",
        "execution_valid",
        "output_schema_valid",
        "correction_success",
        "spillover_event",
        "interval_precision",
        "interval_recall",
        "detection_delay_seconds",
        "false_alerts_per_device_day",
        "abstained",
        "artifact_paths",
        "evaluator_version",
    ):
        assert required in payload
    assert "composite_score" not in json.dumps(payload)
    assert canonical_json_bytes(record) == canonical_json_bytes(record)

    output = tmp_path / "records" / "evaluation.jsonl"
    write_evaluation_jsonl(output, (record,))
    decoded = json.loads(output.read_text(encoding="utf-8"))
    assert decoded["policy_sha256"] == EXPECTED_POLICY_SHA256
    assert decoded["artifact_paths"] == {"raw_result": "raw/query-a.json"}


def test_point_attempt_produces_machine_record() -> None:
    policy = load_evaluation_policy()
    point_result = QueryResult(
        columns=("DeviceId", "AnomalyTime", "Score", "Reason"),
        rows=(
            {
                "DeviceId": "device-a",
                "AnomalyTime": BASE,
                "Score": 2.5,
                "Reason": "frozen_test_reason",
            },
        ),
        request_id="request-point",
    )
    label = PointKey("scenario-a", "device-a", BASE)
    normal = PointKey("scenario-a", "device-a", BASE + timedelta(minutes=1))

    record = evaluate_point_attempt(
        _identity(),
        _attempt(point_result),
        scenario_id="scenario-a",
        labels=(label,),
        opportunities=(label, normal),
        observation_windows=(_window(),),
        policy=policy,
        causal_audit=_audit(),
    )

    assert record.behavioral_credit_eligible
    assert record.behavior_correct
    assert record.correction_success is True
    assert record.interval_metrics is None
    assert record.point_metrics is not None
    assert record.point_metrics.precision == 1.0
    assert record.point_metrics.recall == 1.0
    assert record.point_metrics.true_negative_count == 1
    assert record.as_dict()["false_alerts_per_device_day"] == 0.0


def test_invalid_or_non_executable_attempt_receives_no_behavioral_credit() -> None:
    policy = load_evaluation_policy()
    attempt = ExecutionAttempt(
        query_artifact_id="query-a",
        query_sha256="1" * 64,
        output_envelope_valid=True,
        static_policy_valid=False,
        query_valid=False,
        execution_valid=False,
        causal_bounds_valid=True,
        analysis_start=BASE,
        analysis_end=BASE + timedelta(minutes=30),
        result=None,
        error_category="static_policy",
        issues=("hidden label reference",),
    )
    record = evaluate_interval_attempt(
        _identity(),
        attempt,
        scenario_id="scenario-a",
        labels=(_label(),),
        cases=_cases(),
        observation_windows=(_window(),),
        policy=policy,
        causal_audit=None,
    )

    assert not record.behavioral_credit_eligible
    assert not record.behavior_correct
    assert record.correction_success is False
    assert record.interval_metrics is None
    assert record.point_metrics is None
    assert record.contextual_assessment.failure_categories == (
        BehaviorFailureCategory.INVALID,
    )
    assert record.as_dict()["interval_recall"] is None


def test_empty_result_from_valid_query_is_scored_as_missed_behavior() -> None:
    policy = load_evaluation_policy()
    empty_result = QueryResult(
        columns=("DeviceId", "AnomalyStart", "AnomalyEnd", "Score", "Reason"),
        rows=(),
        request_id="request-empty",
    )
    record = evaluate_interval_attempt(
        _identity(),
        _attempt(empty_result),
        scenario_id="scenario-a",
        labels=(_label(),),
        cases=_cases(),
        observation_windows=(_window(),),
        policy=policy,
        causal_audit=_audit(),
    )

    assert record.validity.query_valid
    assert record.validity.execution_valid
    assert record.validity.output_schema_valid
    assert record.behavioral_credit_eligible
    assert not record.behavior_correct
    assert record.correction_success is False
    assert record.interval_metrics is not None
    assert record.interval_metrics.interval_precision is None
    assert record.interval_metrics.interval_recall == 0.0
    assert record.contextual_assessment.failure_categories == (
        BehaviorFailureCategory.MISSED_ANOMALY,
    )


def test_causal_audit_must_use_the_same_execution_cutoff() -> None:
    policy = load_evaluation_policy()
    mismatched_audit = replace(_audit(), analysis_end=BASE + timedelta(minutes=29))
    record = evaluate_interval_attempt(
        _identity(),
        _attempt(),
        scenario_id="scenario-a",
        labels=(_label(),),
        cases=_cases(),
        observation_windows=(_window(),),
        policy=policy,
        causal_audit=mismatched_audit,
    )

    assert not record.behavioral_credit_eligible
    assert record.validity.error_category == "causal_audit_bounds"
    assert record.interval_metrics is None
