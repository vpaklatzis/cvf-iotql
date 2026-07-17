"""Typed immutable records for contextual feedback annotation and review."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from cvf_iotql.domain._validation import (
    require_non_empty,
    require_non_empty_items,
    require_utc,
)


class FeedbackDiagnosis(StrEnum):
    """Controlled diagnosis taxonomy from the annotation guide."""

    WRONG_GROUPING = "wrong_grouping"
    WRONG_TIME_BIN = "wrong_time_bin"
    WRONG_BASELINE_WINDOW = "wrong_baseline_window"
    TEMPORAL_LEAKAGE = "temporal_leakage"
    MISSING_AS_ZERO = "missing_as_zero"
    UNSAFE_INTERPOLATION = "unsafe_interpolation"
    MISSING_OPERATING_STATE_CONTEXT = "missing_operating_state_context"
    UNSAFE_GLOBAL_EXCEPTION = "unsafe_global_exception"
    GLOBAL_THRESHOLD = "global_threshold"
    WRONG_TIMESTAMP = "wrong_timestamp"
    UNIT_MISMATCH = "unit_mismatch"
    STALE_CONTEXT = "stale_context"
    JOIN_MULTIPLICATION = "join_multiplication"
    MISSING_PERSISTENCE = "missing_persistence"
    EXCESSIVE_PERSISTENCE = "excessive_persistence"
    EMPTY_BEHAVIOR_REPAIR = "empty_behavior_repair"
    QUERY_COST_RISK = "query_cost_risk"
    OTHER = "other"


class AnnotationSource(StrEnum):
    """Truthful origin of annotation scope and desired behavior."""

    HUMAN_AUTHORED = "human_authored"
    LLM_DRAFT = "llm_draft"


class AnnotationStatus(StrEnum):
    """Lifecycle state; only accepted records may become release eligible."""

    DRAFT = "draft"
    NEEDS_HUMAN_REVIEW = "needs_human_review"
    IN_REVIEW = "in_review"
    NEEDS_ADJUDICATION = "needs_adjudication"
    ACCEPTED = "accepted"
    REJECTED = "rejected"


class AnnotationTargetKind(StrEnum):
    """Safe target choices for one annotation episode."""

    CORRECTED_QUERY = "corrected_query"
    ABSTAIN = "abstain"


class EvidenceKind(StrEnum):
    """Public evidence namespaces permitted in model-visible annotations."""

    MUTATION = "mutation"
    QUERY_FIXTURE = "query_fixture"
    CONTEXT_CASE = "context_case"


class ActiveContextRole(StrEnum):
    """Semantic role of the context in which an episode is reviewed."""

    APPLICABLE = "applicable"
    NON_APPLICABLE_NEAR_TWIN = "non_applicable_near_twin"
    MALICIOUS_PRESERVATION = "malicious_preservation"


class ExecutionEvidenceRole(StrEnum):
    """Required case role within one episode's native evidence binding."""

    ACTIVE_CONTEXT = "active_context"
    NON_APPLICABLE = "non_applicable"
    MALICIOUS_PRESERVATION = "malicious_preservation"


class ReviewerKind(StrEnum):
    """Reviewer origin; automated checks never count as human review."""

    HUMAN = "human"
    AUTOMATED = "automated"


class ReviewDecision(StrEnum):
    """Independent review decision for an immutable episode version."""

    ACCEPT = "accept"
    REQUEST_CHANGES = "request_changes"
    REJECT = "reject"
    ESCALATE = "escalate"


class AdjudicationDecision(StrEnum):
    """Resolution after independent reviewers disagree or request escalation."""

    ACCEPT = "accept"
    REVISE = "revise"
    REJECT = "reject"
    ABSTAIN = "abstain"


@dataclass(frozen=True, slots=True)
class EvidenceReference:
    """One stable public evidence ID without copied private payloads."""

    kind: EvidenceKind
    evidence_id: str

    def __post_init__(self) -> None:
        require_non_empty(self.evidence_id, field_name="evidence_id")


@dataclass(frozen=True, slots=True)
class ActiveContextReference:
    """Immutable public context selected as active for one episode."""

    context_case_id: str
    context_sha256: str
    role: ActiveContextRole

    def __post_init__(self) -> None:
        require_non_empty(self.context_case_id, field_name="context_case_id")
        _require_digest(self.context_sha256, field_name="context_sha256")


