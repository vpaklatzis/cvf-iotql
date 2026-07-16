"""Foundational validation shared by bootstrap domain placeholders."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timedelta


def require_utc(value: datetime, *, field_name: str) -> None:
    """Require an aware timestamp whose UTC offset is zero."""
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} must be timezone-aware and normalized to UTC")
    if value.utcoffset() != timedelta(0):
        raise ValueError(f"{field_name} must be normalized to UTC")


def require_half_open_interval(
    start: datetime,
    end: datetime,
    *,
    start_name: str,
    end_name: str,
) -> None:
    """Require UTC boundaries that form a non-empty half-open interval."""
    require_utc(start, field_name=start_name)
    require_utc(end, field_name=end_name)
    if start >= end:
        raise ValueError(f"{start_name} must be earlier than {end_name}")


def require_non_empty(value: str, *, field_name: str) -> None:
    """Require a string containing at least one non-whitespace character."""
    if not value.strip():
        raise ValueError(f"{field_name} must be non-empty")


def require_non_empty_items(values: Sequence[str], *, field_name: str) -> None:
    """Require at least one non-empty string in a sequence."""
    if not values:
        raise ValueError(f"{field_name} must contain at least one item")
    for index, value in enumerate(values):
        require_non_empty(value, field_name=f"{field_name}[{index}]")
