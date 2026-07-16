"""Device-aware half-open interval matching and metric calculation."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from itertools import pairwise
from statistics import fmean

from cvf_iotql.evaluation.models import (
    IntervalMatch,
    IntervalMetrics,
    LabelInterval,
    ObservationWindow,
    PredictionInterval,
)
from cvf_iotql.evaluation.policy import EvaluationPolicy


class MetricInputError(ValueError):
    """Raised when metric inputs cannot define an unambiguous evaluation."""


@dataclass(frozen=True, slots=True)
class _CandidateMatch:
    prediction_index: int
    label_index: int
    intersection_seconds: float
    iou: float
    matched_by: str
    onset_delta_seconds: float
    duration_error_seconds: float
    recovery_delay_seconds: float


def interval_overlap_seconds(
    prediction: PredictionInterval, label: LabelInterval
) -> float:
    """Return half-open temporal intersection duration in seconds."""
    start = max(prediction.start, label.start)
    end = min(prediction.end, label.end)
    if start >= end:
        return 0.0
    return (end - start).total_seconds()


def interval_iou(prediction: PredictionInterval, label: LabelInterval) -> float:
    """Return half-open temporal intersection over union."""
    intersection = interval_overlap_seconds(prediction, label)
    prediction_duration = (prediction.end - prediction.start).total_seconds()
    label_duration = (label.end - label.start).total_seconds()
    union = prediction_duration + label_duration - intersection
    return intersection / union


def intervals_share_dimensions(
    prediction: PredictionInterval, label: LabelInterval
) -> bool:
    """Require both scenario and device identity before temporal matching."""
    return (
        prediction.scenario_id == label.scenario_id
        and prediction.device_id == label.device_id
    )


def is_match_eligible(
    prediction: PredictionInterval,
    label: LabelInterval,
    policy: EvaluationPolicy,
) -> bool:
    """Apply the frozen IoU-or-onset primary matching rule."""
    if not intervals_share_dimensions(prediction, label):
        return False
    if interval_iou(prediction, label) >= policy.minimum_interval_iou:
        return True
    onset_delta = (prediction.start - label.start).total_seconds()
    return (
        -label.tolerance_before_seconds <= onset_delta <= label.tolerance_after_seconds
    )


def compute_interval_metrics(
    predictions: tuple[PredictionInterval, ...],
    labels: tuple[LabelInterval, ...],
    policy: EvaluationPolicy,
    *,
    observation_windows: tuple[ObservationWindow, ...] = (),
) -> IntervalMetrics:
    """Match intervals one-to-one and calculate all frozen pilot metrics."""
    _require_unique_ids(
        (prediction.prediction_id for prediction in predictions),
        field_name="prediction_id",
    )
    _require_unique_ids((label.label_id for label in labels), field_name="label_id")
    device_days = _validated_device_days(
        observation_windows, predictions=predictions, labels=labels
    )

    candidates = _candidate_matches(predictions, labels, policy)
    assignments = _maximum_cardinality_assignments(predictions, labels, candidates)
    candidate_by_pair = {
        (candidate.prediction_index, candidate.label_index): candidate
        for candidate in candidates
    }
    matches = tuple(
        _public_match(
            candidate_by_pair[(prediction_index, label_index)],
            predictions=predictions,
            labels=labels,
        )
        for prediction_index, label_index in sorted(
            assignments.items(), key=lambda item: predictions[item[0]].prediction_id
        )
    )
    matched_prediction_indices = set(assignments)
    matched_label_indices = set(assignments.values())
    eligible_prediction_indices = {
        candidate.prediction_index for candidate in candidates
    }
    duplicate_count = len(eligible_prediction_indices - matched_prediction_indices)
    false_positive_count = len(predictions) - len(matches)
    missed_label_count = len(labels) - len(matches)
    matched_device_keys = {
        (labels[index].scenario_id, labels[index].device_id)
        for index in matched_label_indices
    }
    affected_device_keys = {(label.scenario_id, label.device_id) for label in labels}
    missed_device_count = len(affected_device_keys - matched_device_keys)

    onset_deltas = [match.onset_delta_seconds for match in matches]
    detection_delays = [delta for delta in onset_deltas if delta >= 0]
    early_warning_leads = [-delta for delta in onset_deltas if delta < 0]
    absolute_duration_errors = [abs(match.duration_error_seconds) for match in matches]
    recovery_delays = [match.recovery_delay_seconds for match in matches]

    return IntervalMetrics(
        prediction_count=len(predictions),
        label_count=len(labels),
        matched_prediction_count=len(matches),
        matched_label_count=len(matches),
        false_positive_count=false_positive_count,
        missed_label_count=missed_label_count,
        duplicate_alert_count=duplicate_count,
        missed_device_count=missed_device_count,
        interval_precision=_ratio(len(matches), len(predictions)),
        interval_recall=_ratio(len(matches), len(labels)),
        mean_detection_delay_seconds=_mean(detection_delays),
        mean_early_warning_lead_seconds=_mean(early_warning_leads),
        mean_absolute_duration_error_seconds=_mean(absolute_duration_errors),
        mean_recovery_delay_seconds=_mean(recovery_delays),
        false_alerts_per_device_day=(
            None if device_days is None else false_positive_count / device_days
        ),
        evaluated_device_days=device_days,
        matches=matches,
    )


def _candidate_matches(
    predictions: tuple[PredictionInterval, ...],
    labels: tuple[LabelInterval, ...],
    policy: EvaluationPolicy,
) -> tuple[_CandidateMatch, ...]:
    candidates: list[_CandidateMatch] = []
    for prediction_index, prediction in enumerate(predictions):
        for label_index, label in enumerate(labels):
            if not is_match_eligible(prediction, label, policy):
                continue
            intersection = interval_overlap_seconds(prediction, label)
            iou = interval_iou(prediction, label)
            onset_delta = (prediction.start - label.start).total_seconds()
            prediction_duration = (prediction.end - prediction.start).total_seconds()
            label_duration = (label.end - label.start).total_seconds()
            candidates.append(
                _CandidateMatch(
                    prediction_index=prediction_index,
                    label_index=label_index,
                    intersection_seconds=intersection,
                    iou=iou,
                    matched_by=(
                        "iou"
                        if iou >= policy.minimum_interval_iou
                        else "onset_tolerance"
                    ),
                    onset_delta_seconds=onset_delta,
                    duration_error_seconds=prediction_duration - label_duration,
                    recovery_delay_seconds=(prediction.end - label.end).total_seconds(),
                )
            )
    return tuple(candidates)


def _maximum_cardinality_assignments(
    predictions: tuple[PredictionInterval, ...],
    labels: tuple[LabelInterval, ...],
    candidates: tuple[_CandidateMatch, ...],
) -> dict[int, int]:
    by_prediction: dict[int, list[_CandidateMatch]] = defaultdict(list)
    for candidate in candidates:
        by_prediction[candidate.prediction_index].append(candidate)
    for prediction_candidates in by_prediction.values():
        prediction_candidates.sort(
            key=lambda candidate: (
                -candidate.iou,
                abs(candidate.onset_delta_seconds),
                labels[candidate.label_index].label_id,
            )
        )

    label_to_prediction: dict[int, int] = {}

    def augment(prediction_index: int, seen_labels: set[int]) -> bool:
        for candidate in by_prediction[prediction_index]:
            label_index = candidate.label_index
            if label_index in seen_labels:
                continue
            seen_labels.add(label_index)
            previous = label_to_prediction.get(label_index)
            if previous is None or augment(previous, seen_labels):
                label_to_prediction[label_index] = prediction_index
                return True
        return False

    prediction_order = sorted(
        by_prediction,
        key=lambda index: (
            len(by_prediction[index]),
            predictions[index].prediction_id,
        ),
    )
    for prediction_index in prediction_order:
        augment(prediction_index, set())
    return {
        prediction_index: label_index
        for label_index, prediction_index in label_to_prediction.items()
    }


def _public_match(
    candidate: _CandidateMatch,
    *,
    predictions: tuple[PredictionInterval, ...],
    labels: tuple[LabelInterval, ...],
) -> IntervalMatch:
    return IntervalMatch(
        prediction_id=predictions[candidate.prediction_index].prediction_id,
        label_id=labels[candidate.label_index].label_id,
        intersection_seconds=candidate.intersection_seconds,
        iou=candidate.iou,
        matched_by=candidate.matched_by,
        onset_delta_seconds=candidate.onset_delta_seconds,
        duration_error_seconds=candidate.duration_error_seconds,
        recovery_delay_seconds=candidate.recovery_delay_seconds,
    )


def _validated_device_days(
    windows: tuple[ObservationWindow, ...],
    *,
    predictions: tuple[PredictionInterval, ...],
    labels: tuple[LabelInterval, ...],
) -> float | None:
    if not windows:
        return None
    grouped: dict[tuple[str, str], list[ObservationWindow]] = defaultdict(list)
    for window in windows:
        grouped[(window.scenario_id, window.device_id)].append(window)
    for key, device_windows in grouped.items():
        ordered = sorted(device_windows, key=lambda window: (window.start, window.end))
        for previous, current in pairwise(ordered):
            if current.start < previous.end:
                raise MetricInputError(
                    f"observation windows overlap for {key[0]}/{key[1]}"
                )
    for prediction in predictions:
        _require_interval_in_window(prediction, grouped)
    for label in labels:
        _require_interval_in_window(label, grouped)
    return sum(window.duration_seconds for window in windows) / 86_400


def _require_interval_in_window(
    interval: PredictionInterval | LabelInterval,
    grouped: dict[tuple[str, str], list[ObservationWindow]],
) -> None:
    """Require one prediction or label to lie inside its device exposure."""
    key = (interval.scenario_id, interval.device_id)
    if not any(
        window.start <= interval.start and interval.end <= window.end
        for window in grouped.get(key, ())
    ):
        raise MetricInputError(
            "prediction or label lies outside its observation window"
        )


def _require_unique_ids(values: Iterable[str], *, field_name: str) -> None:
    identifiers = tuple(values)
    if len(set(identifiers)) != len(identifiers):
        raise MetricInputError(f"{field_name} values must be unique")


def _ratio(numerator: int, denominator: int) -> float | None:
    return None if denominator == 0 else numerator / denominator


def _mean(values: list[float]) -> float | None:
    return None if not values else fmean(values)