@dataclass(frozen=True, slots=True)
class NativeExecutionEvidenceReference:
    """Opaque binding to one immutable native-evidence report entry."""

    role: ExecutionEvidenceRole
    context_case_id: str
    context_sha256: str
    evidence_id: str
    evidence_sha256: str

    def __post_init__(self) -> None:
        for field_name in ("context_case_id", "evidence_id"):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        _require_digest(self.context_sha256, field_name="context_sha256")
        _require_digest(self.evidence_sha256, field_name="evidence_sha256")


@dataclass(frozen=True, slots=True)
class QueryRevisionReference:
    """Deterministic defective query and optional accepted-query identity."""

    source_fixture_id: str
    normalized_source_sha256: str
    mutation_code: str
    mutation_seed: int
    defective_artifact_id: str
    defective_query_sha256: str
    accepted_fixture_id: str | None
    accepted_query_sha256: str | None

    def __post_init__(self) -> None:
        for field_name in (
            "source_fixture_id",
            "mutation_code",
            "defective_artifact_id",
        ):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        if self.mutation_seed < 0:
            raise ValueError("mutation_seed must be non-negative")
        for field_name in (
            "normalized_source_sha256",
            "defective_query_sha256",
        ):
            _require_digest(getattr(self, field_name), field_name=field_name)
        accepted_values = (self.accepted_fixture_id, self.accepted_query_sha256)
        if (accepted_values[0] is None) != (accepted_values[1] is None):
            raise ValueError(
                "accepted fixture ID and query SHA-256 must both be present or null"
            )
        if self.accepted_fixture_id is not None:
            require_non_empty(
                self.accepted_fixture_id, field_name="accepted_fixture_id"
            )
        if self.accepted_query_sha256 is not None:
            _require_digest(
                self.accepted_query_sha256,
                field_name="accepted_query_sha256",
            )


@dataclass(frozen=True, slots=True)
class AnnotationTarget:
    """Corrected behavior or a first-class safe abstention target."""

    kind: AnnotationTargetKind
    expected_behavior: tuple[str, ...]
    abstain_reason: str | None = None
    missing_context: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        require_non_empty_items(self.expected_behavior, field_name="expected_behavior")
        if self.kind is AnnotationTargetKind.CORRECTED_QUERY:
            if self.abstain_reason is not None or self.missing_context:
                raise ValueError(
                    "corrected-query target cannot contain abstention fields"
                )
        else:
            if self.abstain_reason is None:
                raise ValueError("abstention target requires abstain_reason")
            require_non_empty(self.abstain_reason, field_name="abstain_reason")
            require_non_empty_items(self.missing_context, field_name="missing_context")


@dataclass(frozen=True, slots=True)
class AnnotationProvenance:
    """Authorship and policy identity for one immutable episode version."""

    source: AnnotationSource
    author_id: str
    policy_id: str
    policy_version: int
    created_at: datetime

    def __post_init__(self) -> None:
        for field_name in ("author_id", "policy_id"):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        if self.policy_version <= 0:
            raise ValueError("policy_version must be positive")
        require_utc(self.created_at, field_name="created_at")


