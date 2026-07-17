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


def _require_digest(value: str, *, field_name: str) -> None:
    if len(value) != 64 or any(
        character not in "0123456789abcdef" for character in value
    ):
        raise ValueError(f"{field_name} must be a lowercase SHA-256 digest")
