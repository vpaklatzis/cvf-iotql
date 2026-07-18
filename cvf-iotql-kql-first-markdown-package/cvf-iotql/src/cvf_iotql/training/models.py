"""Typed records for completion-only supervised adaptation."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from cvf_iotql.domain._validation import require_non_empty, require_non_empty_items


class TrainingRole(StrEnum):
    """Roles in one official chat-template training conversation."""

    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"


class PreferencePairType(StrEnum):
    """Ordinary or preservation-aware preference-pair semantics."""

    APPLICABLE_CORRECTION = "applicable_correction"
    MALICIOUS_CASE_PRESERVATION = "malicious_case_preservation"
    NON_APPLICABLE_PRESERVATION = "non_applicable_preservation"


class ContextualEvidenceRole(StrEnum):
    """Native context role used to ground one contextual pair."""

    ACTIVE_CONTEXT = "active_context"
    MALICIOUS_PRESERVATION = "malicious_preservation"
    NON_APPLICABLE = "non_applicable"


class PairOrientation(StrEnum):
    """Which native query disposition is preferred in the current context."""

    ACCEPTED_OVER_DEFECTIVE = "accepted_over_defective"
    DEFECTIVE_OVER_ACCEPTED = "defective_over_accepted"


class PromptContract(StrEnum):
    """Evaluator-only contract controlling whether feedback is model-visible."""

    FEEDBACK_CONDITIONED = "feedback_conditioned"
    FEEDBACK_FREE_TRANSFER = "feedback_free_transfer"


@dataclass(frozen=True, slots=True)
class TrainingMessage:
    """One immutable text-only training turn."""

    role: TrainingRole
    content: str

    def __post_init__(self) -> None:
        require_non_empty(self.content, field_name="content")


@dataclass(frozen=True, slots=True)
class SFTConversation:
    """One train-only conversation retaining protected source provenance."""

    record_id: str
    source_feedback_episode_id: str
    source_scenario_family: str
    mutation_code: str
    protected_group_ids: tuple[str, ...]
    messages: tuple[TrainingMessage, ...]

    def __post_init__(self) -> None:
        for field_name in (
            "record_id",
            "source_feedback_episode_id",
            "source_scenario_family",
            "mutation_code",
        ):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        require_non_empty_items(
            self.protected_group_ids, field_name="protected_group_ids"
        )
        if len(set(self.protected_group_ids)) != len(self.protected_group_ids):
            raise ValueError("protected_group_ids must be unique")
        if tuple(message.role for message in self.messages) != (
            TrainingRole.SYSTEM,
            TrainingRole.USER,
            TrainingRole.ASSISTANT,
        ):
            raise ValueError(
                "SFT messages must contain one system, user, and assistant turn"
            )


@dataclass(frozen=True, slots=True)
class SFTDataset:
    """Exact train-only SFT projection and canonical content identity."""

    dataset_id: str
    dataset_version: int
    source_records_sha256: str
    compiler_config_sha256: str
    training_dataset_sha256: str
    conversations: tuple[SFTConversation, ...]

    def __post_init__(self) -> None:
        require_non_empty(self.dataset_id, field_name="dataset_id")
        if self.dataset_version <= 0:
            raise ValueError("dataset_version must be positive")
        for field_name in (
            "source_records_sha256",
            "compiler_config_sha256",
            "training_dataset_sha256",
        ):
            _require_digest(getattr(self, field_name), field_name=field_name)
        if not self.conversations:
            raise ValueError("SFT dataset must contain at least one conversation")
        record_ids = tuple(item.record_id for item in self.conversations)
        if tuple(sorted(record_ids)) != record_ids or len(set(record_ids)) != len(
            record_ids
        ):
            raise ValueError("SFT conversations must have sorted unique record IDs")


@dataclass(frozen=True, slots=True)
class PreferencePair:
    """One behaviorally grounded ordinary-preference training pair."""

    record_id: str
    source_feedback_episode_id: str
    source_feedback_episode_sha256: str
    source_scenario_family: str
    mutation_code: str
    protected_group_ids: tuple[str, ...]
    pair_type: PreferencePairType
    active_evidence_id: str
    active_evidence_sha256: str
    accepted_execution_id: str
    accepted_result_sha256: str
    accepted_query_sha256: str
    defective_execution_id: str
    defective_result_sha256: str
    defective_query_sha256: str
    prompt: tuple[TrainingMessage, ...]
    chosen: tuple[TrainingMessage, ...]
    rejected: tuple[TrainingMessage, ...]

    def __post_init__(self) -> None:
        for field_name in (
            "record_id",
            "source_feedback_episode_id",
            "source_scenario_family",
            "mutation_code",
            "active_evidence_id",
            "accepted_execution_id",
            "defective_execution_id",
        ):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        for field_name in (
            "source_feedback_episode_sha256",
            "active_evidence_sha256",
            "accepted_result_sha256",
            "accepted_query_sha256",
            "defective_result_sha256",
            "defective_query_sha256",
        ):
            _require_digest(getattr(self, field_name), field_name=field_name)
        require_non_empty_items(
            self.protected_group_ids, field_name="protected_group_ids"
        )
        if len(set(self.protected_group_ids)) != len(self.protected_group_ids):
            raise ValueError("protected_group_ids must be unique")
        if tuple(item.role for item in self.prompt) != (
            TrainingRole.SYSTEM,
            TrainingRole.USER,
        ):
            raise ValueError("preference prompt must contain system and user turns")
        if tuple(item.role for item in self.chosen) != (TrainingRole.ASSISTANT,):
            raise ValueError("chosen output must contain one assistant turn")
        if tuple(item.role for item in self.rejected) != (TrainingRole.ASSISTANT,):
            raise ValueError("rejected output must contain one assistant turn")
        if self.chosen == self.rejected:
            raise ValueError("chosen and rejected messages must differ")


@dataclass(frozen=True, slots=True)
class PreferenceDataset:
    """Exact train-only ordinary-preference projection and content identity."""

    dataset_id: str
    dataset_version: int
    source_records_sha256: str
    compiler_config_sha256: str
    native_evidence_report_id: str
    native_evidence_report_sha256: str
    preference_dataset_sha256: str
    pairs: tuple[PreferencePair, ...]
    selected_preservation_count: int
    selected_transfer_count: int

    def __post_init__(self) -> None:
        for field_name in ("dataset_id", "native_evidence_report_id"):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        if self.dataset_version <= 0:
            raise ValueError("dataset_version must be positive")
        for field_name in (
            "source_records_sha256",
            "compiler_config_sha256",
            "native_evidence_report_sha256",
            "preference_dataset_sha256",
        ):
            _require_digest(getattr(self, field_name), field_name=field_name)
        if not self.pairs:
            raise ValueError("preference dataset must contain at least one pair")
        record_ids = tuple(item.record_id for item in self.pairs)
        if tuple(sorted(record_ids)) != record_ids or len(set(record_ids)) != len(
            record_ids
        ):
            raise ValueError("preference pairs must have sorted unique record IDs")
        if self.selected_preservation_count != 0 or self.selected_transfer_count != 0:
            raise ValueError(
                "ordinary preference data cannot select preservation/transfer"
            )


@dataclass(frozen=True, slots=True)
class ContextualPreferencePair:
    """One role-bound contextual or preservation-aware training pair."""

    record_id: str
    source_record_type: str
    source_prompt_mode: str
    source_feedback_episode_id: str
    source_feedback_episode_sha256: str
    source_scenario_family: str
    mutation_code: str
    protected_group_ids: tuple[str, ...]
    pair_type: PreferencePairType
    context_role: ContextualEvidenceRole
    context_case_id: str
    context_sha256: str
    context_title: str
    observable_conditions: tuple[str, ...]
    context_policy_ids: tuple[str, ...]
    evidence_id: str
    evidence_sha256: str
    accepted_execution_id: str
    accepted_result_sha256: str
    accepted_query_sha256: str
    defective_execution_id: str
    defective_result_sha256: str
    defective_query_sha256: str
    orientation: PairOrientation
    rejection_reason: str
    expected_rejected_behavioral_failure: str
    prompt: tuple[TrainingMessage, ...]
    chosen: tuple[TrainingMessage, ...]
    rejected: tuple[TrainingMessage, ...]

    def __post_init__(self) -> None:
        for field_name in (
            "record_id",
            "source_record_type",
            "source_prompt_mode",
            "source_feedback_episode_id",
            "source_scenario_family",
            "mutation_code",
            "context_case_id",
            "context_title",
            "evidence_id",
            "accepted_execution_id",
            "defective_execution_id",
            "rejection_reason",
            "expected_rejected_behavioral_failure",
        ):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        for field_name in (
            "source_feedback_episode_sha256",
            "context_sha256",
            "evidence_sha256",
            "accepted_result_sha256",
            "accepted_query_sha256",
            "defective_result_sha256",
            "defective_query_sha256",
        ):
            _require_digest(getattr(self, field_name), field_name=field_name)
        require_non_empty_items(
            self.protected_group_ids, field_name="protected_group_ids"
        )
        require_non_empty_items(
            self.observable_conditions, field_name="observable_conditions"
        )
        if len(set(self.protected_group_ids)) != len(self.protected_group_ids):
            raise ValueError("protected_group_ids must be unique")
        if len(set(self.context_policy_ids)) != len(self.context_policy_ids):
            raise ValueError("context_policy_ids must be unique")
        if tuple(item.role for item in self.prompt) != (
            TrainingRole.SYSTEM,
            TrainingRole.USER,
        ):
            raise ValueError("contextual prompt must contain system and user turns")
        if tuple(item.role for item in self.chosen) != (TrainingRole.ASSISTANT,):
            raise ValueError("contextual chosen output must be one assistant turn")
        if tuple(item.role for item in self.rejected) != (TrainingRole.ASSISTANT,):
            raise ValueError("contextual rejected output must be one assistant turn")
        if self.chosen == self.rejected:
            raise ValueError("contextual chosen and rejected messages must differ")
        expected = {
            PreferencePairType.APPLICABLE_CORRECTION: (
                "preference",
                "apply_feedback",
                ContextualEvidenceRole.ACTIVE_CONTEXT,
                PairOrientation.ACCEPTED_OVER_DEFECTIVE,
            ),
            PreferencePairType.MALICIOUS_CASE_PRESERVATION: (
                "transfer",
                "transfer_without_feedback",
                ContextualEvidenceRole.MALICIOUS_PRESERVATION,
                PairOrientation.ACCEPTED_OVER_DEFECTIVE,
            ),
            PreferencePairType.NON_APPLICABLE_PRESERVATION: (
                "preservation",
                "preserve_near_twin",
                ContextualEvidenceRole.NON_APPLICABLE,
                PairOrientation.DEFECTIVE_OVER_ACCEPTED,
            ),
        }[self.pair_type]
        observed = (
            self.source_record_type,
            self.source_prompt_mode,
            self.context_role,
            self.orientation,
        )
        if observed != expected:
            raise ValueError("contextual pair type, role, mode, or orientation differs")


@dataclass(frozen=True, slots=True)
class PairTypeWeight:
    """Frozen coefficient for one contextual pair type."""

    pair_type: PreferencePairType
    weight: float

    def __post_init__(self) -> None:
        if self.weight != 1.0:
            raise ValueError("pilot contextual pair weights must equal 1.0")


@dataclass(frozen=True, slots=True)
class TrainingDimensionCount:
    """One deterministic contextual dataset count dimension."""

    key: str
    count: int

    def __post_init__(self) -> None:
        require_non_empty(self.key, field_name="key")
        if self.count < 0:
            raise ValueError("training dimension count cannot be negative")


@dataclass(frozen=True, slots=True)
class ContextualPreferenceDataset:
    """Exact train-only contextual-plus-preservation projection."""

    dataset_id: str
    dataset_version: int
    source_records_sha256: str
    compiler_config_sha256: str
    native_evidence_report_id: str
    native_evidence_report_sha256: str
    preference_dataset_sha256: str
    ordinary_baseline_preference_dataset_sha256: str
    objective_id: str
    contextual_enabled: bool
    pair_type_weights: tuple[PairTypeWeight, ...]
    pairs: tuple[ContextualPreferencePair, ...]
    counts_by_record_type: tuple[TrainingDimensionCount, ...]
    counts_by_pair_type: tuple[TrainingDimensionCount, ...]
    counts_by_context_role: tuple[TrainingDimensionCount, ...]
    counts_by_mutation: tuple[TrainingDimensionCount, ...]
    counts_by_scenario: tuple[TrainingDimensionCount, ...]
    selected_preference_count: int
    selected_preservation_count: int
    selected_transfer_count: int
    near_twin_leakage_audit_passed: bool

    def __post_init__(self) -> None:
        for field_name in (
            "dataset_id",
            "native_evidence_report_id",
            "objective_id",
        ):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        if self.dataset_version <= 0:
            raise ValueError("contextual dataset_version must be positive")
        for field_name in (
            "source_records_sha256",
            "compiler_config_sha256",
            "native_evidence_report_sha256",
            "preference_dataset_sha256",
            "ordinary_baseline_preference_dataset_sha256",
        ):
            _require_digest(getattr(self, field_name), field_name=field_name)
        if not self.contextual_enabled:
            raise ValueError("contextual dataset represents only enabled mode")
        if self.objective_id != "equal-record-contextual-preservation-dpo-v1":
            raise ValueError("contextual objective identity is unsupported")
        expected_pair_types = tuple(PreferencePairType)
        if tuple(item.pair_type for item in self.pair_type_weights) != (
            expected_pair_types
        ):
            raise ValueError("contextual pair weights must cover every pair type")
        if not self.pairs or not self.near_twin_leakage_audit_passed:
            raise ValueError("contextual dataset requires audited pairs")
        record_ids = tuple(item.record_id for item in self.pairs)
        if tuple(sorted(record_ids)) != record_ids or len(set(record_ids)) != len(
            record_ids
        ):
            raise ValueError("contextual pairs must have sorted unique record IDs")
        if (
            self.selected_preference_count
            + self.selected_preservation_count
            + self.selected_transfer_count
            != len(self.pairs)
        ):
            raise ValueError("contextual selected counts do not sum to pair count")
        for field_name in (
            "counts_by_record_type",
            "counts_by_pair_type",
            "counts_by_context_role",
            "counts_by_mutation",
            "counts_by_scenario",
        ):
            values = getattr(self, field_name)
            keys = tuple(item.key for item in values)
            if tuple(sorted(keys)) != keys or len(keys) != len(set(keys)):
                raise ValueError(f"{field_name} must have sorted unique keys")
            if sum(item.count for item in values) != len(self.pairs):
                raise ValueError(f"{field_name} counts do not sum to pair count")


@dataclass(frozen=True, slots=True)
class RenderedPreferencePair:
    """One exact non-conversational row rendered by the official processor."""

    record_id: str
    prompt: str
    chosen: str
    rejected: str

    def __post_init__(self) -> None:
        for field_name in ("record_id", "prompt", "chosen", "rejected"):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        if self.chosen == self.rejected:
            raise ValueError("rendered chosen and rejected outputs must differ")


@dataclass(frozen=True, slots=True)
class RenderedPreferenceDataset:
    """Exact processor-rendered DPO rows and their immutable identity."""

    source_preference_dataset_sha256: str
    framework_dataset_sha256: str
    rows: tuple[RenderedPreferencePair, ...]

    def __post_init__(self) -> None:
        _require_digest(
            self.source_preference_dataset_sha256,
            field_name="source_preference_dataset_sha256",
        )
        _require_digest(
            self.framework_dataset_sha256,
            field_name="framework_dataset_sha256",
        )
        if not self.rows:
            raise ValueError("rendered preference dataset must contain rows")
        record_ids = tuple(item.record_id for item in self.rows)
        if len(record_ids) != len(set(record_ids)):
            raise ValueError("rendered preference record IDs must be unique")


def _require_digest(value: str, *, field_name: str) -> None:
    if len(value) != 64 or any(
        character not in "0123456789abcdef" for character in value
    ):
        raise ValueError(f"{field_name} must be a lowercase SHA-256 digest")
