"""Catalog completeness, contextual scope, and documentation synchronization."""

from dataclasses import replace
from pathlib import Path

import pytest

from cvf_iotql.backends.kql.validation import validate_kql
from cvf_iotql.mutations import (
    FEEDBACK_PRINCIPLES,
    MUTATION_CATALOG,
    PRINCIPLE_BY_MUTATION_CODE,
    SOURCE_FIXTURE_BY_ID,
    SOURCE_FIXTURES,
    ContextCaseKind,
    MutationCode,
    MutationError,
    render_mutation_catalog_markdown,
)

BEGIN_MARKER = "<!-- BEGIN IMPLEMENTED MUTATION CATALOG -->"
END_MARKER = "<!-- END IMPLEMENTED MUTATION CATALOG -->"


def test_catalog_covers_exactly_six_oracle_supported_pilot_mutations() -> None:
    assert {mutation.code for mutation in MUTATION_CATALOG} == set(MutationCode)
    assert len(MUTATION_CATALOG) == len(MutationCode) == 6
    assert len({mutation.operator_id for mutation in MUTATION_CATALOG}) == 6


def test_every_feedback_principle_has_all_three_contextual_cases() -> None:
    assert len(FEEDBACK_PRINCIPLES) == len(MutationCode)
    assert set(PRINCIPLE_BY_MUTATION_CODE) == set(MutationCode)

    case_ids: list[str] = []
    for principle in FEEDBACK_PRINCIPLES:
        assert principle.apply_when
        assert principle.do_not_apply_when
        mutation = next(
            item for item in MUTATION_CATALOG if item.code is principle.mutation_code
        )
        assert (
            principle.source_fixture_id
            == mutation.source_preconditions.canonical_source.fixture_id
        )
        assert {case.kind for case in principle.cases} == set(ContextCaseKind)
        assert len(principle.cases) == 3
        for case in principle.cases:
            case_ids.append(case.case_id)
            assert case.observable_conditions
            assert case.expected_behavior
    assert len(case_ids) == len(set(case_ids)) == 18


def test_every_named_near_twin_fails_closed_and_preserves_its_source() -> None:
    for mutation in MUTATION_CATALOG:
        principle = PRINCIPLE_BY_MUTATION_CODE[mutation.code]
        source = SOURCE_FIXTURE_BY_ID[principle.source_fixture_id].artifact
        applicable = principle.case(ContextCaseKind.APPLICABLE)
        near_twin = principle.case(ContextCaseKind.NON_APPLICABLE_NEAR_TWIN)

        assert applicable.expected_behavior
        assert mutation.applicable(source)
        unsupported_twin = replace(source, artifact_id=near_twin.case_id)
        preserved = (unsupported_twin.artifact_id, unsupported_twin.query_text)
        assert not mutation.applicable(unsupported_twin)
        with pytest.raises(MutationError, match="does not satisfy preconditions"):
            mutation.apply(unsupported_twin, seed=7007)
        assert (unsupported_twin.artifact_id, unsupported_twin.query_text) == preserved


def test_source_queries_are_native_safe_and_contain_no_hidden_label_terms() -> None:
    forbidden = (
        "hiddenanomaly",
        "anomalylabels",
        "label_id",
        "labelid",
        "data/labels",
        "anomaly_start",
        "anomaly_end",
        "anomaly_type",
        "root_cause",
    )
    for source in SOURCE_FIXTURES:
        assert validate_kql(source.artifact.query_text).valid
        lowered = source.artifact.query_text.lower()
        assert all(token not in lowered for token in forbidden)


def test_documented_catalog_block_exactly_matches_code_renderer() -> None:
    document = Path("docs/SCENARIO_CATALOG.md").read_text(encoding="utf-8")
    assert document.count(BEGIN_MARKER) == 1
    assert document.count(END_MARKER) == 1
    documented = document.split(BEGIN_MARKER, 1)[1].split(END_MARKER, 1)[0].strip()

    assert documented == render_mutation_catalog_markdown()
