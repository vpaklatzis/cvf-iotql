"""Canonical issue-006 sources and exact anchors for controlled mutations."""

from __future__ import annotations

from typing import Final

from cvf_iotql.query_fixtures import CanonicalQueryFixture, get_canonical_query

RATE_GROUPING_FRAGMENT: Final = (
    "| summarize Rate = avg(Value) by DeviceId, TimeBin = bin(EventTime, 1m)"
)
RATE_TIME_BIN_FRAGMENT: Final = "bin(EventTime, 1m)"
MISSING_NULL_FRAGMENT: Final = "| extend SeriesValue = ObservedValue"
TEMPERATURE_STATE_FRAGMENT: Final = (
    '| where OperatingMode == "cooling" and Value > 110.0'
)
STATE_THRESHOLD_FRAGMENT: Final = """\
| extend ExpectedUpper = case(
    OperatingMode == "heating", 125.0,
    OperatingMode == "sterilizing", 125.0,
    OperatingMode == "cooling", 110.0,
    40.0
)"""

RATE_DEVICE_FIXTURE: Final = get_canonical_query("kql-device-rate-good-v1")
MISSING_GAP_FIXTURE: Final = get_canonical_query("kql-missing-flow-good-v1")
TEMPERATURE_STATE_FIXTURE: Final = get_canonical_query(
    "kql-state-temperature-cooling-good-v1"
)
TEMPERATURE_THRESHOLD_FIXTURE: Final = get_canonical_query(
    "kql-state-temperature-threshold-good-v1"
)

SOURCE_FIXTURES: Final[tuple[CanonicalQueryFixture, ...]] = (
    RATE_DEVICE_FIXTURE,
    MISSING_GAP_FIXTURE,
    TEMPERATURE_STATE_FIXTURE,
    TEMPERATURE_THRESHOLD_FIXTURE,
)
SOURCE_FIXTURE_BY_ID: Final = {
    fixture.fixture_id: fixture for fixture in SOURCE_FIXTURES
}
