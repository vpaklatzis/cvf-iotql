"""Contextual behavior classification and paired co-primary metrics."""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite

from cvf_iotql.domain._validation import require_non_empty
from cvf_iotql.evaluation.interval_metrics import MetricInputError
from cvf_iotql.evaluation.models import (
    BehaviorFailureCategory,
    CaseOutcome,
    ContextualAssessment,
    EpisodeRole,
    EvaluationCase,
    EvaluationCaseKind,
    IntervalMetrics,
    LabelInterval,
    PredictionInterval,
)
from cvf_iotql.evaluation.policy import EvaluationPolicy


@dataclass(frozen=True, slots=True)
class EpisodeOutcome:
    """Minimal machine-pairable outcome from one method and episode."""

    record_id: str
    episode_id: str
    pair_id: str
    method: str
    feedback_principle: str
    role: EpisodeRole
    valid: bool
    behavior_correct: bool
    feedback_import_consistent: bool = False

    def __post_init__(self) -> None:
        for field_name in (
            "record_id",
            "episode_id",
            "pair_id",
            "method",
            "feedback_principle",
        ):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        if self.behavior_correct and not self.valid:
            raise ValueError("invalid records cannot be behaviorally correct")


@dataclass(frozen=True, slots=True)
class PairedEpisodeComparison:
    """One reference/adapted comparison with explicit contributions."""

    episode_id: str
    pair_id: str
    feedback_principle: str
    role: EpisodeRole
    reference_record_id: str
    adapted_record_id: str
    reference_correct: bool
    adapted_correct: bool
    correction_gain_contribution: int | None
    spillover_event: bool | None
    preservation_success: bool | None

    def __post_init__(self) -> None:
        for field_name in (
            "episode_id",
            "pair_id",
            "feedback_principle",
            "reference_record_id",
            "adapted_record_id",
        ):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        if self.correction_gain_contribution not in {None, -1, 0, 1}:
            raise ValueError("correction contribution must be null, -1, 0, or 1")


@dataclass(frozen=True, slots=True)
class PairedMetricSlice:
    """Correction and preservation metrics for one explicit episode slice."""

    feedback_principle: str | None
    applicable_pair_count: int
    reference_success_count: int
    adapted_success_count: int
    correction_gain: float | None
    eligible_non_applicable_pair_count: int
    spillover_event_count: int
    spillover_harm: float | None
    preservation_success_count: int
    preservation_rate: float | None

    def __post_init__(self) -> None:
        if self.feedback_principle is not None:
            require_non_empty(self.feedback_principle, field_name="feedback_principle")
        for field_name in (
            "applicable_pair_count",
            "reference_success_count",
            "adapted_success_count",
            "eligible_non_applicable_pair_count",
            "spillover_event_count",
            "preservation_success_count",
        ):
            if getattr(self, field_name) < 0:
                raise ValueError(f"{field_name} must be non-negative")
        if self.correction_gain is not None and (
            not isfinite(self.correction_gain) or not -1 <= self.correction_gain <= 1
        ):
            raise ValueError("correction_gain must be null or in [-1, 1]")
        for field_name in ("spillover_harm", "preservation_rate"):
            value = getattr(self, field_name)
            if value is not None and (not isfinite(value) or not 0 <= value <= 1):
                raise ValueError(f"{field_name} must be null or in [0, 1]")


@dataclass(frozen=True, slots=True)
class PairedEvaluationMetrics:
    """Overall and per-principle paired metrics with episode evidence."""

    reference_method: str
    adapted_method: str
    overall: PairedMetricSlice
    by_feedback_principle: tuple[PairedMetricSlice, ...]
    comparisons: tuple[PairedEpisodeComparison, ...]

    def __post_init__(self) -> None:
        require_non_empty(self.reference_method, field_name="reference_method")
        require_non_empty(self.adapted_method, field_name="adapted_method")
        principles = tuple(
            item.feedback_principle for item in self.by_feedback_principle
        )
        if None in principles or len(set(principles)) != len(principles):
            raise ValueError("per-principle slices must have unique names")


