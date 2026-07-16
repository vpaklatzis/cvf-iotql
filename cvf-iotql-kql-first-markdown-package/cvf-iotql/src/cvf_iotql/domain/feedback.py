"""Typed placeholder for contextual analyst-feedback episodes."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from cvf_iotql.domain._validation import (
    require_non_empty,
    require_non_empty_items,
    require_utc,
)


@dataclass(frozen=True, slots=True)
class FeedbackEpisode:
    """Reviewed feedback with explicit applicability and counter-scope."""

    episode_id: str
    diagnosis: tuple[str, ...]
    critique: str
    apply_when: tuple[str, ...]
    do_not_apply_when: tuple[str, ...]
    desired_changes: tuple[str, ...]
    evidence_references: tuple[str, ...]
    analyst_confidence: float
    provenance: str
    created_at: datetime
    query_before: str
    query_after: str
    annotator_id: str
    reviewer_id: str | None = None

    def __post_init__(self) -> None:
        require_utc(self.created_at, field_name="created_at")
        for field_name in (
            "episode_id",
            "critique",
            "provenance",
            "query_before",
            "query_after",
            "annotator_id",
        ):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        if self.reviewer_id is not None:
            require_non_empty(self.reviewer_id, field_name="reviewer_id")
        for field_name in (
            "diagnosis",
            "apply_when",
            "do_not_apply_when",
            "desired_changes",
            "evidence_references",
        ):
            require_non_empty_items(
                getattr(self, field_name),
                field_name=field_name,
            )
        if not 0.0 <= self.analyst_confidence <= 1.0:
            raise ValueError("analyst_confidence must be between 0.0 and 1.0")
