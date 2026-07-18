"""Deterministic construction and querying of the public feedback index."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable
from typing import TYPE_CHECKING

from cvf_iotql.compiler import (
    CompiledDataset,
    CompiledRecord,
    DatasetSplit,
    PromptFeedback,
    PromptMode,
)
from cvf_iotql.feedback.operational import (
    OperationalFeedback,
    operational_feedback_payload,
)
from cvf_iotql.retrieval.config import RetrievalPolicy
from cvf_iotql.retrieval.models import (
    FeedbackIndex,
    FeedbackIndexDocument,
    RetrievalHit,
    RetrievalQuery,
    RetrievalTrace,
)

if TYPE_CHECKING:
    from cvf_iotql.training.split_artifacts import (
        SplitTrainingArtifact,
        SplitTrainingRecord,
    )


class FeedbackIndexError(ValueError):
    """Raised when an index or query would violate the frozen policy."""


def build_feedback_index(
    dataset: CompiledDataset, policy: RetrievalPolicy
) -> FeedbackIndex:
    """Project only release-ready train SFT prompts into a hash-bound index."""
    documents = tuple(
        sorted(
            (
                _document_from_record(record)
                for record in dataset.records
                if record.record_type is policy.corpus_record_type
                and record.split is policy.corpus_split
            ),
            key=lambda document: document.episode_id,
        )
    )
    if not documents:
        raise FeedbackIndexError("retrieval corpus contains no eligible documents")
    if len({document.episode_id for document in documents}) != len(documents):
        raise FeedbackIndexError("retrieval corpus contains duplicate episode IDs")
    if len({document.source_record_id for document in documents}) != len(documents):
        raise FeedbackIndexError("retrieval corpus contains duplicate source records")
    index_payload = {
        "schema_version": 1,
        "index_id": policy.index_id,
        "index_version": policy.index_version,
        "policy_id": policy.policy_id,
        "policy_version": policy.policy_version,
        "policy_config_sha256": policy.config_sha256,
        "scorer_id": policy.scorer_id,
        "corpus_split": policy.corpus_split.value,
        "dataset_id": dataset.manifest.dataset_id,
        "dataset_version": dataset.manifest.dataset_version,
        "dataset_records_sha256": dataset.manifest.records_sha256,
        "documents": [_document_payload(document) for document in documents],
    }
    index_hash = hashlib.sha256(_canonical_json_bytes(index_payload)).hexdigest()
    try:
        return FeedbackIndex(
            schema_version=1,
            index_id=policy.index_id,
            index_version=policy.index_version,
            index_sha256=index_hash,
            policy_id=policy.policy_id,
            policy_version=policy.policy_version,
            policy_config_sha256=policy.config_sha256,
            scorer_id=policy.scorer_id,
            corpus_split=policy.corpus_split,
            dataset_id=dataset.manifest.dataset_id,
            dataset_version=dataset.manifest.dataset_version,
            dataset_records_sha256=dataset.manifest.records_sha256,
            documents=documents,
        )
    except ValueError as error:
        raise FeedbackIndexError(f"invalid feedback index: {error}") from error


def build_feedback_index_from_train_artifact(
    artifact: SplitTrainingArtifact,
    policy: RetrievalPolicy,
) -> FeedbackIndex:
    """Build an operational RAG index from one already-loaded train artifact."""
    if artifact.split is not DatasetSplit.TRAIN:
        raise FeedbackIndexError("operational retrieval artifact must be split=train")
    if policy.corpus_split is not DatasetSplit.TRAIN:
        raise FeedbackIndexError("retrieval policy corpus must be split=train")
    documents = tuple(
        sorted(
            (
                _document_from_split_record(record)
                for record in artifact.records
                if record.record_type is policy.corpus_record_type
            ),
            key=lambda document: document.episode_id,
        )
    )
    if not documents:
        raise FeedbackIndexError("operational retrieval corpus is empty")
    index_payload = {
        "schema_version": 2,
        "index_id": policy.index_id,
        "index_version": policy.index_version,
        "policy_id": policy.policy_id,
        "policy_version": policy.policy_version,
        "policy_config_sha256": policy.config_sha256,
        "scorer_id": policy.scorer_id,
        "corpus_split": policy.corpus_split.value,
        "dataset_id": artifact.artifact_id,
        "dataset_version": artifact.artifact_version,
        "dataset_records_sha256": artifact.records_sha256,
        "documents": [_document_payload(document) for document in documents],
    }
    index_hash = hashlib.sha256(_canonical_json_bytes(index_payload)).hexdigest()
    try:
        return FeedbackIndex(
            schema_version=2,
            index_id=policy.index_id,
            index_version=policy.index_version,
            index_sha256=index_hash,
            policy_id=policy.policy_id,
            policy_version=policy.policy_version,
            policy_config_sha256=policy.config_sha256,
            scorer_id=policy.scorer_id,
            corpus_split=policy.corpus_split,
            dataset_id=artifact.artifact_id,
            dataset_version=artifact.artifact_version,
            dataset_records_sha256=artifact.records_sha256,
            documents=documents,
        )
    except ValueError as error:
        raise FeedbackIndexError(
            f"invalid operational feedback index: {error}"
        ) from error


def build_retrieval_query(
    *,
    query_id: str,
    source_episode_id: str,
    task: str,
    schema_profile: str,
    context_title: str,
    context_scenario_family: str,
    observable_conditions: tuple[str, ...],
    context_policy_ids: tuple[str, ...],
    causal_time_contract: tuple[str, ...],
    current_query: str,
) -> RetrievalQuery:
    """Create a hash-bound current-input projection without current feedback."""
    payload = {
        "schema_version": 1,
        "query_id": query_id,
        "source_episode_id": source_episode_id,
        "task": task,
        "schema_profile": schema_profile,
        "context_title": context_title,
        "context_scenario_family": context_scenario_family,
        "observable_conditions": list(observable_conditions),
        "context_policy_ids": list(context_policy_ids),
        "causal_time_contract": list(causal_time_contract),
        "current_query": current_query,
    }
    query_hash = hashlib.sha256(_canonical_json_bytes(payload)).hexdigest()
    try:
        return RetrievalQuery(
            schema_version=1,
            query_id=query_id,
            source_episode_id=source_episode_id,
            task=task,
            schema_profile=schema_profile,
            context_title=context_title,
            context_scenario_family=context_scenario_family,
            observable_conditions=observable_conditions,
            context_policy_ids=context_policy_ids,
            causal_time_contract=causal_time_contract,
            current_query=current_query,
            query_sha256=query_hash,
        )
    except ValueError as error:
        raise FeedbackIndexError(f"invalid retrieval query: {error}") from error


def retrieve_feedback(
    index: FeedbackIndex,
    query: RetrievalQuery,
    policy: RetrievalPolicy,
) -> RetrievalTrace:
    """Return deterministic positive-score prior feedback with self-exclusion."""
    _require_index_matches_policy(index, policy)
    excluded = (query.source_episode_id,) if policy.exclude_current_episode else ()
    query_tokens = _tokens(_query_text_parts(query), pattern=policy.token_pattern)
    scored: list[tuple[float, FeedbackIndexDocument]] = []
    for document in index.documents:
        if document.episode_id in excluded:
            continue
        document_tokens = _tokens(
            _document_text_parts(document), pattern=policy.token_pattern
        )
        score = _jaccard(query_tokens, document_tokens)
        rounded = round(score, policy.score_decimal_places)
        if rounded > policy.minimum_score:
            scored.append((rounded, document))
    scored.sort(key=lambda item: (-item[0], item[1].episode_id))
    hits = tuple(
        RetrievalHit(rank=rank, score=score, document=document)
        for rank, (score, document) in enumerate(scored[: policy.top_k], start=1)
    )
    try:
        return RetrievalTrace(
            schema_version=1,
            enabled=True,
            policy_id=policy.policy_id,
            policy_version=policy.policy_version,
            policy_config_sha256=policy.config_sha256,
            index_id=index.index_id,
            index_version=index.index_version,
            index_sha256=index.index_sha256,
            scorer_id=policy.scorer_id,
            corpus_split=policy.corpus_split,
            query_id=query.query_id,
            query_sha256=query.query_sha256,
            top_k=policy.top_k,
            excluded_episode_ids=excluded,
            hits=hits,
        )
    except ValueError as error:
        raise FeedbackIndexError(f"invalid retrieval trace: {error}") from error


def feedback_index_payload(index: FeedbackIndex) -> dict[str, object]:
    """Return the complete machine-readable index including its hash."""
    return {
        "schema_version": index.schema_version,
        "index_id": index.index_id,
        "index_version": index.index_version,
        "index_sha256": index.index_sha256,
        "policy_id": index.policy_id,
        "policy_version": index.policy_version,
        "policy_config_sha256": index.policy_config_sha256,
        "scorer_id": index.scorer_id,
        "corpus_split": index.corpus_split.value,
        "dataset_id": index.dataset_id,
        "dataset_version": index.dataset_version,
        "dataset_records_sha256": index.dataset_records_sha256,
        "documents": [_document_payload(document) for document in index.documents],
    }


def retrieval_trace_payload(trace: RetrievalTrace) -> dict[str, object]:
    """Return a complete JSON-compatible retrieval disposition."""
    return {
        "schema_version": trace.schema_version,
        "enabled": trace.enabled,
        "policy_id": trace.policy_id,
        "policy_version": trace.policy_version,
        "policy_config_sha256": trace.policy_config_sha256,
        "index_id": trace.index_id,
        "index_version": trace.index_version,
        "index_sha256": trace.index_sha256,
        "scorer_id": trace.scorer_id,
        "corpus_split": (
            None if trace.corpus_split is None else trace.corpus_split.value
        ),
        "query_id": trace.query_id,
        "query_sha256": trace.query_sha256,
        "top_k": trace.top_k,
        "excluded_episode_ids": list(trace.excluded_episode_ids),
        "hits": [
            {
                "rank": hit.rank,
                "score": hit.score,
                "document": _document_payload(hit.document),
            }
            for hit in trace.hits
        ],
    }


def _document_from_record(record: CompiledRecord) -> FeedbackIndexDocument:
    prompt = record.prompt
    if prompt.mode is not PromptMode.APPLY_FEEDBACK:
        raise FeedbackIndexError(
            f"eligible index record is not apply-feedback SFT: {record.record_id}"
        )
    feedback = prompt.analyst_feedback
    if feedback is None:
        raise FeedbackIndexError(
            f"eligible index record lacks reviewed feedback: {record.record_id}"
        )
    text_payload = _retrieval_text_payload(
        task=prompt.task,
        schema_profile=prompt.schema_profile,
        context_title=prompt.context_title,
        context_scenario_family=prompt.context_scenario_family,
        observable_conditions=prompt.observable_conditions,
        context_policy_ids=prompt.context_policy_ids,
        causal_time_contract=prompt.causal_time_contract,
        source_query=prompt.query_before,
    )
    text_hash = hashlib.sha256(_canonical_json_bytes(text_payload)).hexdigest()
    try:
        return FeedbackIndexDocument(
            schema_version=1,
            episode_id=record.source_feedback_episode_id,
            episode_sha256=record.source_feedback.episode_sha256,
            source_record_id=record.record_id,
            source_fixture_id=record.provenance.source_fixture_id,
            source_fixture_version=record.provenance.source_fixture_version,
            split=record.split,
            source_scenario_family=record.source_scenario_family,
            mutation_code=record.mutation_code,
            task=prompt.task,
            schema_profile=prompt.schema_profile,
            context_title=prompt.context_title,
            context_scenario_family=prompt.context_scenario_family,
            observable_conditions=prompt.observable_conditions,
            context_policy_ids=prompt.context_policy_ids,
            causal_time_contract=prompt.causal_time_contract,
            source_query=prompt.query_before,
            feedback=feedback,
            retrieval_text_sha256=text_hash,
        )
    except ValueError as error:
        raise FeedbackIndexError(
            f"invalid index document {record.record_id}: {error}"
        ) from error


def _document_from_split_record(
    record: SplitTrainingRecord,
) -> FeedbackIndexDocument:
    if record.split is not DatasetSplit.TRAIN:
        raise FeedbackIndexError("operational index record must be split=train")
    feedback = record.prompt.analyst_feedback
    if feedback is None:
        raise FeedbackIndexError(
            f"operational index record lacks feedback: {record.record_id}"
        )
    scenario_family = record.prompt.scenario_family
    if scenario_family is None:
        raise FeedbackIndexError(
            "RAG index compiler requires an explicit evaluator-side scenario family"
        )
    fixture_groups = tuple(
        value.removeprefix("fixture:")
        for value in record.protected_group_ids
        if value.startswith("fixture:")
    )
    if len(fixture_groups) != 1:
        raise FeedbackIndexError(
            f"operational index record lacks one fixture group: {record.record_id}"
        )
    text_payload = _retrieval_text_payload(
        task=record.prompt.task,
        schema_profile=record.prompt.schema_profile,
        context_title=record.prompt.context_title,
        context_scenario_family=scenario_family,
        observable_conditions=record.prompt.observable_conditions,
        context_policy_ids=(),
        causal_time_contract=record.prompt.causal_time_contract,
        source_query=record.prompt.query_before,
    )
    text_hash = hashlib.sha256(_canonical_json_bytes(text_payload)).hexdigest()
    try:
        return FeedbackIndexDocument(
            schema_version=2,
            episode_id=record.source_feedback_episode_id,
            episode_sha256=record.source_feedback_episode_sha256,
            source_record_id=record.record_id,
            source_fixture_id=fixture_groups[0],
            source_fixture_version=1,
            split=record.split,
            source_scenario_family=record.source_scenario_family,
            mutation_code=record.mutation_code,
            task=record.prompt.task,
            schema_profile=record.prompt.schema_profile,
            context_title=record.prompt.context_title,
            context_scenario_family=scenario_family,
            observable_conditions=record.prompt.observable_conditions,
            context_policy_ids=(),
            causal_time_contract=record.prompt.causal_time_contract,
            source_query=record.prompt.query_before,
            feedback=feedback,
            retrieval_text_sha256=text_hash,
        )
    except ValueError as error:
        raise FeedbackIndexError(
            f"invalid operational index document {record.record_id}: {error}"
        ) from error


def _require_index_matches_policy(
    index: FeedbackIndex, policy: RetrievalPolicy
) -> None:
    observed = (
        index.index_id,
        index.index_version,
        index.policy_id,
        index.policy_version,
        index.policy_config_sha256,
        index.scorer_id,
        index.corpus_split,
    )
    expected = (
        policy.index_id,
        policy.index_version,
        policy.policy_id,
        policy.policy_version,
        policy.config_sha256,
        policy.scorer_id,
        policy.corpus_split,
    )
    if observed != expected:
        raise FeedbackIndexError("feedback index does not match retrieval policy")


def _tokens(parts: Iterable[str], *, pattern: str) -> frozenset[str]:
    compiled = re.compile(pattern)
    return frozenset(
        token.casefold() for part in parts for token in compiled.findall(part)
    )


def _jaccard(left: frozenset[str], right: frozenset[str]) -> float:
    union = left | right
    if not union:
        return 0.0
    return len(left & right) / len(union)


def _query_text_parts(query: RetrievalQuery) -> tuple[str, ...]:
    return (
        query.task,
        query.schema_profile,
        query.context_title,
        query.context_scenario_family,
        *query.observable_conditions,
        *query.context_policy_ids,
        *query.causal_time_contract,
        query.current_query,
    )


def _document_text_parts(document: FeedbackIndexDocument) -> tuple[str, ...]:
    return (
        document.task,
        document.schema_profile,
        document.context_title,
        document.context_scenario_family,
        *document.observable_conditions,
        *document.context_policy_ids,
        *document.causal_time_contract,
        document.source_query,
    )


def _document_payload(document: FeedbackIndexDocument) -> dict[str, object]:
    return {
        "schema_version": document.schema_version,
        "episode_id": document.episode_id,
        "episode_sha256": document.episode_sha256,
        "source_record_id": document.source_record_id,
        "source_fixture_id": document.source_fixture_id,
        "source_fixture_version": document.source_fixture_version,
        "split": document.split.value,
        "source_scenario_family": document.source_scenario_family,
        "mutation_code": document.mutation_code,
        "task": document.task,
        "schema_profile": document.schema_profile,
        "context_title": document.context_title,
        "context_scenario_family": document.context_scenario_family,
        "observable_conditions": list(document.observable_conditions),
        "context_policy_ids": list(document.context_policy_ids),
        "causal_time_contract": list(document.causal_time_contract),
        "source_query": document.source_query,
        "feedback": _feedback_payload(document.feedback),
        "retrieval_text_sha256": document.retrieval_text_sha256,
    }


def _feedback_payload(
    feedback: PromptFeedback | OperationalFeedback,
) -> dict[str, object]:
    if isinstance(feedback, OperationalFeedback):
        return operational_feedback_payload(feedback)
    return {
        "diagnosis": list(feedback.diagnosis),
        "critique": feedback.critique,
        "apply_when": list(feedback.apply_when),
        "do_not_apply_when": list(feedback.do_not_apply_when),
        "desired_changes": list(feedback.desired_changes),
    }


def _retrieval_text_payload(
    *,
    task: str,
    schema_profile: str,
    context_title: str,
    context_scenario_family: str,
    observable_conditions: tuple[str, ...],
    context_policy_ids: tuple[str, ...],
    causal_time_contract: tuple[str, ...],
    source_query: str,
) -> dict[str, object]:
    return {
        "task": task,
        "schema_profile": schema_profile,
        "context_title": context_title,
        "context_scenario_family": context_scenario_family,
        "observable_conditions": list(observable_conditions),
        "context_policy_ids": list(context_policy_ids),
        "causal_time_contract": list(causal_time_contract),
        "source_query": source_query,
    }


def _canonical_json_bytes(value: object) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