def evaluate_contextual_behavior(
    predictions: tuple[PredictionInterval, ...],
    labels: tuple[LabelInterval, ...],
    cases: tuple[EvaluationCase, ...],
    interval_metrics: IntervalMetrics,
    policy: EvaluationPolicy,
) -> ContextualAssessment:
    """Classify intended, normal, and malicious-preservation behavior."""
    labels_by_id = {label.label_id: label for label in labels}
    if len(labels_by_id) != len(labels):
        raise MetricInputError("label IDs must be unique")
    predictions_by_id = {
        prediction.prediction_id: prediction for prediction in predictions
    }
    if len(predictions_by_id) != len(predictions):
        raise MetricInputError("prediction IDs must be unique")
    if interval_metrics.prediction_count != len(predictions):
        raise MetricInputError("interval metrics use a different prediction set")
    if interval_metrics.label_count != len(labels):
        raise MetricInputError("interval metrics use a different label set")
    matched_label_ids = {match.label_id for match in interval_metrics.matches}
    matched_prediction_ids = {match.prediction_id for match in interval_metrics.matches}
    if len(matched_label_ids) != len(interval_metrics.matches):
        raise MetricInputError("interval metrics reuse a matched label")
    if len(matched_prediction_ids) != len(interval_metrics.matches):
        raise MetricInputError("interval metrics reuse a matched prediction")
    if not matched_label_ids.issubset(labels_by_id):
        raise MetricInputError("interval metrics reference an unknown label")
    if not matched_prediction_ids.issubset(predictions_by_id):
        raise MetricInputError("interval metrics reference an unknown prediction")
    outcomes: list[CaseOutcome] = []
    categories: set[BehaviorFailureCategory] = set()
    for case in cases:
        if case.expected_alert:
            if case.label_id is None or case.label_id not in labels_by_id:
                raise MetricInputError(
                    f"case {case.case_id} references an unknown private label"
                )
            label = labels_by_id[case.label_id]
            _validate_case_label(case, label)
            observed = case.label_id in matched_label_ids
        else:
            observed = any(
                prediction.scenario_id == case.scenario_id
                and prediction.device_id == case.device_id
                and prediction.start < case.end
                and case.start < prediction.end
                for prediction in predictions
            )
        correct = observed is case.expected_alert
        outcomes.append(
            CaseOutcome(
                case_id=case.case_id,
                kind=case.kind,
                expected_alert=case.expected_alert,
                observed_alert=observed,
                correct=correct,
            )
        )
        if correct:
            continue
        categories.add(_failure_for_case(case.kind))
    if interval_metrics.duplicate_alert_count:
        categories.add(BehaviorFailureCategory.DUPLICATE_ALERT)
    ordered_categories = tuple(sorted(categories, key=lambda item: item.value))
    return ContextualAssessment(
        behavior_correct=not ordered_categories,
        failure_categories=ordered_categories,
        cases=tuple(outcomes),
    )


def invalid_contextual_assessment(
    *, causal_leakage: bool = False
) -> ContextualAssessment:
    """Represent invalid attempts explicitly without running behavior metrics."""
    categories = [BehaviorFailureCategory.INVALID]
    if causal_leakage:
        categories.append(BehaviorFailureCategory.CAUSAL_LEAKAGE)
    return ContextualAssessment(
        behavior_correct=False,
        failure_categories=tuple(categories),
        cases=(),
    )


