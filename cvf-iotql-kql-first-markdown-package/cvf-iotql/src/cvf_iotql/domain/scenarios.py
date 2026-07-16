"""Typed placeholders for scenario-oracle and hidden-label records."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from cvf_iotql.domain._validation import (
    require_half_open_interval,
    require_non_empty,
)


class AnomalyType(StrEnum):
    """Private anomaly vocabulary used only by the scenario oracle."""

    HEATER_STUCK_ON_DURING_COOLING = "heater_stuck_on_during_cooling"
    DEVICE_PUBLISH_RATE_INCREASE = "device_publish_rate_increase"
    TELEMETRY_OUTAGE = "telemetry_outage"


@dataclass(frozen=True, slots=True)
class OperatingStateInterval:
    """Canonical operating state over the half-open interval ``[start, end)``."""

    device_id: str
    state: str
    start: datetime
    end: datetime
    source: str
    visible_to_query: bool

    def __post_init__(self) -> None:
        require_half_open_interval(
            self.start,
            self.end,
            start_name="start",
            end_name="end",
        )
        for field_name in ("device_id", "state", "source"):
            require_non_empty(getattr(self, field_name), field_name=field_name)


@dataclass(frozen=True, slots=True)
class HiddenAnomalyInterval:
    """Evaluation-only anomaly interval kept separate from telemetry records."""

    label_id: str
    scenario_id: str
    device_id: str
    anomaly_start: datetime
    anomaly_end: datetime
    anomaly_type: AnomalyType
    severity: str
    root_cause: str
    expected_detection: bool
    tolerance_before_seconds: int
    tolerance_after_seconds: int
    generator_version: str
    seed: int

    def __post_init__(self) -> None:
        require_half_open_interval(
            self.anomaly_start,
            self.anomaly_end,
            start_name="anomaly_start",
            end_name="anomaly_end",
        )
        for field_name in (
            "label_id",
            "scenario_id",
            "device_id",
            "anomaly_type",
            "severity",
            "root_cause",
            "generator_version",
        ):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        if self.tolerance_before_seconds < 0 or self.tolerance_after_seconds < 0:
            raise ValueError("anomaly tolerances must be non-negative")
        if self.seed < 0:
            raise ValueError("seed must be non-negative")
        if not isinstance(self.anomaly_type, AnomalyType):
            raise ValueError("anomaly_type must be an AnomalyType")
