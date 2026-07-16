"""Positive and negative tests for every controlled KQL mutation."""

from __future__ import annotations

from dataclasses import replace

import pytest

from cvf_iotql.backends.kql.validation import validate_kql
from cvf_iotql.domain import QueryArtifact
from cvf_iotql.mutations import (
    MISSING_GAP_FIXTURE,
    MUTATION_CATALOG,
    RATE_DEVICE_FIXTURE,
    TEMPERATURE_STATE_FIXTURE,
    TEMPERATURE_THRESHOLD_FIXTURE,
    LiteralKqlMutation,
    MutationCode,
    MutationError,
)
from cvf_iotql.query_fixtures import normalized_kql_sha256

MUTATION_SOURCES: dict[MutationCode, QueryArtifact] = {
    MutationCode.WRONG_GROUPING: RATE_DEVICE_FIXTURE.artifact,
    MutationCode.WRONG_TIME_BIN: RATE_DEVICE_FIXTURE.artifact,
    MutationCode.MISSING_AS_ZERO: MISSING_GAP_FIXTURE.artifact,
    MutationCode.MISSING_OPERATING_STATE_CONTEXT: TEMPERATURE_STATE_FIXTURE.artifact,
    MutationCode.GLOBAL_THRESHOLD: TEMPERATURE_THRESHOLD_FIXTURE.artifact,
    MutationCode.WRONG_TIMESTAMP: RATE_DEVICE_FIXTURE.artifact,
}
MUTATION_CASES: tuple[tuple[LiteralKqlMutation, QueryArtifact], ...] = tuple(
    (mutation, MUTATION_SOURCES[mutation.code]) for mutation in MUTATION_CATALOG
)


@pytest.mark.parametrize(("mutation", "source"), MUTATION_CASES)
def test_supported_source_is_applicable_and_returns_complete_metadata(
    mutation: LiteralKqlMutation,
    source: QueryArtifact,
) -> None:
    result = mutation.apply(source, seed=7007)

    assert mutation.applicable(source)
    assert result.code is mutation.code
    assert result.diagnosis is mutation.diagnosis
    assert result.source_preconditions == mutation.source_preconditions
    assert result.expected_behavioral_failure == mutation.expected_behavioral_failure
    assert result.provenance.operator_id == mutation.operator_id
    assert result.provenance.seed == 7007
    assert result.provenance.source_fixture_id == source.artifact_id
    assert result.provenance.normalized_source_sha256 == normalized_kql_sha256(
        source.query_text
    )
    assert result.provenance.mutated_query_sha256 == normalized_kql_sha256(
        result.artifact.query_text
    )
    assert result.artifact.query_text != source.query_text
    assert validate_kql(result.artifact.query_text).valid


@pytest.mark.parametrize(("mutation", "source"), MUTATION_CASES)
def test_same_source_and_seed_produce_identical_mutation(
    mutation: LiteralKqlMutation,
    source: QueryArtifact,
) -> None:
    first = mutation.apply(source, seed=91)
    second = mutation.apply(source, seed=91)

    assert first == second


@pytest.mark.parametrize(("mutation", "source"), MUTATION_CASES)
def test_different_seed_changes_deterministic_provenance_identity(
    mutation: LiteralKqlMutation,
    source: QueryArtifact,
) -> None:
    first = mutation.apply(source, seed=1)
    second = mutation.apply(source, seed=2)

    assert first.provenance.seed != second.provenance.seed
    assert first.artifact.artifact_id != second.artifact.artifact_id


@pytest.mark.parametrize(("mutation", "source"), MUTATION_CASES)
def test_unsupported_source_identity_is_inapplicable(
    mutation: LiteralKqlMutation,
    source: QueryArtifact,
) -> None:
    unsupported = replace(source, artifact_id=f"{source.artifact_id}-near-twin")

    assert not mutation.applicable(unsupported)
    with pytest.raises(MutationError, match="does not satisfy preconditions"):
        mutation.apply(unsupported, seed=7)


@pytest.mark.parametrize(("mutation", "source"), MUTATION_CASES)
def test_missing_required_structure_is_inapplicable(
    mutation: LiteralKqlMutation,
    source: QueryArtifact,
) -> None:
    structurally_different = replace(source, query_text="IoTTelemetry | count")

    assert validate_kql(structurally_different.query_text).valid
    assert not mutation.applicable(structurally_different)
    with pytest.raises(MutationError, match="does not satisfy preconditions"):
        mutation.apply(structurally_different, seed=7)


@pytest.mark.parametrize(("mutation", "source"), MUTATION_CASES)
def test_modified_source_with_required_anchor_is_inapplicable(
    mutation: LiteralKqlMutation,
    source: QueryArtifact,
) -> None:
    modified = replace(source, query_text=source.query_text + "| take 100\n")

    assert validate_kql(modified.query_text).valid
    assert all(
        modified.query_text.count(fragment) == 1
        for fragment in mutation.source_preconditions.required_fragments
    )
    assert not mutation.applicable(modified)
    with pytest.raises(MutationError, match="does not satisfy preconditions"):
        mutation.apply(modified, seed=7)


@pytest.mark.parametrize(("mutation", "source"), MUTATION_CASES)
def test_hidden_label_reference_is_rejected_before_mutation(
    mutation: LiteralKqlMutation,
    source: QueryArtifact,
) -> None:
    unsafe = replace(
        source,
        query_text=(
            source.query_text
            + "\n| join kind=inner (HiddenAnomalyIntervals) on DeviceId\n"
        ),
    )

    assert not mutation.applicable(unsafe)
    with pytest.raises(MutationError, match="violates KQL policy"):
        mutation.apply(unsafe, seed=7)


@pytest.mark.parametrize(("mutation", "source"), MUTATION_CASES)
def test_negative_seed_is_rejected(
    mutation: LiteralKqlMutation,
    source: QueryArtifact,
) -> None:
    with pytest.raises(MutationError, match="non-negative"):
        mutation.apply(source, seed=-1)


@pytest.mark.parametrize(("mutation", "source"), MUTATION_CASES)
def test_mutation_composition_is_rejected(
    mutation: LiteralKqlMutation,
    source: QueryArtifact,
) -> None:
    first = mutation.apply(source, seed=7)

    assert not mutation.applicable(first.artifact)
    with pytest.raises(MutationError, match="does not satisfy preconditions"):
        mutation.apply(first.artifact, seed=8)