@dataclass(frozen=True, slots=True)
class FeedbackEpisode:
    """Versioned contextual feedback with explicit scope and counter-scope."""

    schema_version: int
    episode_id: str
    episode_version: int
    source_episode_id: str
    source_episode_sha256: str
    principle_id: str
    diagnosis: tuple[FeedbackDiagnosis, ...]
    critique: str
    apply_when: tuple[str, ...]
    do_not_apply_when: tuple[str, ...]
    desired_changes: tuple[str, ...]
    evidence_references: tuple[EvidenceReference, ...]
    annotation_confidence: float
    status: AnnotationStatus
    provenance: AnnotationProvenance
    query: QueryRevisionReference
    target: AnnotationTarget
    active_context: ActiveContextReference
    native_execution_evidence: tuple[NativeExecutionEvidenceReference, ...]
    applicable_case_id: str
    non_applicable_case_id: str
    malicious_preservation_case_id: str

    def __post_init__(self) -> None:
        if self.schema_version != 2:
            raise ValueError("feedback episode schema_version must be 2")
        if self.episode_version != 2:
            raise ValueError("review-candidate episode_version must be 2")
        _require_digest(self.source_episode_sha256, field_name="source_episode_sha256")
        for field_name in (
            "episode_id",
            "source_episode_id",
            "principle_id",
            "critique",
            "applicable_case_id",
            "non_applicable_case_id",
            "malicious_preservation_case_id",
        ):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        for field_name in (
            "diagnosis",
            "apply_when",
            "do_not_apply_when",
            "desired_changes",
        ):
            require_non_empty_items(getattr(self, field_name), field_name=field_name)
        if not self.evidence_references:
            raise ValueError("evidence_references must contain at least one item")
        if len(set(self.diagnosis)) != len(self.diagnosis):
            raise ValueError("diagnosis values must be unique")
        if len(set(self.evidence_references)) != len(self.evidence_references):
            raise ValueError("evidence references must be unique")
        evidence_roles = tuple(
            reference.role for reference in self.native_execution_evidence
        )
        if set(evidence_roles) != set(ExecutionEvidenceRole) or len(
            evidence_roles
        ) != len(ExecutionEvidenceRole):
            raise ValueError(
                "native execution evidence requires exactly one reference per role"
            )
        active_evidence = next(
            reference
            for reference in self.native_execution_evidence
            if reference.role is ExecutionEvidenceRole.ACTIVE_CONTEXT
        )
        if (
            active_evidence.context_case_id != self.active_context.context_case_id
            or active_evidence.context_sha256 != self.active_context.context_sha256
        ):
            raise ValueError(
                "active native evidence must bind the exact active context"
            )
        if not 0.0 <= self.annotation_confidence <= 1.0:
            raise ValueError("annotation_confidence must be between 0.0 and 1.0")
        if self.target.kind is AnnotationTargetKind.CORRECTED_QUERY:
            if self.query.accepted_fixture_id is None:
                raise ValueError(
                    "corrected-query episode requires an accepted query reference"
                )
        elif self.query.accepted_fixture_id is not None:
            raise ValueError("abstention episode cannot contain an accepted query")
        if self.provenance.source is AnnotationSource.LLM_DRAFT and self.status in {
            AnnotationStatus.ACCEPTED,
            AnnotationStatus.REJECTED,
        }:
            raise ValueError("LLM drafts cannot claim an adjudicated final status")


@dataclass(frozen=True, slots=True)
class AnalystEpisodeAttestation:
    """Human SOC review dimensions for one immutable candidate episode."""

    episode_id: str
    episode_version: int
    episode_sha256: str
    diagnosis_agreement: bool
    critique_agreement: bool
    applicability_agreement: bool
    non_applicability_agreement: bool
    desired_changes_agreement: bool
    evidence_binding_agreement: bool
    active_context_agreement: bool
    expected_behavior_agreement: bool
    provenance_agreement: bool
    approved_confidence: float

    def __post_init__(self) -> None:
        require_non_empty(self.episode_id, field_name="episode_id")
        if self.episode_version != 2:
            raise ValueError("analyst attestation requires episode_version 2")
        _require_digest(self.episode_sha256, field_name="episode_sha256")
        if not 0.0 <= self.approved_confidence <= 1.0:
            raise ValueError("approved_confidence must be between 0.0 and 1.0")

    @property
    def all_dimensions_agree(self) -> bool:
        """Return whether the analyst accepted every required review dimension."""
        return all(
            (
                self.diagnosis_agreement,
                self.critique_agreement,
                self.applicability_agreement,
                self.non_applicability_agreement,
                self.desired_changes_agreement,
                self.evidence_binding_agreement,
                self.active_context_agreement,
                self.expected_behavior_agreement,
                self.provenance_agreement,
            )
        )


