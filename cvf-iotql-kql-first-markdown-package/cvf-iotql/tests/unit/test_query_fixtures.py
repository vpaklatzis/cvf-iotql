"""Unit checks for canonical KQL sources and evaluation-only expectations."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from cvf_iotql.backends.kql.validation import validate_kql
from cvf_iotql.generation import ScenarioFamily, generate_pilot, load_generator_config
from cvf_iotql.query_fixtures import (
    CANONICAL_QUERY_FIXTURES,
    BehaviorCaseKind,
    ExpectationError,
    FixtureRole,
    load_issue006_expectations,
    normalized_kql_sha256,
    validate_expectations_against_pilot,
)

EXPECTATIONS_PATH = Path("tests/fixtures/evaluation/issue-006-pilot-v1.json")


def test_catalog_has_good_and_defective_fixture_for_every_pilot_family() -> None:
    assert len(CANONICAL_QUERY_FIXTURES) == 7
    for family in ScenarioFamily:
        roles = {
            fixture.role
            for fixture in CANONICAL_QUERY_FIXTURES
            if fixture.scenario_family is family
        }
        assert roles == set(FixtureRole)


def test_catalog_sources_are_hash_pinned_safe_and_label_free() -> None:
    forbidden = ("label_id", "LabelId", "data/labels", "HiddenAnomaly")
    for fixture in CANONICAL_QUERY_FIXTURES:
        assert (
            normalized_kql_sha256(fixture.artifact.query_text)
            == fixture.normalized_source_sha256
        )
        assert validate_kql(fixture.artifact.query_text).valid
        assert not any(token in fixture.artifact.query_text for token in forbidden)


def test_modified_canonical_source_has_a_different_normalized_hash() -> None:
    fixture = CANONICAL_QUERY_FIXTURES[0]
    modified = fixture.artifact.query_text.replace("| project", "| take 1\n| project")
    assert normalized_kql_sha256(modified) != fixture.normalized_source_sha256


def test_issue006_expectations_match_catalog_and_generated_private_labels() -> None:
    expectations = load_issue006_expectations(EXPECTATIONS_PATH)
    pilot = generate_pilot(load_generator_config(Path("configs/scenarios/pilot.toml")))
    validate_expectations_against_pilot(expectations, pilot)

    assert set(expectations.outputs_by_fixture_id) == {
        fixture.fixture_id for fixture in CANONICAL_QUERY_FIXTURES
    }
    for family in ScenarioFamily:
        assert {
            case.kind
            for case in expectations.behavior_cases
            if case.scenario_family is family
        } == set(BehaviorCaseKind)


def test_known_good_and_defective_expectation_contracts_are_distinct() -> None:
    expectations = load_issue006_expectations(EXPECTATIONS_PATH)
    for fixture in CANONICAL_QUERY_FIXTURES:
        output = expectations.outputs_by_fixture_id[fixture.fixture_id]
        if fixture.role is FixtureRole.KNOWN_GOOD:
            assert output.expected_mismatch_case_ids == ()
        else:
            assert output.expected_mismatch_case_ids


def test_stale_expected_source_hash_is_rejected(tmp_path: Path) -> None:
    decoded = json.loads(EXPECTATIONS_PATH.read_text(encoding="utf-8"))
    decoded["outputs"][0]["normalized_source_sha256"] = "0" * 64
    path = tmp_path / "stale.json"
    path.write_text(json.dumps(decoded), encoding="utf-8")

    with pytest.raises(ExpectationError, match="output hash is stale"):
        load_issue006_expectations(path)


def test_unknown_hidden_label_association_is_rejected() -> None:
    expectations = load_issue006_expectations(EXPECTATIONS_PATH)
    pilot = generate_pilot(load_generator_config(Path("configs/scenarios/pilot.toml")))
    first_case = expectations.behavior_cases[0]
    object.__setattr__(first_case, "label_id", "label-does-not-exist")

    with pytest.raises(ExpectationError, match="unknown hidden label"):
        validate_expectations_against_pilot(expectations, pilot)
