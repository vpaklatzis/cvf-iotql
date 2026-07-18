"""Typed public feedback-index and retrieval-provenance records."""

from __future__ import annotations

import re
from dataclasses import dataclass
from math import isfinite

from cvf_iotql.compiler import DatasetSplit, PromptFeedback
from cvf_iotql.domain._validation import require_non_empty, require_non_empty_items
from cvf_iotql.feedback.operational import OperationalFeedback


@dataclass(frozen=True, slots=True)
class FeedbackIndexDocument:
    """One allowlisted train-feedback document with immutable provenance."""

    schema_version: int
    episode_id: str
    episode_sha256: str
    source_record_id: str
    source_fixture_id: str
    source_fixture_version: int
    split: DatasetSplit
    source_scenario_family: str
    mutation_code: str
    task: str
    schema_profile: str
    context_title: str
    context_scenario_family: str
    observable_conditions: tuple[str, ...]
    context_policy_ids: tuple[str, ...]
    causal_time_contract: tuple[str, ...]
    source_query: str
    feedback: PromptFeedback | OperationalFeedback
    retrieval_text_sha256: str

    def __post_init__(self) -> None:
        if self.schema_version not in {1, 2}:
            raise ValueError("feedback index document schema_version must be 1 or 2")
        if self.schema_version == 1 and not isinstance(self.feedback, PromptFeedback):
            raise ValueError(
                "schema-version-1 document requires legacy prompt feedback"
            )
        if self.schema_version == 2 and not isinstance(
            self.feedback, OperationalFeedback
        ):
            raise ValueError("schema-version-2 document requires operational feedback")
        for field_name in (
            "episode_id",
            "source_record_id",
            "source_fixture_id",
            "source_scenario_family",
            "mutation_code",
            "task",
            "schema_profile",
            "context_title",
            "context_scenario_family",
            "source_query",
        ):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        if self.source_fixture_version <= 0:
            raise ValueError("source_fixture_version must be positive")
        if self.split is not DatasetSplit.TRAIN:
            raise ValueError("feedback index documents must be train split")
        if re.fullmatch(r"QD-[0-9]{2}", self.mutation_code) is None:
            raise ValueError("mutation_code must use QD-NN format")
        for field_name in ("observable_conditions", "causal_time_contract"):
            require_non_empty_items(getattr(self, field_name), field_name=field_name)
        if len(set(self.context_policy_ids)) != len(self.context_policy_ids):
            raise ValueError("context_policy_ids must be unique")
        _require_digest(self.episode_sha256, field_name="episode_sha256")
        _require_digest(self.retrieval_text_sha256, field_name="retrieval_text_sha256")


@dataclass(frozen=True, slots=True)
class FeedbackIndex:
    """Hash-bound train-only corpus used by one retrieval policy."""

    schema_version: int
    index_id: str
    index_version: int
    index_sha256: str
    policy_id: str
    policy_version: int
    policy_config_sha256: str
    scorer_id: str
    corpus_split: DatasetSplit
    dataset_id: str
    dataset_version: int
    dataset_records_sha256: str
    documents: tuple[FeedbackIndexDocument, ...]

    def __post_init__(self) -> None:
        if self.schema_version not in {1, 2}:
            raise ValueError("feedback index schema_version must be 1 or 2")
        for field_name in ("index_id", "policy_id", "scorer_id", "dataset_id"):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        if min(self.index_version, self.policy_version, self.dataset_version) <= 0:
            raise ValueError("index, policy, and dataset versions must be positive")
        if self.corpus_split is not DatasetSplit.TRAIN:
            raise ValueError("feedback index corpus_split must be train")
        if not self.documents:
            raise ValueError("feedback index cannot be empty")
        if any(document.split is not self.corpus_split for document in self.documents):
            raise ValueError("feedback index contains a non-corpus split document")
        if any(
            document.schema_version != self.schema_version
            for document in self.documents
        ):
            raise ValueError("feedback index and document schema versions must match")
        episode_ids = tuple(document.episode_id for document in self.documents)
        record_ids = tuple(document.source_record_id for document in self.documents)
        if len(set(episode_ids)) != len(episode_ids):
            raise ValueError("feedback index episode IDs must be unique")
        if len(set(record_ids)) != len(record_ids):
            raise ValueError("feedback index source record IDs must be unique")
        if episode_ids != tuple(sorted(episode_ids)):
            raise ValueError("feedback index documents must be episode-sorted")
        for field_name in (
            "index_sha256",
            "policy_config_sha256",
            "dataset_records_sha256",
        ):
            _require_digest(getattr(self, field_name), field_name=field_name)


@dataclass(frozen=True, slots=True)
class RetrievalQuery:
    """Current public model input projected for retrieval only."""

    schema_version: int
    query_id: str
    source_episode_id: str
    task: str
    schema_profile: str
    context_title: str
    context_scenario_family: str
    observable_conditions: tuple[str, ...]
    context_policy_ids: tuple[str, ...]
    causal_time_contract: tuple[str, ...]
    current_query: str
    query_sha256: str

    def __post_init__(self) -> None:
        if self.schema_version != 1:
            raise ValueError("retrieval query schema_version must be 1")
        for field_name in (
            "query_id",
            "source_episode_id",
            "task",
            "schema_profile",
            "context_title",
            "context_scenario_family",
            "current_query",
        ):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        for field_name in ("observable_conditions", "causal_time_contract"):
            require_non_empty_items(getattr(self, field_name), field_name=field_name)
        if len(set(self.context_policy_ids)) != len(self.context_policy_ids):
            raise ValueError("context_policy_ids must be unique")
        _require_digest(self.query_sha256, field_name="query_sha256")