@dataclass(frozen=True, slots=True)
class AnalystCatalogReview:
    """One human decision over an exact immutable review-candidate catalog."""

    schema_version: int
    review_id: str
    catalog_id: str
    reviewed_catalog_sha256: str
    reviewer_id: str
    reviewer_kind: ReviewerKind
    reviewer_role: str
    decision: ReviewDecision
    episode_attestations: tuple[AnalystEpisodeAttestation, ...]
    comments: tuple[str, ...]
    created_at: datetime

    def __post_init__(self) -> None:
        if self.schema_version != 1:
            raise ValueError("analyst catalog review schema_version must be 1")
        for field_name in (
            "review_id",
            "catalog_id",
            "reviewer_id",
            "reviewer_role",
        ):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        _require_digest(
            self.reviewed_catalog_sha256,
            field_name="reviewed_catalog_sha256",
        )
        if not self.episode_attestations:
            raise ValueError("analyst review requires episode attestations")
        episode_ids = tuple(item.episode_id for item in self.episode_attestations)
        if len(set(episode_ids)) != len(episode_ids):
            raise ValueError("analyst review episode attestations must be unique")
        require_utc(self.created_at, field_name="created_at")
        for index, comment in enumerate(self.comments):
            require_non_empty(comment, field_name=f"comments[{index}]")
        if self.decision is ReviewDecision.ACCEPT:
            if self.reviewer_kind is not ReviewerKind.HUMAN:
                raise ValueError("accepting analyst review must be human")
            if not all(item.all_dimensions_agree for item in self.episode_attestations):
                raise ValueError(
                    "accepting analyst review requires agreement on every dimension"
                )
        elif not self.comments:
            raise ValueError("non-accepting analyst review requires a comment")


@dataclass(frozen=True, slots=True)
class AnnotationReview:
    """One independent review linked to the exact episode content hash."""

    schema_version: int
    review_id: str
    episode_id: str
    episode_version: int
    episode_sha256: str
    reviewer_id: str
    reviewer_kind: ReviewerKind
    decision: ReviewDecision
    diagnosis_agreement: bool
    applicability_agreement: bool
    non_applicability_agreement: bool
    expected_behavior_agreement: bool
    comments: tuple[str, ...]
    created_at: datetime

    def __post_init__(self) -> None:
        if self.schema_version != 1:
            raise ValueError("annotation review schema_version must be 1")
        if self.episode_version <= 0:
            raise ValueError("episode_version must be positive")
        for field_name in ("review_id", "episode_id", "reviewer_id"):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        _require_digest(self.episode_sha256, field_name="episode_sha256")
        require_utc(self.created_at, field_name="created_at")
        for index, comment in enumerate(self.comments):
            require_non_empty(comment, field_name=f"comments[{index}]")
        agreements = (
            self.diagnosis_agreement,
            self.applicability_agreement,
            self.non_applicability_agreement,
            self.expected_behavior_agreement,
        )
        if self.decision is ReviewDecision.ACCEPT and not all(agreements):
            raise ValueError("accepting review requires agreement on every dimension")
        if self.decision is not ReviewDecision.ACCEPT and not self.comments:
            raise ValueError("non-accepting review requires a comment")


@dataclass(frozen=True, slots=True)
class AdjudicationRecord:
    """Documented resolution preserving all independent review IDs."""

    schema_version: int
    adjudication_id: str
    episode_id: str
    episode_version: int
    episode_sha256: str
    review_ids: tuple[str, ...]
    adjudicator_id: str
    adjudicator_kind: ReviewerKind
    decision: AdjudicationDecision
    rationale: str
    resolved_episode_sha256: str | None
    created_at: datetime

    def __post_init__(self) -> None:
        if self.schema_version != 1:
            raise ValueError("adjudication schema_version must be 1")
        if self.episode_version <= 0:
            raise ValueError("episode_version must be positive")
        for field_name in (
            "adjudication_id",
            "episode_id",
            "adjudicator_id",
            "rationale",
        ):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        _require_digest(self.episode_sha256, field_name="episode_sha256")
        require_non_empty_items(self.review_ids, field_name="review_ids")
        if len(self.review_ids) < 2 or len(set(self.review_ids)) != len(
            self.review_ids
        ):
            raise ValueError(
                "adjudication requires at least two unique independent reviews"
            )
        if self.resolved_episode_sha256 is not None:
            _require_digest(
                self.resolved_episode_sha256,
                field_name="resolved_episode_sha256",
            )
        if self.decision is AdjudicationDecision.REVISE:
            if self.resolved_episode_sha256 is None:
                raise ValueError("revision adjudication requires resolved episode hash")
            if self.resolved_episode_sha256 == self.episode_sha256:
                raise ValueError("revised episode hash must differ from source episode")
        elif self.resolved_episode_sha256 is not None:
            raise ValueError(
                "only revision adjudication may reference a resolved episode hash"
            )
        require_utc(self.created_at, field_name="created_at")


def _require_digest(value: str, *, field_name: str) -> None:
    if len(value) != 64 or any(
        character not in "0123456789abcdef" for character in value
    ):
        raise ValueError(f"{field_name} must be a lowercase SHA-256 digest")
