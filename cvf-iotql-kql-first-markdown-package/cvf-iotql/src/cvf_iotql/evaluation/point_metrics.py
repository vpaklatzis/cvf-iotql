"""Exact-grid point metrics with explicit true-negative opportunities."""

from __future__ import annotations

from collections import defaultdict
from itertools import pairwise

from cvf_iotql.evaluation.interval_metrics import MetricInputError
from cvf_iotql.evaluation.models import ObservationWindow, PointKey, PointMetrics


def compute_point_metrics(
    predictions: tuple[PointKey, ...],
    labels: tuple[PointKey, ...],
    opportunities: tuple[PointKey, ...],
    *,
    observation_windows: tuple[ObservationWindow, ...] = (),
) -> PointMetrics:
    """Calculate point metrics over an explicit scenario/device/time grid."""
    prediction_set = _unique_points(predictions, field_name="predictions")
    label_set = _unique_points(labels, field_name="labels")
    opportunity_set = _unique_points(opportunities, field_name="opportunities")
    if not label_set.issubset(opportunity_set):
        raise MetricInputError("labels must be a subset of opportunities")
    if not prediction_set.issubset(opportunity_set):
        raise MetricInputError("predictions must be a subset of opportunities")
    device_days = _validated_device_days(observation_windows, opportunity_set)

    true_positives = prediction_set & label_set
    false_positives = prediction_set - label_set
    false_negatives = label_set - prediction_set
    true_negatives = opportunity_set - prediction_set - label_set
    precision = _ratio(len(true_positives), len(prediction_set))
    recall = _ratio(len(true_positives), len(label_set))
    f1 = _f1(precision, recall)
    false_positive_rate = _ratio(
        len(false_positives), len(false_positives) + len(true_negatives)
    )
    return PointMetrics(
        prediction_count=len(prediction_set),
        label_count=len(label_set),
        opportunity_count=len(opportunity_set),
        true_positive_count=len(true_positives),
        false_positive_count=len(false_positives),
        false_negative_count=len(false_negatives),
        true_negative_count=len(true_negatives),
        precision=precision,
        recall=recall,
        f1=f1,
        false_positive_rate=false_positive_rate,
        false_alerts_per_device_day=(
            None if device_days is None else len(false_positives) / device_days
        ),
        evaluated_device_days=device_days,
    )


def _unique_points(points: tuple[PointKey, ...], *, field_name: str) -> set[PointKey]:
    values = set(points)
    if len(values) != len(points):
        raise MetricInputError(f"{field_name} must not contain duplicate keys")
    return values


def _validated_device_days(
    windows: tuple[ObservationWindow, ...], opportunities: set[PointKey]
) -> float | None:
    if not windows:
        if opportunities:
            raise MetricInputError(
                "observation_windows are required for a non-empty point grid"
            )
        return None
    grouped: dict[tuple[str, str], list[ObservationWindow]] = defaultdict(list)
    for window in windows:
        grouped[(window.scenario_id, window.device_id)].append(window)
    for key, values in grouped.items():
        ordered = sorted(values, key=lambda window: (window.start, window.end))
        for previous, current in pairwise(ordered):
            if current.start < previous.end:
                raise MetricInputError(
                    f"observation windows overlap for {key[0]}/{key[1]}"
                )
    for point in opportunities:
        key = (point.scenario_id, point.device_id)
        if not any(
            window.start <= point.timestamp < window.end
            for window in grouped.get(key, ())
        ):
            raise MetricInputError("point opportunity lies outside its device window")
    return sum(window.duration_seconds for window in windows) / 86_400


def _ratio(numerator: int, denominator: int) -> float | None:
    return None if denominator == 0 else numerator / denominator


def _f1(precision: float | None, recall: float | None) -> float | None:
    if precision is None or recall is None:
        return None
    if precision + recall == 0:
        return 0.0
    return 2 * precision * recall / (precision + recall)
