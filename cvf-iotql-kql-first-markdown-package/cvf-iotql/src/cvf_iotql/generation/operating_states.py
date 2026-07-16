"""Deterministic half-open operating-state schedule construction."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timedelta

from cvf_iotql.domain import OperatingStateInterval
from cvf_iotql.domain._validation import require_utc


def build_state_schedule(
    *,
    device_id: str,
    start: datetime,
    segments: Sequence[tuple[str, int]],
) -> tuple[OperatingStateInterval, ...]:
    """Build contiguous state intervals from positive minute durations."""
    require_utc(start, field_name="start")
    if not segments:
        raise ValueError("state schedule must contain at least one segment")
    cursor = start
    intervals: list[OperatingStateInterval] = []
    for state, duration_minutes in segments:
        if duration_minutes <= 0:
            raise ValueError("state segment durations must be positive")
        end = cursor + timedelta(minutes=duration_minutes)
        intervals.append(
            OperatingStateInterval(
                device_id=device_id,
                state=state,
                start=cursor,
                end=end,
                source="scenario_oracle",
                visible_to_query=True,
            )
        )
        cursor = end
    validate_state_schedule(intervals)
    return tuple(intervals)


def validate_state_schedule(
    intervals: Sequence[OperatingStateInterval],
) -> None:
    """Require one non-overlapping contiguous schedule for one device."""
    if not intervals:
        raise ValueError("state schedule must contain at least one interval")
    device_id = intervals[0].device_id
    previous_end = intervals[0].start
    for interval in intervals:
        if interval.device_id != device_id:
            raise ValueError("state schedule cannot mix devices")
        if interval.start != previous_end:
            raise ValueError("state schedule must be contiguous and ordered")
        previous_end = interval.end


def state_at(intervals: Sequence[OperatingStateInterval], timestamp: datetime) -> str:
    """Return the state containing a UTC timestamp under half-open semantics."""
    require_utc(timestamp, field_name="timestamp")
    for interval in intervals:
        if interval.start <= timestamp < interval.end:
            return interval.state
    raise ValueError("timestamp is outside the state schedule")
