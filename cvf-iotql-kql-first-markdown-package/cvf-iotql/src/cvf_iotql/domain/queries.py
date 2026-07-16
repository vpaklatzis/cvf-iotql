"""Typed placeholders for native KQL artifacts and semantic results."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from cvf_iotql.domain._validation import require_non_empty

QueryBackend = Literal["kql"]


@dataclass(frozen=True, slots=True)
class QueryArtifact:
    """One native query artifact; no execution behavior is attached."""

    artifact_id: str
    backend: QueryBackend
    query_text: str
    schema_profile: str
    source_episode_id: str | None = None

    def __post_init__(self) -> None:
        for field_name in ("artifact_id", "query_text", "schema_profile"):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        if self.backend != "kql":
            raise ValueError("backend must be 'kql' until the KQL study is frozen")
        if self.source_episode_id is not None:
            require_non_empty(self.source_episode_id, field_name="source_episode_id")


@dataclass(frozen=True, slots=True)
class QueryExecutionResult:
    """SDK-neutral result placeholder for a future native executor."""

    query_artifact_id: str
    query_valid: bool
    execution_valid: bool
    output_schema_valid: bool
    rows: tuple[Mapping[str, object], ...] = ()
    error_category: str | None = None

    def __post_init__(self) -> None:
        require_non_empty(self.query_artifact_id, field_name="query_artifact_id")
        if self.execution_valid and not self.query_valid:
            raise ValueError("execution_valid requires query_valid")
        if self.output_schema_valid and not self.execution_valid:
            raise ValueError("output_schema_valid requires execution_valid")
        if self.error_category is not None:
            require_non_empty(self.error_category, field_name="error_category")
        if self.query_valid and self.execution_valid and self.output_schema_valid:
            if self.error_category is not None:
                raise ValueError("a fully valid result cannot have an error_category")
        elif self.error_category is None:
            raise ValueError("an invalid result requires an error_category")
