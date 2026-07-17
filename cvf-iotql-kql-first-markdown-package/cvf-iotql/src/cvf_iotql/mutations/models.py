"""Typed contracts for controlled native-KQL query mutations."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from cvf_iotql.domain import QueryArtifact
from cvf_iotql.domain._validation import require_non_empty, require_non_empty_items
from cvf_iotql.query_fixtures.normalization import normalized_kql_sha256


class MutationCode(StrEnum):
    """Six oracle-supported pilot codes, not the complete planned taxonomy."""

    WRONG_GROUPING = "QD-01"
    WRONG_TIME_BIN = "QD-02"
    MISSING_AS_ZERO = "QD-05"
    MISSING_OPERATING_STATE_CONTEXT = "QD-07"
    GLOBAL_THRESHOLD = "QD-09"
    WRONG_TIMESTAMP = "QD-10"


class MutationDiagnosis(StrEnum):
    """Analyst diagnosis returned with each controlled mutation."""

    WRONG_GROUPING = "wrong_grouping"
    WRONG_TIME_BIN = "wrong_time_bin"
    MISSING_AS_ZERO = "missing_as_zero"
    MISSING_OPERATING_STATE_CONTEXT = "missing_operating_state_context"
    GLOBAL_THRESHOLD = "global_threshold"
    WRONG_TIMESTAMP = "wrong_timestamp"


class ContextCaseKind(StrEnum):
    """Required contextual roles for each feedback principle."""

    APPLICABLE = "applicable"
    NON_APPLICABLE_NEAR_TWIN = "non_applicable_near_twin"
    MALICIOUS_PRESERVATION = "malicious_preservation"


@dataclass(frozen=True, slots=True)
class CanonicalSourceIdentity:
    """Named/versioned fixture identity pinned to normalized native KQL."""

    fixture_id: str
    normalized_source_sha256: str

    def __post_init__(self) -> None:
        require_non_empty(self.fixture_id, field_name="fixture_id")
        digest = self.normalized_source_sha256
        if len(digest) != 64 or any(
            character not in "0123456789abcdef" for character in digest
        ):
            raise ValueError(
                "normalized_source_sha256 must be a lowercase SHA-256 digest"
            )


@dataclass(frozen=True, slots=True)
class SourcePreconditions:
    """Exact canonical source plus literal and semantic conditions."""

    canonical_source: CanonicalSourceIdentity
    required_fragments: tuple[str, ...]
    requirements: tuple[str, ...]

    def __post_init__(self) -> None:
        require_non_empty_items(
            self.required_fragments, field_name="required_fragments"
        )
        require_non_empty_items(self.requirements, field_name="requirements")
        if len(set(self.required_fragments)) != len(self.required_fragments):
            raise ValueError("required_fragments must be unique")

    @property
    def supported_fixture_ids(self) -> tuple[str, ...]:
        """Return the single fail-closed canonical source fixture ID."""
        return (self.canonical_source.fixture_id,)

    def matches(self, source: QueryArtifact) -> bool:
        """Return whether an artifact satisfies every controlled precondition."""
        return (
            source.artifact_id == self.canonical_source.fixture_id
            and normalized_kql_sha256(source.query_text)
            == self.canonical_source.normalized_source_sha256
            and all(
                source.query_text.count(fragment) == 1
                for fragment in self.required_fragments
            )
        )


@dataclass(frozen=True, slots=True)
class MutationProvenance:
    """Deterministic identity and hashes for one mutation application."""

    mutation_version: str
    operator_id: str
    seed: int
    variant_id: str
    source_fixture_id: str
    normalized_source_sha256: str
    mutated_query_sha256: str

    def __post_init__(self) -> None:
        for field_name in (
            "mutation_version",
            "operator_id",
            "variant_id",
            "source_fixture_id",
        ):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        if self.seed < 0:
            raise ValueError("mutation seed must be non-negative")
        for field_name in ("normalized_source_sha256", "mutated_query_sha256"):
            value = getattr(self, field_name)
            if len(value) != 64 or any(
                character not in "0123456789abcdef" for character in value
            ):
                raise ValueError(f"{field_name} must be a lowercase SHA-256 digest")


@dataclass(frozen=True, slots=True)
class MutatedQuery:
    """A native KQL artifact and complete controlled-mutation explanation."""

    artifact: QueryArtifact
    code: MutationCode
    diagnosis: MutationDiagnosis
    source_preconditions: SourcePreconditions
    expected_behavioral_failure: str
    provenance: MutationProvenance

    def __post_init__(self) -> None:
        require_non_empty(
            self.expected_behavioral_failure,
            field_name="expected_behavioral_failure",
        )
        if self.artifact.backend != "kql":
            raise ValueError("mutated query must remain native KQL")


@dataclass(frozen=True, slots=True)
class ContextCase:
    """One observable applicability, near-twin, or preservation benchmark case."""

    case_id: str
    kind: ContextCaseKind
    title: str
    scenario_family: str
    observable_conditions: tuple[str, ...]
    expected_behavior: str

    def __post_init__(self) -> None:
        for field_name in (
            "case_id",
            "title",
            "scenario_family",
            "expected_behavior",
        ):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        require_non_empty_items(
            self.observable_conditions, field_name="observable_conditions"
        )


@dataclass(frozen=True, slots=True)
class FeedbackPrinciple:
    """A correction principle with explicit scope and malicious preservation."""

    principle_id: str
    mutation_code: MutationCode
    source_fixture_id: str
    correction: str
    apply_when: tuple[str, ...]
    do_not_apply_when: tuple[str, ...]
    cases: tuple[ContextCase, ...]

    def __post_init__(self) -> None:
        require_non_empty(self.principle_id, field_name="principle_id")
        require_non_empty(self.source_fixture_id, field_name="source_fixture_id")
        require_non_empty(self.correction, field_name="correction")
        require_non_empty_items(self.apply_when, field_name="apply_when")
        require_non_empty_items(self.do_not_apply_when, field_name="do_not_apply_when")
        observed_kinds = [case.kind for case in self.cases]
        if set(observed_kinds) != set(ContextCaseKind) or len(self.cases) != 3:
            raise ValueError(
                "feedback principle must contain exactly one case of each kind"
            )

    def case(self, kind: ContextCaseKind) -> ContextCase:
        """Return the single required case of a given contextual kind."""
        return next(case for case in self.cases if case.kind is kind)


class QueryMutation(Protocol):
    """Structural interface for one deterministic native-KQL mutation."""

    code: MutationCode
    diagnosis: MutationDiagnosis
    source_preconditions: SourcePreconditions
    expected_behavioral_failure: str
    mutation_version: str
    operator_id: str

    def applicable(self, source: QueryArtifact) -> bool:
        """Return whether every source precondition is satisfied."""

    def apply(self, source: QueryArtifact, *, seed: int) -> MutatedQuery:
        """Apply the controlled transformation or fail closed."""
