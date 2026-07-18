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