def compute_paired_evaluation_metrics(
    reference: tuple[EpisodeOutcome, ...],
    adapted: tuple[EpisodeOutcome, ...],
    *,
    reference_method: str,
    adapted_method: str,
) -> PairedEvaluationMetrics:
    """Compute Correction Gain and Spillover Harm from exact episode pairs."""
    require_non_empty(reference_method, field_name="reference_method")
    require_non_empty(adapted_method, field_name="adapted_method")
    reference_by_episode = _records_by_episode(
        reference, expected_method=reference_method
    )
    adapted_by_episode = _records_by_episode(adapted, expected_method=adapted_method)
    if set(reference_by_episode) != set(adapted_by_episode):
        raise MetricInputError(
            "reference and adapted methods must cover the same episode IDs"
        )

    comparisons: list[PairedEpisodeComparison] = []
    for episode_id in sorted(reference_by_episode):
        before = reference_by_episode[episode_id]
        after = adapted_by_episode[episode_id]
        if (
            before.pair_id,
            before.feedback_principle,
            before.role,
        ) != (
            after.pair_id,
            after.feedback_principle,
            after.role,
        ):
            raise MetricInputError(f"paired episode metadata differs for {episode_id}")
        correction_contribution: int | None = None
        spillover_event: bool | None = None
        preservation_success: bool | None = None
        if before.role is EpisodeRole.APPLICABLE:
            correction_contribution = int(after.behavior_correct) - int(
                before.behavior_correct
            )
        elif before.role is EpisodeRole.NON_APPLICABLE:
            spillover_event = (
                before.behavior_correct
                and not after.behavior_correct
                and after.feedback_import_consistent
            )
            if before.behavior_correct:
                preservation_success = after.behavior_correct
        comparisons.append(
            PairedEpisodeComparison(
                episode_id=episode_id,
                pair_id=before.pair_id,
                feedback_principle=before.feedback_principle,
                role=before.role,
                reference_record_id=before.record_id,
                adapted_record_id=after.record_id,
                reference_correct=before.behavior_correct,
                adapted_correct=after.behavior_correct,
                correction_gain_contribution=correction_contribution,
                spillover_event=spillover_event,
                preservation_success=preservation_success,
            )
        )

    comparison_tuple = tuple(comparisons)
    principles = sorted(
        {comparison.feedback_principle for comparison in comparison_tuple}
    )
    return PairedEvaluationMetrics(
        reference_method=reference_method,
        adapted_method=adapted_method,
        overall=_aggregate_slice(comparison_tuple, feedback_principle=None),
        by_feedback_principle=tuple(
            _aggregate_slice(
                tuple(
                    comparison
                    for comparison in comparison_tuple
                    if comparison.feedback_principle == principle
                ),
                feedback_principle=principle,
            )
            for principle in principles
        ),
        comparisons=comparison_tuple,
    )


def _aggregate_slice(
    comparisons: tuple[PairedEpisodeComparison, ...],
    *,
    feedback_principle: str | None,
) -> PairedMetricSlice:
    applicable = tuple(
        item for item in comparisons if item.role is EpisodeRole.APPLICABLE
    )
    eligible_non_applicable = tuple(
        item
        for item in comparisons
        if item.role is EpisodeRole.NON_APPLICABLE and item.reference_correct
    )
    reference_successes = sum(item.reference_correct for item in applicable)
    adapted_successes = sum(item.adapted_correct for item in applicable)
    spillovers = sum(item.spillover_event is True for item in eligible_non_applicable)
    preservations = sum(
        item.preservation_success is True for item in eligible_non_applicable
    )
    return PairedMetricSlice(
        feedback_principle=feedback_principle,
        applicable_pair_count=len(applicable),
        reference_success_count=reference_successes,
        adapted_success_count=adapted_successes,
        correction_gain=(
            None
            if not applicable
            else (adapted_successes - reference_successes) / len(applicable)
        ),
        eligible_non_applicable_pair_count=len(eligible_non_applicable),
        spillover_event_count=spillovers,
        spillover_harm=(
            None
            if not eligible_non_applicable
            else spillovers / len(eligible_non_applicable)
        ),
        preservation_success_count=preservations,
        preservation_rate=(
            None
            if not eligible_non_applicable
            else preservations / len(eligible_non_applicable)
        ),
    )


def _records_by_episode(
    records: tuple[EpisodeOutcome, ...], *, expected_method: str
) -> dict[str, EpisodeOutcome]:
    result: dict[str, EpisodeOutcome] = {}
    for record in records:
        if record.method != expected_method:
            raise MetricInputError(
                f"record {record.record_id} does not use method {expected_method}"
            )
        if record.episode_id in result:
            raise MetricInputError("episode IDs must be unique within one method")
        result[record.episode_id] = record
    return result


def _validate_case_label(case: EvaluationCase, label: LabelInterval) -> None:
    if (
        case.scenario_id != label.scenario_id
        or case.device_id != label.device_id
        or case.start != label.start
        or case.end != label.end
    ):
        raise MetricInputError(
            f"case {case.case_id} does not match its private label interval"
        )


def _failure_for_case(kind: EvaluationCaseKind) -> BehaviorFailureCategory:
    if kind is EvaluationCaseKind.NORMAL:
        return BehaviorFailureCategory.FALSE_ALERT
    if kind is EvaluationCaseKind.MALICIOUS_PRESERVATION:
        return BehaviorFailureCategory.MALICIOUS_PRESERVATION_FAILURE
    return BehaviorFailureCategory.MISSED_ANOMALY
