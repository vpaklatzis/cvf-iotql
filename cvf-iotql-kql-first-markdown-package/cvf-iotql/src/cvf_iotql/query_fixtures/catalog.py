"""Load and verify the committed canonical native-KQL fixture catalog."""

from __future__ import annotations

import json
from collections.abc import Mapping
from importlib.resources import files
from typing import Final, cast

from cvf_iotql.backends.kql.validation import validate_kql
from cvf_iotql.domain import QueryArtifact
from cvf_iotql.generation import ScenarioFamily
from cvf_iotql.query_fixtures.models import CanonicalQueryFixture, FixtureRole
from cvf_iotql.query_fixtures.normalization import (
    normalize_kql,
    normalized_kql_sha256,
)

SCHEMA_PROFILE: Final = "adx-iot-telemetry-v1"


class FixtureCatalogError(ValueError):
    """Raised when canonical query metadata or source content drifts."""


def load_fixture_catalog() -> tuple[CanonicalQueryFixture, ...]:
    """Load all canonical queries and verify their pinned normalized hashes."""
    package_root = files("cvf_iotql.query_fixtures")
    catalog_resource = package_root.joinpath("catalog.json")
    try:
        raw = json.loads(catalog_resource.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise FixtureCatalogError(
            f"cannot load canonical fixture catalog: {error}"
        ) from error
    root = _mapping(raw, location="catalog")
    _require_keys(root, {"schema_version", "fixtures"}, location="catalog")
    if _integer(root, "schema_version", location="catalog") != 1:
        raise FixtureCatalogError("catalog.schema_version must be 1")
    raw_fixtures = root["fixtures"]
    if not isinstance(raw_fixtures, list) or not raw_fixtures:
        raise FixtureCatalogError("catalog.fixtures must be a non-empty list")

    loaded = tuple(
        _load_fixture(
            _mapping(item, location=f"fixtures[{index}]"),
            index=index,
        )
        for index, item in enumerate(raw_fixtures)
    )
    fixture_ids = [fixture.fixture_id for fixture in loaded]
    if len(set(fixture_ids)) != len(fixture_ids):
        raise FixtureCatalogError("canonical fixture IDs must be unique")
    for family in ScenarioFamily:
        family_roles = {
            fixture.role for fixture in loaded if fixture.scenario_family is family
        }
        if family_roles != set(FixtureRole):
            raise FixtureCatalogError(
                f"scenario family {family.value} requires good and defective fixtures"
            )
    return loaded


def _load_fixture(
    raw: Mapping[str, object],
    *,
    index: int,
) -> CanonicalQueryFixture:
    location = f"fixtures[{index}]"
    _require_keys(
        raw,
        {
            "fixture_id",
            "fixture_version",
            "scenario_family",
            "role",
            "diagnosis",
            "filename",
            "normalized_source_sha256",
        },
        location=location,
    )
    fixture_id = _string(raw, "fixture_id", location=location)
    filename = _string(raw, "filename", location=location)
    if not filename.endswith(".kql") or "/" in filename or "\\" in filename:
        raise FixtureCatalogError(f"{location}.filename must be a local .kql name")
    try:
        query_text = (
            files("cvf_iotql.query_fixtures")
            .joinpath("kql", filename)
            .read_text(encoding="utf-8")
        )
    except (OSError, UnicodeDecodeError) as error:
        raise FixtureCatalogError(
            f"cannot load canonical KQL resource {filename}: {error}"
        ) from error
    normalized_text = normalize_kql(query_text)
    if not normalized_text:
        raise FixtureCatalogError(f"canonical KQL resource {filename} is empty")
    expected_hash = _string(raw, "normalized_source_sha256", location=location)
    observed_hash = normalized_kql_sha256(query_text)
    if observed_hash != expected_hash:
        raise FixtureCatalogError(
            f"normalized KQL hash mismatch for {fixture_id}: "
            f"expected {expected_hash}, observed {observed_hash}"
        )
    validation = validate_kql(normalized_text)
    if not validation.valid:
        detail = "; ".join(issue.message for issue in validation.issues)
        raise FixtureCatalogError(f"canonical KQL {fixture_id} is unsafe: {detail}")

    diagnosis_raw = raw["diagnosis"]
    if diagnosis_raw is not None and not isinstance(diagnosis_raw, str):
        raise FixtureCatalogError(f"{location}.diagnosis must be a string or null")
    try:
        family = ScenarioFamily(_string(raw, "scenario_family", location=location))
        role = FixtureRole(_string(raw, "role", location=location))
    except ValueError as error:
        raise FixtureCatalogError(
            f"invalid enum value in {location}: {error}"
        ) from error
    try:
        return CanonicalQueryFixture(
            fixture_id=fixture_id,
            fixture_version=_integer(raw, "fixture_version", location=location),
            scenario_family=family,
            role=role,
            diagnosis=diagnosis_raw,
            normalized_source_sha256=expected_hash,
            artifact=QueryArtifact(
                artifact_id=fixture_id,
                backend="kql",
                query_text=normalized_text,
                schema_profile=SCHEMA_PROFILE,
            ),
        )
    except ValueError as error:
        raise FixtureCatalogError(
            f"invalid canonical fixture {fixture_id}: {error}"
        ) from error


def _mapping(value: object, *, location: str) -> Mapping[str, object]:
    if not isinstance(value, dict) or not all(isinstance(key, str) for key in value):
        raise FixtureCatalogError(f"{location} must be an object with string keys")
    return cast(Mapping[str, object], value)


def _require_keys(
    value: Mapping[str, object],
    required: set[str],
    *,
    location: str,
) -> None:
    observed = set(value)
    if observed != required:
        missing = sorted(required - observed)
        extra = sorted(observed - required)
        raise FixtureCatalogError(
            f"{location} keys differ; missing={missing}, extra={extra}"
        )


def _string(value: Mapping[str, object], key: str, *, location: str) -> str:
    item = value[key]
    if not isinstance(item, str) or not item.strip():
        raise FixtureCatalogError(f"{location}.{key} must be a non-empty string")
    return item


def _integer(value: Mapping[str, object], key: str, *, location: str) -> int:
    item = value[key]
    if isinstance(item, bool) or not isinstance(item, int):
        raise FixtureCatalogError(f"{location}.{key} must be an integer")
    return item


CANONICAL_QUERY_FIXTURES: Final = load_fixture_catalog()
CANONICAL_QUERY_BY_ID: Final = {
    fixture.fixture_id: fixture for fixture in CANONICAL_QUERY_FIXTURES
}


def get_canonical_query(fixture_id: str) -> CanonicalQueryFixture:
    """Return one canonical query fixture or raise a stable catalog error."""
    try:
        return CANONICAL_QUERY_BY_ID[fixture_id]
    except KeyError as error:
        raise FixtureCatalogError(
            f"unsupported canonical query fixture: {fixture_id}"
        ) from error
