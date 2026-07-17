"""Typed immutable schemas for compiled feedback datasets."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from cvf_iotql.domain._validation import (
    require_non_empty,
    require_non_empty_items,
    require_utc,
)


class DatasetSplit(StrEnum):
    """Protected pilot dataset partitions."""

    TRAIN = "train"
    VALIDATION = "validation"
    TEST = "test"


class CompiledRecordType(StrEnum):
    """Supported downstream record forms."""

    SFT = "sft"
    PREFERENCE = "preference"
    TRANSFER = "transfer"
    PRESERVATION = "preservation"


class PromptMode(StrEnum):
    """Observable context role presented to a downstream model."""

    APPLY_FEEDBACK = "apply_feedback"
    TRANSFER_WITHOUT_FEEDBACK = "transfer_without_feedback"
    PRESERVE_NEAR_TWIN = "preserve_near_twin"


class CoverageDisposition(StrEnum):
    """Fail-closed disposition for one requested mutation code."""

    APPROVED_EPISODE = "approved_episode"
    EXPLICITLY_DEFERRED = "explicitly_deferred"


@dataclass(frozen=True, slots=True)
class PublicEvidenceReference:
    """Public evidence retained from the reviewed feedback episode."""

    kind: str
    evidence_id: str

    def __post_init__(self) -> None:
        require_non_empty(self.kind, field_name="kind")
        require_non_empty(self.evidence_id, field_name="evidence_id")
        if self.kind not in {"mutation", "query_fixture", "context_case"}:
            raise ValueError("public evidence kind is unsupported")


@dataclass(frozen=True, slots=True)
class NativeEvidenceBinding:
    """Opaque native-execution evidence identity retained outside the prompt."""

    role: str
    context_case_id: str
    context_sha256: str
    evidence_id: str
    evidence_sha256: str

    def __post_init__(self) -> None:
        for field_name in ("role", "context_case_id", "evidence_id"):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        if self.role not in {
            "active_context",
            "non_applicable",
            "malicious_preservation",
        }:
            raise ValueError("native evidence role is unsupported")
        _require_digest(self.context_sha256, field_name="context_sha256")
        _require_digest(self.evidence_sha256, field_name="evidence_sha256")


@dataclass(frozen=True, slots=True)
class ContextBinding:
    """Immutable public context and policy binding retained as provenance."""

    context_case_id: str
    context_sha256: str
    role: str
    title: str
    scenario_family: str
    observable_conditions: tuple[str, ...]
    expected_behavior: str
    policy_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        for field_name in (
            "context_case_id",
            "role",
            "title",
            "scenario_family",
            "expected_behavior",
        ):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        _require_digest(self.context_sha256, field_name="context_sha256")
        if self.role not in {
            "applicable",
            "non_applicable_near_twin",
            "malicious_preservation",
        }:
            raise ValueError("context role is unsupported")
        require_non_empty_items(
            self.observable_conditions, field_name="observable_conditions"
        )
        _require_unique(self.policy_ids, field_name="policy_ids")


@dataclass(frozen=True, slots=True)
class SourceFeedback:
    """Exact reviewed feedback semantics plus original draft provenance."""

    episode_id: str
    episode_version: int
    episode_sha256: str
    source_episode_id: str
    source_episode_sha256: str
    principle_id: str
    diagnosis: tuple[str, ...]
    critique: str
    apply_when: tuple[str, ...]
    do_not_apply_when: tuple[str, ...]
    desired_changes: tuple[str, ...]
    target_kind: str
    expected_behavior: tuple[str, ...]
    abstain_reason: str | None
    missing_context: tuple[str, ...]
    public_evidence: tuple[PublicEvidenceReference, ...]
    active_context: ContextBinding
    applicable_case_id: str
    non_applicable_case_id: str
    malicious_preservation_case_id: str
    native_evidence: tuple[NativeEvidenceBinding, ...]
    draft_source: str
    draft_author_id: str
    draft_confidence: float
    draft_status: str
    draft_policy_id: str
    draft_policy_version: int
    draft_created_at: str

    def __post_init__(self) -> None:
        for field_name in (
            "episode_id",
            "source_episode_id",
            "principle_id",
            "critique",
            "target_kind",
            "applicable_case_id",
            "non_applicable_case_id",
            "malicious_preservation_case_id",
            "draft_source",
            "draft_author_id",
            "draft_status",
            "draft_policy_id",
            "draft_created_at",
        ):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        if self.episode_version <= 0 or self.draft_policy_version <= 0:
            raise ValueError("feedback and policy versions must be positive")
        _require_digest(self.episode_sha256, field_name="episode_sha256")
        _require_digest(self.source_episode_sha256, field_name="source_episode_sha256")
        for field_name in (
            "diagnosis",
            "apply_when",
            "do_not_apply_when",
            "desired_changes",
            "expected_behavior",
        ):
            require_non_empty_items(getattr(self, field_name), field_name=field_name)
        if not self.public_evidence or not self.native_evidence:
            raise ValueError("source feedback requires public and native evidence")
        if {item.role for item in self.native_evidence} != {
            "active_context",
            "non_applicable",
            "malicious_preservation",
        } or len(self.native_evidence) != 3:
            raise ValueError("source feedback requires one native binding per role")
        if not 0.0 <= self.draft_confidence <= 1.0:
            raise ValueError("draft_confidence must be between 0 and 1")
        if self.target_kind not in {"corrected_query", "abstain"}:
            raise ValueError("source feedback target_kind is unsupported")
        if self.draft_source not in {"human_authored", "llm_draft"}:
            raise ValueError("source feedback draft_source is unsupported")
        if self.draft_status not in {
            "draft",
            "needs_human_review",
            "in_review",
            "needs_adjudication",
            "accepted",
            "rejected",
        }:
            raise ValueError("source feedback draft_status is unsupported")
        try:
            created_at = datetime.fromisoformat(
                self.draft_created_at.replace("Z", "+00:00")
            )
            require_utc(created_at, field_name="draft_created_at")
        except ValueError as error:
            raise ValueError(f"invalid draft_created_at: {error}") from error
        if self.target_kind == "abstain":
            if self.abstain_reason is None or not self.missing_context:
                raise ValueError(
                    "abstention feedback requires reason and missing context"
                )
        elif self.abstain_reason is not None or self.missing_context:
            raise ValueError("corrected-query feedback cannot carry abstention fields")


@dataclass(frozen=True, slots=True)
class ReviewApproval:
    """One independent human approval of the immutable source episode."""

    review_id: str
    reviewer_id: str
    reviewer_role: str
    reviewed_catalog_sha256: str
    episode_sha256: str
    approved_confidence: float

    def __post_init__(self) -> None:
        for field_name in ("review_id", "reviewer_id", "reviewer_role"):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        _require_digest(
            self.reviewed_catalog_sha256, field_name="reviewed_catalog_sha256"
        )
        _require_digest(self.episode_sha256, field_name="episode_sha256")
        if not 0.0 <= self.approved_confidence <= 1.0:
            raise ValueError("approved_confidence must be between 0 and 1")


@dataclass(frozen=True, slots=True)
class PromptFeedback:
    """Reviewed fields intentionally exposed in feedback-conditioned prompts."""

    diagnosis: tuple[str, ...]
    critique: str
    apply_when: tuple[str, ...]
    do_not_apply_when: tuple[str, ...]
    desired_changes: tuple[str, ...]

    def __post_init__(self) -> None:
        require_non_empty(self.critique, field_name="critique")
        for field_name in (
            "diagnosis",
            "apply_when",
            "do_not_apply_when",
            "desired_changes",
        ):
            require_non_empty_items(getattr(self, field_name), field_name=field_name)


@dataclass(frozen=True, slots=True)
class ModelPrompt:
    """The complete model-visible input envelope."""

    task: str
    mode: PromptMode
    schema_profile: str
    source_scenario_family: str
    context_title: str
    context_scenario_family: str
    observable_conditions: tuple[str, ...]
    context_policy_ids: tuple[str, ...]
    causal_time_contract: tuple[str, ...]
    query_before: str
    analyst_feedback: PromptFeedback | None
    output_contract: tuple[str, ...]

    def __post_init__(self) -> None:
        for field_name in (
            "task",
            "schema_profile",
            "source_scenario_family",
            "context_title",
            "context_scenario_family",
            "query_before",
        ):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        for field_name in (
            "observable_conditions",
            "causal_time_contract",
            "output_contract",
        ):
            require_non_empty_items(getattr(self, field_name), field_name=field_name)
        _require_unique(self.context_policy_ids, field_name="context_policy_ids")
        if self.mode is PromptMode.TRANSFER_WITHOUT_FEEDBACK:
            if self.analyst_feedback is not None:
                raise ValueError("transfer prompt must omit analyst feedback")
        elif self.analyst_feedback is None:
            raise ValueError("feedback and preservation prompts require feedback")


@dataclass(frozen=True, slots=True)
class CompiledOutput:
    """One structured target, chosen output, or rejected output."""

    revised_query: str | None
    revised_query_sha256: str | None
    change_summary: tuple[str, ...]
    applicability_rationale: str
    abstain: bool
    abstain_reason: str | None

    def __post_init__(self) -> None:
        require_non_empty_items(self.change_summary, field_name="change_summary")
        require_non_empty(
            self.applicability_rationale, field_name="applicability_rationale"
        )
        if self.abstain:
            if self.revised_query is not None or self.revised_query_sha256 is not None:
                raise ValueError("abstention output cannot contain a revised query")
            if self.abstain_reason is None:
                raise ValueError("abstention output requires abstain_reason")
            require_non_empty(self.abstain_reason, field_name="abstain_reason")
        else:
            if self.revised_query is None or self.revised_query_sha256 is None:
                raise ValueError(
                    "non-abstention output requires a revised query and hash"
                )
            require_non_empty(self.revised_query, field_name="revised_query")
            _require_digest(
                self.revised_query_sha256, field_name="revised_query_sha256"
            )
            if self.abstain_reason is not None:
                raise ValueError("non-abstention output cannot have abstain_reason")


@dataclass(frozen=True, slots=True)
class RecordProvenance:
    """Immutable compiler, catalog, query, mutation, and review lineage."""

    compiler_id: str
    compiler_version: int
    compiler_config_sha256: str
    feedback_catalog_id: str
    feedback_catalog_sha256: str
    feedback_review_basis_sha256: str
    feedback_policy_id: str
    feedback_policy_sha256: str
    native_evidence_report_id: str
    native_evidence_report_sha256: str
    source_fixture_id: str
    source_fixture_version: int
    normalized_source_sha256: str
    mutation_operator_id: str
    mutation_version: str
    mutation_seed: int
    mutation_variant_id: str
    defective_artifact_id: str
    defective_query_sha256: str
    expected_behavioral_failure: str
    reviews: tuple[ReviewApproval, ...]

    def __post_init__(self) -> None:
        for field_name in (
            "compiler_id",
            "feedback_catalog_id",
            "feedback_policy_id",
            "native_evidence_report_id",
            "source_fixture_id",
            "mutation_operator_id",
            "mutation_version",
            "mutation_variant_id",
            "defective_artifact_id",
            "expected_behavioral_failure",
        ):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        if self.compiler_version <= 0 or self.source_fixture_version <= 0:
            raise ValueError("compiler and source fixture versions must be positive")
        if self.mutation_seed < 0:
            raise ValueError("mutation_seed must be non-negative")
        for field_name in (
            "compiler_config_sha256",
            "feedback_catalog_sha256",
            "feedback_review_basis_sha256",
            "feedback_policy_sha256",
            "native_evidence_report_sha256",
            "normalized_source_sha256",
            "defective_query_sha256",
        ):
            _require_digest(getattr(self, field_name), field_name=field_name)
        if len(self.reviews) < 2:
            raise ValueError("compiled provenance requires two human approvals")
        _require_unique(
            tuple(review.reviewer_id for review in self.reviews),
            field_name="reviewers",
        )


@dataclass(frozen=True, slots=True)
class CompiledRecord:
    """One discriminated compiled feedback record."""

    schema_version: int
    record_id: str
    record_type: CompiledRecordType
    dataset_id: str
    dataset_version: int
    split: DatasetSplit
    source_scenario_family: str
    mutation_code: str
    source_feedback_episode_id: str
    protected_group_ids: tuple[str, ...]
    source_feedback: SourceFeedback
    prompt: ModelPrompt
    chosen: CompiledOutput
    rejected: CompiledOutput | None
    rejection_reason: str | None
    expected_rejected_behavioral_failure: str | None
    provenance: RecordProvenance

    def __post_init__(self) -> None:
        if self.schema_version != 1:
            raise ValueError("compiled record schema_version must be 1")
        for field_name in (
            "record_id",
            "dataset_id",
            "source_scenario_family",
            "mutation_code",
            "source_feedback_episode_id",
        ):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        if self.dataset_version <= 0:
            raise ValueError("dataset_version must be positive")
        if re.fullmatch(r"[a-z0-9][a-z0-9._-]*", self.dataset_id) is None:
            raise ValueError("dataset_id must be a path-safe lowercase identifier")
        if re.fullmatch(r"QD-[0-9]{2}", self.mutation_code) is None:
            raise ValueError("mutation_code must use QD-NN format")
        if self.source_scenario_family not in {
            "device_rate_fleet_aggregation",
            "state_dependent_temperature",
            "missing_telemetry_vs_zero",
        }:
            raise ValueError("source_scenario_family is unsupported")
        require_non_empty_items(
            self.protected_group_ids, field_name="protected_group_ids"
        )
        _require_unique(self.protected_group_ids, field_name="protected_group_ids")
        required_groups = {
            f"seed:{self.source_feedback_episode_id}",
            f"fixture:{self.provenance.source_fixture_id}",
            f"scenario:{self.source_scenario_family}",
            f"mutation:{self.mutation_code}",
        }
        if set(self.protected_group_ids) != required_groups:
            raise ValueError("protected_group_ids differ from record provenance")
        if self.source_feedback_episode_id != self.source_feedback.episode_id:
            raise ValueError(
                "source feedback episode reference does not match snapshot"
            )
        if self.source_feedback.draft_policy_id != self.provenance.feedback_policy_id:
            raise ValueError("source feedback policy differs from record provenance")
        if self.record_type is CompiledRecordType.SFT:
            if self.rejected is not None or self.rejection_reason is not None:
                raise ValueError("SFT records cannot contain a rejected output")
            if self.expected_rejected_behavioral_failure is not None:
                raise ValueError("SFT records cannot contain rejected behavior")
        else:
            if self.rejected is None:
                raise ValueError("non-SFT records require a rejected output")
            if self.rejection_reason is None:
                raise ValueError("non-SFT records require rejection_reason")
            if self.expected_rejected_behavioral_failure is None:
                raise ValueError("non-SFT records require behavioral failure")
            require_non_empty(self.rejection_reason, field_name="rejection_reason")
            require_non_empty(
                self.expected_rejected_behavioral_failure,
                field_name="expected_rejected_behavioral_failure",
            )
            if self.chosen == self.rejected:
                raise ValueError("chosen and rejected outputs must differ")
        expected_mode = {
            CompiledRecordType.SFT: PromptMode.APPLY_FEEDBACK,
            CompiledRecordType.PREFERENCE: PromptMode.APPLY_FEEDBACK,
            CompiledRecordType.TRANSFER: PromptMode.TRANSFER_WITHOUT_FEEDBACK,
            CompiledRecordType.PRESERVATION: PromptMode.PRESERVE_NEAR_TWIN,
        }[self.record_type]
        if self.prompt.mode is not expected_mode:
            raise ValueError("record type and prompt mode do not match")


@dataclass(frozen=True, slots=True)
class MutationCoverageResolution:
    """Approved episode coverage or explicit human-approved deferral."""

    mutation_code: str
    disposition: CoverageDisposition
    approved_episode_ids: tuple[str, ...]
    deferral_reason: str | None
    tracking_issue: str | None
    decision_id: str | None

    def __post_init__(self) -> None:
        require_non_empty(self.mutation_code, field_name="mutation_code")
        deferred = (self.deferral_reason, self.tracking_issue, self.decision_id)
        if self.disposition is CoverageDisposition.APPROVED_EPISODE:
            require_non_empty_items(
                self.approved_episode_ids, field_name="approved_episode_ids"
            )
            if any(item is not None for item in deferred):
                raise ValueError("approved coverage cannot contain deferral metadata")
            _require_unique(
                self.approved_episode_ids, field_name="approved_episode_ids"
            )
        else:
            if self.approved_episode_ids or any(item is None for item in deferred):
                raise ValueError(
                    "deferred coverage requires complete deferral metadata"
                )


@dataclass(frozen=True, slots=True)
class DimensionCount:
    """One deterministic manifest dimension count."""

    key: str
    count: int

    def __post_init__(self) -> None:
        require_non_empty(self.key, field_name="key")
        if self.count < 0:
            raise ValueError("manifest counts must be non-negative")


@dataclass(frozen=True, slots=True)
class DatasetManifest:
    """Hash-bound inventory of one compiled dataset."""

    schema_version: int
    dataset_id: str
    dataset_version: int
    compiler_id: str
    compiler_version: int
    compiler_config_sha256: str
    feedback_catalog_id: str
    feedback_catalog_sha256: str
    feedback_policy_id: str
    feedback_policy_sha256: str
    native_evidence_report_id: str
    native_evidence_report_sha256: str
    split_policy_id: str
    split_policy_version: int
    cross_split_similarity_threshold: float
    records_filename: str
    records_sha256: str
    record_count: int
    requested_mutations: tuple[MutationCoverageResolution, ...]
    counts_by_record_type: tuple[DimensionCount, ...]
    counts_by_scenario: tuple[DimensionCount, ...]
    counts_by_mutation: tuple[DimensionCount, ...]
    counts_by_split: tuple[DimensionCount, ...]

    def __post_init__(self) -> None:
        if self.schema_version != 1:
            raise ValueError("dataset manifest schema_version must be 1")
        for field_name in (
            "dataset_id",
            "compiler_id",
            "feedback_catalog_id",
            "feedback_policy_id",
            "native_evidence_report_id",
            "split_policy_id",
            "records_filename",
        ):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        if (
            min(
                self.dataset_version,
                self.compiler_version,
                self.split_policy_version,
            )
            <= 0
        ):
            raise ValueError("manifest versions must be positive")
        if re.fullmatch(r"[a-z0-9][a-z0-9._-]*", self.dataset_id) is None:
            raise ValueError("dataset_id must be a path-safe lowercase identifier")
        if self.record_count <= 0:
            raise ValueError("record_count must be positive")
        if not 0.0 < self.cross_split_similarity_threshold <= 1.0:
            raise ValueError("cross_split_similarity_threshold must be in (0, 1]")
        for field_name in (
            "compiler_config_sha256",
            "feedback_catalog_sha256",
            "feedback_policy_sha256",
            "native_evidence_report_sha256",
            "records_sha256",
        ):
            _require_digest(getattr(self, field_name), field_name=field_name)
        if not self.requested_mutations:
            raise ValueError("manifest requires requested mutation resolutions")
        _require_unique(
            tuple(item.mutation_code for item in self.requested_mutations),
            field_name="requested mutation codes",
        )
        for field_name in (
            "counts_by_record_type",
            "counts_by_scenario",
            "counts_by_mutation",
            "counts_by_split",
        ):
            entries = getattr(self, field_name)
            _require_unique(
                tuple(entry.key for entry in entries), field_name=field_name
            )
            if sum(entry.count for entry in entries) != self.record_count:
                raise ValueError(f"{field_name} must sum to record_count")
        if {entry.key for entry in self.counts_by_record_type} != {
            item.value for item in CompiledRecordType
        }:
            raise ValueError("counts_by_record_type must cover every record type")
        if {entry.key for entry in self.counts_by_split} != {
            item.value for item in DatasetSplit
        }:
            raise ValueError("counts_by_split must cover every split")


@dataclass(frozen=True, slots=True)
class CompiledDataset:
    """In-memory compiled records and their exact manifest."""

    records: tuple[CompiledRecord, ...]
    manifest: DatasetManifest

    def __post_init__(self) -> None:
        if len(self.records) != self.manifest.record_count:
            raise ValueError("record count differs from manifest")


def _require_digest(value: str, *, field_name: str) -> None:
    if len(value) != 64 or any(
        character not in "0123456789abcdef" for character in value
    ):
        raise ValueError(f"{field_name} must be a lowercase SHA-256 digest")


def _require_unique(values: tuple[str, ...], *, field_name: str) -> None:
    if len(values) != len(set(values)):
        raise ValueError(f"{field_name} must contain unique values")
