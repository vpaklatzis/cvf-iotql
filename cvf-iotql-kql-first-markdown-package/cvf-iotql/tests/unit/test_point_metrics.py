"""Point-metric tests over explicit opportunity grids and device windows."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from cvf_iotql.evaluation import (
    MetricInputError,
    ObservationWindow,
    PointKey,
    compute_point_metrics,
)

BASE = datetime(2026, 1, 14, tzinfo=UTC)


def _point(
    minute: int,
    *,
    device_id: str = "device-a",
    scenario_id: str = "scenario-a",
) -> PointKey:
    return PointKey(
        scenario_id=scenario_id,
        device_id=device_id,
        timestamp=BASE + timedelta(minutes=minute),
    )


def _window(
    *,
    device_id: str = "device-a",
    scenario_id: str = "scenario-a",
    duration_days: int = 1,
) -> ObservationWindow:
    return ObservationWindow(
        scenario_id=scenario_id,
        device_id=device_id,
        start=BASE,
        end=BASE + timedelta(days=duration_days),
    )


def test_empty_predictions_and_labels_do_not_become_perfect_scores() -> None:
    opportunities = (_point(0), _point(1))
    metrics = compute_point_metrics(
        (), (), opportunities, observation_windows=(_window(),)
    )

    assert metrics.precision is None
    assert metrics.recall is None
    assert metrics.f1 is None
    assert metrics.false_positive_rate == 0.0
    assert metrics.false_alerts_per_device_day == 0.0
    assert metrics.true_negative_count == 2


def test_point_confusion_rates_and_device_day_are_exact() -> None:
    opportunities = tuple(_point(index) for index in range(4))
    labels = (_point(0), _point(1))
    predictions = (_point(0), _point(2))
    metrics = compute_point_metrics(
        predictions,
        labels,
        opportunities,
        observation_windows=(_window(),),
    )

    assert metrics.true_positive_count == 1
    assert metrics.false_positive_count == 1
    assert metrics.false_negative_count == 1
    assert metrics.true_negative_count == 1
    assert metrics.precision == 0.5
    assert metrics.recall == 0.5
    assert metrics.f1 == 0.5
    assert metrics.false_positive_rate == 0.5
    assert metrics.false_alerts_per_device_day == 1.0


def test_empty_predictions_with_labels_have_zero_recall() -> None:
    metrics = compute_point_metrics(
        (),
        (_point(0),),
        (_point(0), _point(1)),
        observation_windows=(_window(),),
    )

    assert metrics.precision is None
    assert metrics.recall == 0.0
    assert metrics.f1 is None


def test_predictions_with_no_labels_have_zero_precision() -> None:
    metrics = compute_point_metrics(
        (_point(0),),
        (),
        (_point(0), _point(1)),
        observation_windows=(_window(),),
    )

    assert metrics.precision == 0.0
    assert metrics.recall is None
    assert metrics.false_positive_rate == 0.5


def test_cross_device_point_at_same_timestamp_does_not_match() -> None:
    device_a = _window(device_id="device-a")
    device_b = _window(device_id="device-b")
    metrics = compute_point_metrics(
        (_point(0, device_id="device-b"),),
        (_point(0, device_id="device-a"),),
        (
            _point(0, device_id="device-a"),
            _point(0, device_id="device-b"),
        ),
        observation_windows=(device_a, device_b),
    )

    assert metrics.true_positive_count == 0
    assert metrics.false_positive_count == 1
    assert metrics.false_negative_count == 1


def test_no_negative_opportunities_yields_undefined_false_positive_rate() -> None:
    metrics = compute_point_metrics(
        (_point(0),),
        (_point(0),),
        (_point(0),),
        observation_windows=(_window(),),
    )

    assert metrics.false_positive_rate is None
    assert metrics.precision == metrics.recall == metrics.f1 == 1.0


def test_point_inputs_require_unique_subset_keys_and_explicit_windows() -> None:
    with pytest.raises(MetricInputError, match="duplicate"):
        compute_point_metrics(
            (_point(0), _point(0)),
            (),
            (_point(0),),
            observation_windows=(_window(),),
        )
    with pytest.raises(MetricInputError, match="labels"):
        compute_point_metrics(
            (),
            (_point(1),),
            (_point(0),),
            observation_windows=(_window(),),
        )
    with pytest.raises(MetricInputError, match="predictions"):
        compute_point_metrics(
            (_point(1),),
            (),
            (_point(0),),
            observation_windows=(_window(),),
        )
    with pytest.raises(MetricInputError, match="required"):
        compute_point_metrics((), (), (_point(0),))


def test_point_at_half_open_window_end_is_outside() -> None:
    short_window = ObservationWindow(
        scenario_id="scenario-a",
        device_id="device-a",
        start=BASE,
        end=BASE + timedelta(minutes=1),
    )
    with pytest.raises(MetricInputError, match="outside"):
        compute_point_metrics(
            (),
            (),
            (_point(1),),
            observation_windows=(short_window,),
        )
