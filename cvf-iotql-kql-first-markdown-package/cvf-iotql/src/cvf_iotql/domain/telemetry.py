"""Typed query-visible telemetry, device-profile, and context records."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from math import isfinite

from cvf_iotql.domain._validation import (
    require_half_open_interval,
    require_non_empty,
    require_utc,
)


@dataclass(frozen=True, slots=True)
class TelemetryEvent:
    """One query-visible long-format synthetic telemetry observation."""

    event_time: datetime
    ingestion_time: datetime
    device_id: str
    asset_type: str
    asset_role: str
    site_id: str
    production_line: str | None
    metric: str
    value: float | None
    unit: str
    operating_mode: str | None
    control_setpoint: float | None
    maintenance_window_active: bool
    firmware_version: str
    network_zone: str
    data_quality: str
    sequence_number: int
    scenario_id: str

    def __post_init__(self) -> None:
        require_utc(self.event_time, field_name="event_time")
        require_utc(self.ingestion_time, field_name="ingestion_time")
        if self.ingestion_time < self.event_time:
            raise ValueError("ingestion_time cannot precede event_time")
        for field_name in (
            "device_id",
            "asset_type",
            "asset_role",
            "site_id",
            "metric",
            "unit",
            "firmware_version",
            "network_zone",
            "data_quality",
            "scenario_id",
        ):
            require_non_empty(
                getattr(self, field_name),
                field_name=field_name,
            )
        if self.sequence_number < 0:
            raise ValueError("sequence_number must be non-negative")
        if self.production_line is not None:
            require_non_empty(self.production_line, field_name="production_line")
        if self.operating_mode is not None:
            require_non_empty(self.operating_mode, field_name="operating_mode")
        if self.value is not None and not isfinite(self.value):
            raise ValueError("value must be finite when present")
        if self.control_setpoint is not None and not isfinite(self.control_setpoint):
            raise ValueError("control_setpoint must be finite when present")


@dataclass(frozen=True, slots=True)
class DeviceProfile:
    """Stable synthetic attributes used to generate one query-visible device."""

    device_id: str
    asset_type: str
    asset_role: str
    site_id: str
    production_line: str
    expected_sample_interval_seconds: int
    timezone_name: str
    criticality: str
    approved_maintenance_policy_id: str
    context_version: str
    firmware_version: str
    network_zone: str

    def __post_init__(self) -> None:
        for field_name in (
            "device_id",
            "asset_type",
            "asset_role",
            "site_id",
            "production_line",
            "timezone_name",
            "criticality",
            "approved_maintenance_policy_id",
            "context_version",
            "firmware_version",
            "network_zone",
        ):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        if self.expected_sample_interval_seconds <= 0:
            raise ValueError("expected_sample_interval_seconds must be positive")


@dataclass(frozen=True, slots=True)
class DeviceContext:
    """Effective-time query-visible context for one synthetic device."""

    device_id: str
    effective_from: datetime
    effective_to: datetime
    asset_type: str
    asset_role: str
    site_id: str
    production_line: str | None
    expected_sample_interval_seconds: int
    timezone_name: str
    criticality: str
    approved_maintenance_policy_id: str
    context_version: str

    def __post_init__(self) -> None:
        require_half_open_interval(
            self.effective_from,
            self.effective_to,
            start_name="effective_from",
            end_name="effective_to",
        )
        for field_name in (
            "device_id",
            "asset_type",
            "asset_role",
            "site_id",
            "timezone_name",
            "criticality",
            "approved_maintenance_policy_id",
            "context_version",
        ):
            require_non_empty(
                getattr(self, field_name),
                field_name=field_name,
            )
        if self.expected_sample_interval_seconds <= 0:
            raise ValueError("expected_sample_interval_seconds must be positive")
        if self.production_line is not None:
            require_non_empty(self.production_line, field_name="production_line")
