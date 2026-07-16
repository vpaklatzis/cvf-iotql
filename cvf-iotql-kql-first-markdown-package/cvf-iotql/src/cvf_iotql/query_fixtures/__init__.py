"""Versioned canonical native-KQL fixtures and expected-output contracts."""

from cvf_iotql.query_fixtures.catalog import (
    CANONICAL_QUERY_BY_ID,
    CANONICAL_QUERY_FIXTURES,
    FixtureCatalogError,
    get_canonical_query,
    load_fixture_catalog,
)
from cvf_iotql.query_fixtures.expectations import (
    EXPECTED_OUTPUT_COLUMNS,
    BehaviorCaseKind,
    ExpectationError,
    ExpectedNativeRow,
    FixtureExpectedOutput,
    HiddenBehaviorCase,
    Issue006Expectations,
    load_issue006_expectations,
    validate_expectations_against_pilot,
)
from cvf_iotql.query_fixtures.models import CanonicalQueryFixture, FixtureRole
from cvf_iotql.query_fixtures.normalization import (
    normalize_kql,
    normalized_kql_sha256,
)

__all__ = [
    "CANONICAL_QUERY_BY_ID",
    "CANONICAL_QUERY_FIXTURES",
    "EXPECTED_OUTPUT_COLUMNS",
    "BehaviorCaseKind",
    "CanonicalQueryFixture",
    "ExpectationError",
    "ExpectedNativeRow",
    "FixtureCatalogError",
    "FixtureExpectedOutput",
    "FixtureRole",
    "HiddenBehaviorCase",
    "Issue006Expectations",
    "get_canonical_query",
    "load_fixture_catalog",
    "load_issue006_expectations",
    "normalize_kql",
    "normalized_kql_sha256",
    "validate_expectations_against_pilot",
]
