"""Edge-case tests for frozen half-open interval matching and metrics."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from cvf_iotql.evaluation import (
    LabelInterval,
    MetricInputError,
    ObservationWindow,
    PredictionInterval,
    compute_interval_metrics,
    interval_iou,
    interval_overlap_seconds,
    load_evaluation_policy,
)

BASE = datetime(2026, 1, 14, 10, 0, tzinfo=UTC)
POLICY = load_evaluation_policy()


def _prediction(
    prediction_id: str,
    start_minutes: float,
    end_minutes: float,
    *,
    device_id: str = "device-a",
    scenario_id: str = "scenario-a",
) -> PredictionInterval:
    return PredictionInterval(
        prediction_id=prediction_id,
        scenario_id=scenario_id,
        device_id=device_id,
        start=BASE + timedelta(minutes=start_minutes),
        end=BASE + timedelta(minutes=end_minutes),
    )


def _label(
    label_id: str,
    start_minutes: float,
    end_minutes: float,
    *,
    device_id: str = "device-a",
    scenario_id: str = "scenario-a",
    tolerance_before_seconds: int = 0,
    tolerance_after_seconds: int = 0,
) -> LabelInterval:
    return LabelInterval(
        label_id=label_id,
        scenario_id=scenario_id,
        device_id=device_id,
        start=BASE + timedelta(minutes=start_minutes),
        end=BASE + timedelta(minutes=end_minutes),
        tolerance_before_seconds=tolerance_before_seconds,
        tolerance_after_seconds=tolerance_after_seconds,
    )


def _window(
    *,
    device_id: str = "device-a",
    scenario_id: str = "scenario-a",
    start_minutes: float = 0,
    end_minutes: float = 60,
) -> ObservationWindow:
    return ObservationWindow(
        scenario_id=scenario_id,
        device_id=device_id,
        start=BASE + timedelta(minutes=start_minutes),
        end=BASE + timedelta(minutes=end_minutes),
    )


def test_empty_predictions_and_labels_have_undefined_precision_and_recall() -> None:
    metrics = compute_interval_metrics((), (), POLICY)

    assert metrics.prediction_count == metrics.label_count == 0
    assert metrics.interval_precision is None
    assert metrics.interval_recall is None
    assert metrics.matches == ()
    assert metrics.false_alerts_per_device_day is None


def test_empty_predictions_with_label_have_zero_recall_and_one_missed_device() -> None:
    metrics = compute_interval_metrics((), (_label("label-a", 0, 10),), POLICY)

    assert metrics.interval_precision is None
    assert metrics.interval_recall == 0.0
    assert metrics.missed_label_count == 1
    assert metrics.missed_device_count == 1


def test_prediction_with_no_labels_has_zero_precision_and_undefined_recall() -> None:
    metrics = compute_interval_metrics(
        (_prediction("prediction-a", 0, 10),), (), POLICY
    )

    assert metrics.interval_precision == 0.0
    assert metrics.interval_recall is None
    assert metrics.false_positive_count == 1


def test_exact_interval_match_has_perfect_separate_metrics() -> None:
    prediction = _prediction("prediction-a", 0, 10)
    label = _label("label-a", 0, 10)
    metrics = compute_interval_metrics(
        (prediction,), (label,), POLICY, observation_windows=(_window(),)
    )

    assert interval_overlap_seconds(prediction, label) == 600
    assert interval_iou(prediction, label) == 1.0
    assert metrics.interval_precision == 1.0
    assert metrics.interval_recall == 1.0
    assert metrics.duplicate_alert_count == 0
    assert metrics.missed_device_count == 0
    assert metrics.mean_detection_delay_seconds == 0.0
    assert metrics.mean_early_warning_lead_seconds is None
    assert metrics.mean_absolute_duration_error_seconds == 0.0
    assert metrics.mean_recovery_delay_seconds == 0.0
    assert metrics.false_alerts_per_device_day == 0.0
    assert metrics.matches[0].matched_by == "iou"


@pytest.mark.parametrize(
    ("start_minutes", "expected_match"),
    [(6, False), (5, True), (4, True)],
)
def test_partial_overlap_below_and_above_frozen_iou_threshold(
    start_minutes: float, expected_match: bool
) -> None:
    metrics = compute_interval_metrics(
        (_prediction("prediction-a", start_minutes, 10),),
        (_label("label-a", 0, 10),),
        POLICY,
    )

    assert bool(metrics.matches) is expected_match
    assert metrics.interval_recall == (1.0 if expected_match else 0.0)


def test_half_open_adjacent_intervals_do_not_overlap() -> None:
    prediction = _prediction("prediction-a", -5, 0)
    label = _label("label-a", 0, 5)
    metrics = compute_interval_metrics((prediction,), (label,), POLICY)

    assert interval_overlap_seconds(prediction, label) == 0.0
    assert interval_iou(prediction, label) == 0.0
    assert metrics.matches == ()


def test_label_onset_tolerance_can_match_below_iou_threshold() -> None:
    metrics = compute_interval_metrics(
        (_prediction("prediction-a", 0.5, 1.5),),
        (_label("label-a", 0, 10, tolerance_after_seconds=60),),
        POLICY,
    )

    assert metrics.interval_recall == 1.0
    assert metrics.matches[0].matched_by == "onset_tolerance"


def test_label_onset_outside_tolerance_does_not_match() -> None:
    metrics = compute_interval_metrics(
        (_prediction("prediction-a", 1.1, 2.1),),
        (_label("label-a", 0, 10, tolerance_after_seconds=60),),
        POLICY,
    )

    assert metrics.interval_recall == 0.0
    assert metrics.matches == ()


def test_duplicate_predictions_count_as_false_positive_and_duplicate_alert() -> None:
    predictions = (
        _prediction("prediction-a", 0, 10),
        _prediction("prediction-b", 0, 10),
    )
    metrics = compute_interval_metrics(predictions, (_label("label-a", 0, 10),), POLICY)

    assert metrics.matched_prediction_count == 1
    assert metrics.interval_precision == 0.5
    assert metrics.interval_recall == 1.0
    assert metrics.false_positive_count == 1
    assert metrics.duplicate_alert_count == 1


def test_one_prediction_can_match_only_one_of_multiple_labels() -> None:
    metrics = compute_interval_metrics(
        (_prediction("prediction-a", 0, 9),),
        (_label("label-a", 0, 5), _label("label-b", 4, 9)),
        POLICY,
    )

    assert metrics.matched_prediction_count == 1
    assert metrics.interval_precision == 1.0
    assert metrics.interval_recall == 0.5
    assert metrics.missed_label_count == 1


def test_ambiguous_assignment_is_stable_across_input_order() -> None:
    predictions = (
        _prediction("prediction-a", 0, 10),
        _prediction("prediction-b", 0, 10),
    )
    labels = (
        _label("label-a", 0, 10),
        _label("label-b", 0, 10),
    )

    first = compute_interval_metrics(predictions, labels, POLICY)
    reordered = compute_interval_metrics(
        tuple(reversed(predictions)), tuple(reversed(labels)), POLICY
    )

    assert tuple(
        (match.prediction_id, match.label_id) for match in first.matches
    ) == tuple((match.prediction_id, match.label_id) for match in reordered.matches)


@pytest.mark.parametrize(
    ("prediction_device", "prediction_scenario"),
    [("device-b", "scenario-a"), ("device-a", "scenario-b")],
)
def test_cross_device_or_scenario_temporal_overlap_never_matches(
    prediction_device: str, prediction_scenario: str
) -> None:
    metrics = compute_interval_metrics(
        (
            _prediction(
                "prediction-a",
                0,
                10,
                device_id=prediction_device,
                scenario_id=prediction_scenario,
            ),
        ),
        (_label("label-a", 0, 10),),
        POLICY,
    )

    assert metrics.interval_precision == 0.0
    assert metrics.interval_recall == 0.0


def test_early_warning_duration_error_and_late_recovery_are_separate() -> None:
    metrics = compute_interval_metrics(
        (_prediction("prediction-a", -2, 12),),
        (_label("label-a", 0, 10),),
        POLICY,
    )

    assert metrics.mean_detection_delay_seconds is None
    assert metrics.mean_early_warning_lead_seconds == 120.0
    assert metrics.mean_absolute_duration_error_seconds == 240.0
    assert metrics.mean_recovery_delay_seconds == 120.0
    assert metrics.matches[0].onset_delta_seconds == -120.0


def test_recovery_delay_can_be_negative_when_prediction_ends_early() -> None:
    metrics = compute_interval_metrics(
        (_prediction("prediction-a", 0, 8),),
        (_label("label-a", 0, 10),),
        POLICY,
    )

    assert metrics.mean_recovery_delay_seconds == -120.0
    assert metrics.mean_absolute_duration_error_seconds == 120.0


def test_missed_device_count_counts_devices_with_no_matched_label() -> None:
    metrics = compute_interval_metrics(
        (_prediction("prediction-a", 0, 10),),
        (
            _label("label-a", 0, 10),
            _label("label-b", 0, 10, device_id="device-b"),
        ),
        POLICY,
    )

    assert metrics.missed_label_count == 1
    assert metrics.missed_device_count == 1


def test_false_alerts_per_device_day_uses_explicit_half_open_windows() -> None:
    metrics = compute_interval_metrics(
        (_prediction("prediction-a", 0, 10),),
        (),
        POLICY,
        observation_windows=(_window(end_minutes=24 * 60),),
    )

    assert metrics.evaluated_device_days == 1.0
    assert metrics.false_alerts_per_device_day == 1.0


def test_duplicate_ids_and_invalid_observation_windows_fail_loudly() -> None:
    with pytest.raises(MetricInputError, match="prediction_id"):
        compute_interval_metrics(
            (
                _prediction("duplicate", 0, 5),
                _prediction("duplicate", 5, 10),
            ),
            (),
            POLICY,
        )
    with pytest.raises(MetricInputError, match="outside"):
        compute_interval_metrics(
            (_prediction("prediction-a", 0, 10),),
            (),
            POLICY,
            observation_windows=(_window(start_minutes=20, end_minutes=30),),
        )
    with pytest.raises(MetricInputError, match="overlap"):
        compute_interval_metrics(
            (),
            (),
            POLICY,
            observation_windows=(
                _window(start_minutes=0, end_minutes=20),
                _window(start_minutes=10, end_minutes=30),
            ),
        )