@dataclass(frozen=True, slots=True)
class RetrievalHit:
    """One ranked prior-feedback document and deterministic similarity score."""

    rank: int
    score: float
    document: FeedbackIndexDocument

    def __post_init__(self) -> None:
        if self.rank <= 0:
            raise ValueError("retrieval rank must be positive")
        if not isfinite(self.score) or not 0.0 < self.score <= 1.0:
            raise ValueError("retrieval score must be finite and in (0, 1]")


@dataclass(frozen=True, slots=True)
class RetrievalTrace:
    """Complete retrieval disposition recorded before candidate evaluation."""

    schema_version: int
    enabled: bool
    policy_id: str | None
    policy_version: int | None
    policy_config_sha256: str | None
    index_id: str | None
    index_version: int | None
    index_sha256: str | None
    scorer_id: str | None
    corpus_split: DatasetSplit | None
    query_id: str | None
    query_sha256: str | None
    top_k: int | None
    excluded_episode_ids: tuple[str, ...]
    hits: tuple[RetrievalHit, ...]

    def __post_init__(self) -> None:
        if self.schema_version != 1:
            raise ValueError("retrieval trace schema_version must be 1")
        optional_values = (
            self.policy_id,
            self.policy_version,
            self.policy_config_sha256,
            self.index_id,
            self.index_version,
            self.index_sha256,
            self.scorer_id,
            self.corpus_split,
            self.query_id,
            self.query_sha256,
            self.top_k,
        )
        if not self.enabled:
            if any(value is not None for value in optional_values):
                raise ValueError("disabled retrieval cannot retain policy metadata")
            if self.excluded_episode_ids or self.hits:
                raise ValueError("disabled retrieval cannot retain exclusions or hits")
            return
        if any(value is None for value in optional_values):
            raise ValueError("enabled retrieval requires complete policy metadata")
        for field_name in ("policy_id", "index_id", "scorer_id", "query_id"):
            value = getattr(self, field_name)
            if not isinstance(value, str):
                raise ValueError(f"{field_name} must be present")
            require_non_empty(value, field_name=field_name)
        if not isinstance(self.policy_version, int) or self.policy_version <= 0:
            raise ValueError("policy_version must be positive")
        if not isinstance(self.index_version, int) or self.index_version <= 0:
            raise ValueError("index_version must be positive")
        if not isinstance(self.top_k, int) or self.top_k <= 0:
            raise ValueError("top_k must be positive")
        if self.corpus_split is not DatasetSplit.TRAIN:
            raise ValueError("retrieval trace corpus_split must be train")
        for field_name in (
            "policy_config_sha256",
            "index_sha256",
            "query_sha256",
        ):
            value = getattr(self, field_name)
            if not isinstance(value, str):
                raise ValueError(f"{field_name} must be present")
            _require_digest(value, field_name=field_name)
        require_non_empty_items(
            self.excluded_episode_ids, field_name="excluded_episode_ids"
        )
        if len(set(self.excluded_episode_ids)) != len(self.excluded_episode_ids):
            raise ValueError("excluded_episode_ids must be unique")
        if len(self.hits) > self.top_k:
            raise ValueError("retrieval hits exceed top_k")
        if tuple(hit.rank for hit in self.hits) != tuple(range(1, len(self.hits) + 1)):
            raise ValueError("retrieval hit ranks must be contiguous from one")
        hit_episode_ids = tuple(hit.document.episode_id for hit in self.hits)
        if len(set(hit_episode_ids)) != len(hit_episode_ids):
            raise ValueError("retrieval hit episode IDs must be unique")
        for previous, current in zip(self.hits, self.hits[1:], strict=False):
            if previous.score < current.score:
                raise ValueError("retrieval hits must be score-descending")
            if (
                previous.score == current.score
                and previous.document.episode_id > current.document.episode_id
            ):
                raise ValueError("retrieval score ties must be episode-sorted")
        if any(
            hit.document.episode_id in self.excluded_episode_ids for hit in self.hits
        ):
            raise ValueError("retrieval returned an explicitly excluded episode")

    @classmethod
    def disabled(cls) -> RetrievalTrace:
        """Return an explicit no-retrieval disposition for control methods."""
        return cls(
            schema_version=1,
            enabled=False,
            policy_id=None,
            policy_version=None,
            policy_config_sha256=None,
            index_id=None,
            index_version=None,
            index_sha256=None,
            scorer_id=None,
            corpus_split=None,
            query_id=None,
            query_sha256=None,
            top_k=None,
            excluded_episode_ids=(),
            hits=(),
        )


def _require_digest(value: str, *, field_name: str) -> None:
    if len(value) != 64 or any(
        character not in "0123456789abcdef" for character in value
    ):
        raise ValueError(f"{field_name} must be a lowercase SHA-256 digest")
