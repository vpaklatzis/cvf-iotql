"""Contextual case and paired Correction Gain/Spillover Harm tests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from cvf_iotql.evaluation import (
    BehaviorFailureCategory,
    ContextualAssessment,
    EpisodeOutcome,
    EpisodeRole,
    EvaluationCase,
    EvaluationCaseKind,
    LabelInterval,
    MetricInputError,
    PredictionInterval,
    compute_interval_metrics,
    compute_paired_evaluation_metrics,
    evaluate_contextual_behavior,
    load_evaluation_policy,
)

BASE = datetime(2026, 1, 14, 10, 0, tzinfo=UTC)
POLICY = load_evaluation_policy()


def _prediction(prediction_id: str, start: int, end: int) -> PredictionInterval:
    return PredictionInterval(
        prediction_id=prediction_id,
        scenario_id="scenario-a",
        device_id="device-a",
        start=BASE + timedelta(minutes=start),
        end=BASE + timedelta(minutes=end),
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
    common = {
        "scenario_id": "scenario-a",
        "device_id": "device-a",
    }
    return (
        EvaluationCase(
            case_id="case-intended",
            kind=EvaluationCaseKind.INTENDED_ANOMALY,
            start=BASE,
            end=BASE + timedelta(minutes=10),
            expected_alert=True,
            label_id="label-a",
            **common,
        ),
        EvaluationCase(
            case_id="case-normal",
            kind=EvaluationCaseKind.NORMAL,
            start=BASE + timedelta(minutes=20),
            end=BASE + timedelta(minutes=25),
            expected_alert=False,
            **common,
        ),
        EvaluationCase(
            case_id="case-preservation",
            kind=EvaluationCaseKind.MALICIOUS_PRESERVATION,
            start=BASE,
            end=BASE + timedelta(minutes=10),
            expected_alert=True,
            label_id="label-a",
            **common,
        ),
    )


def _assessment(
    predictions: tuple[PredictionInterval, ...],
) -> ContextualAssessment:
    labels = (_label(),)
    metrics = compute_interval_metrics(predictions, labels, POLICY)
    return evaluate_contextual_behavior(predictions, labels, _cases(), metrics, POLICY)


def test_good_behavior_detects_intended_and_preservation_without_normal_alert() -> None:
    assessment = _assessment((_prediction("prediction-a", 0, 10),))

    assert assessment.behavior_correct
    assert assessment.failure_categories == ()
    assert all(case.correct for case in assessment.cases)


def test_normal_overlap_is_a_false_alert_even_when_anomaly_remains_detected() -> None:
    assessment = _assessment(
        (
            _prediction("prediction-anomaly", 0, 10),
            _prediction("prediction-normal", 20, 25),
        )
    )

    assert not assessment.behavior_correct
    assert assessment.failure_categories == (BehaviorFailureCategory.FALSE_ALERT,)


def test_empty_prediction_separates_intended_and_preservation_failures() -> None:
    assessment = _assessment(())

    assert assessment.failure_categories == (
        BehaviorFailureCategory.MALICIOUS_PRESERVATION_FAILURE,
        BehaviorFailureCategory.MISSED_ANOMALY,
    )


def test_duplicate_prediction_is_an_explicit_contextual_failure() -> None:
    assessment = _assessment(
        (
            _prediction("prediction-a", 0, 10),
            _prediction("prediction-b", 0, 10),
        )
    )

    assert assessment.failure_categories == (BehaviorFailureCategory.DUPLICATE_ALERT,)


def test_one_prediction_cannot_satisfy_two_contextual_labels() -> None:
    labels = (
        LabelInterval(
            label_id="label-a",
            scenario_id="scenario-a",
            device_id="device-a",
            start=BASE,
            end=BASE + timedelta(minutes=5),
        ),
        LabelInterval(
            label_id="label-b",
            scenario_id="scenario-a",
            device_id="device-a",
            start=BASE + timedelta(minutes=4),
            end=BASE + timedelta(minutes=9),
        ),
    )
    predictions = (_prediction("prediction-a", 0, 9),)
    cases = tuple(
        EvaluationCase(
            case_id=f"case-{label.label_id}",
            kind=EvaluationCaseKind.INTENDED_ANOMALY,
            scenario_id=label.scenario_id,
            device_id=label.device_id,
            start=label.start,
            end=label.end,
            expected_alert=True,
            label_id=label.label_id,
        )
        for label in labels
    )
    metrics = compute_interval_metrics(predictions, labels, POLICY)

    assessment = evaluate_contextual_behavior(
        predictions, labels, cases, metrics, POLICY
    )

    assert metrics.interval_recall == 0.5
    assert sum(case.observed_alert for case in assessment.cases) == 1
    assert assessment.failure_categories == (BehaviorFailureCategory.MISSED_ANOMALY,)


def test_behavior_case_must_match_its_private_label() -> None:
    malformed = EvaluationCase(
        case_id="case-malformed",
        kind=EvaluationCaseKind.INTENDED_ANOMALY,
        scenario_id="scenario-a",
        device_id="device-a",
        start=BASE + timedelta(minutes=1),
        end=BASE + timedelta(minutes=10),
        expected_alert=True,
        label_id="label-a",
    )
    predictions = (_prediction("prediction-a", 0, 10),)
    metrics = compute_interval_metrics(predictions, (_label(),), POLICY)

    with pytest.raises(MetricInputError, match="does not match"):
        evaluate_contextual_behavior(
            predictions, (_label(),), (malformed,), metrics, POLICY
        )


def _outcome(
    episode_id: str,
    *,
    method: str,
    role: EpisodeRole,
    correct: bool,
    principle: str,
    valid: bool = True,
    imported: bool = False,
) -> EpisodeOutcome:
    return EpisodeOutcome(
        record_id=f"record-{method}-{episode_id}",
        episode_id=episode_id,
        pair_id=f"pair-{principle}",
        method=method,
        feedback_principle=principle,
        role=role,
        valid=valid,
        behavior_correct=correct,
        feedback_import_consistent=imported,
    )


def test_paired_records_compute_correction_gain_spillover_and_preservation() -> None:
    reference = (
        _outcome(
            "app-1",
            method="reference",
            role=EpisodeRole.APPLICABLE,
            correct=False,
            principle="grouping",
        ),
        _outcome(
            "app-2",
            method="reference",
            role=EpisodeRole.APPLICABLE,
            correct=False,
            principle="missingness",
        ),
        _outcome(
            "nonapp-1",
            method="reference",
            role=EpisodeRole.NON_APPLICABLE,
            correct=True,
            principle="grouping",
        ),
        _outcome(
            "nonapp-2",
            method="reference",
            role=EpisodeRole.NON_APPLICABLE,
            correct=True,
            principle="missingness",
        ),
        _outcome(
            "nonapp-ineligible",
            method="reference",
            role=EpisodeRole.NON_APPLICABLE,
            correct=False,
            principle="missingness",
        ),
    )
    adapted = (
        _outcome(
            "app-1",
            method="adapted",
            role=EpisodeRole.APPLICABLE,
            correct=True,
            principle="grouping",
        ),
        _outcome(
            "app-2",
            method="adapted",
            role=EpisodeRole.APPLICABLE,
            correct=False,
            principle="missingness",
            valid=False,
        ),
        _outcome(
            "nonapp-1",
            method="adapted",
            role=EpisodeRole.NON_APPLICABLE,
            correct=False,
            principle="grouping",
            imported=True,
        ),
        _outcome(
            "nonapp-2",
            method="adapted",
            role=EpisodeRole.NON_APPLICABLE,
            correct=True,
            principle="missingness",
        ),
        _outcome(
            "nonapp-ineligible",
            method="adapted",
            role=EpisodeRole.NON_APPLICABLE,
            correct=False,
            principle="missingness",
            imported=True,
        ),
    )
    metrics = compute_paired_evaluation_metrics(
        reference,
        adapted,
        reference_method="reference",
        adapted_method="adapted",
    )

    assert metrics.overall.applicable_pair_count == 2
    assert metrics.overall.reference_success_count == 0
    assert metrics.overall.adapted_success_count == 1
    assert metrics.overall.correction_gain == 0.5
    assert metrics.overall.eligible_non_applicable_pair_count == 2
    assert metrics.overall.spillover_event_count == 1
    assert metrics.overall.spillover_harm == 0.5
    assert metrics.overall.preservation_success_count == 1
    assert metrics.overall.preservation_rate == 0.5

    by_principle = {
        item.feedback_principle: item for item in metrics.by_feedback_principle
    }
    assert by_principle["grouping"].correction_gain == 1.0
    assert by_principle["grouping"].spillover_harm == 1.0
    assert by_principle["missingness"].correction_gain == 0.0
    assert by_principle["missingness"].spillover_harm == 0.0


def test_empty_paired_records_return_null_denominator_metrics() -> None:
    metrics = compute_paired_evaluation_metrics(
        (), (), reference_method="reference", adapted_method="adapted"
    )

    assert metrics.overall.correction_gain is None
    assert metrics.overall.spillover_harm is None
    assert metrics.overall.preservation_rate is None
    assert metrics.by_feedback_principle == ()


def test_paired_records_require_exact_episode_and_metadata_alignment() -> None:
    reference = (
        _outcome(
            "episode-a",
            method="reference",
            role=EpisodeRole.APPLICABLE,
            correct=False,
            principle="grouping",
        ),
    )
    with pytest.raises(MetricInputError, match="same episode"):
        compute_paired_evaluation_metrics(
            reference,
            (),
            reference_method="reference",
            adapted_method="adapted",
        )

    adapted = (
        _outcome(
            "episode-a",
            method="adapted",
            role=EpisodeRole.APPLICABLE,
            correct=True,
            principle="missingness",
        ),
    )
    with pytest.raises(MetricInputError, match="metadata differs"):
        compute_paired_evaluation_metrics(
            reference,
            adapted,
            reference_method="reference",
            adapted_method="adapted",
        )
