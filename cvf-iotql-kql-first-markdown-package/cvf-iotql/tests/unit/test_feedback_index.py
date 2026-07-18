"""Leakage isolation and deterministic feedback-retrieval tests."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from cvf_iotql.compiler import (
    CompiledDataset,
    CompiledRecordType,
    DatasetSplit,
    compile_feedback_dataset,
    load_compiler_config,
)
from cvf_iotql.retrieval import (
    FeedbackIndex,
    RetrievalQuery,
    RetrievalSerializationError,
    build_feedback_index,
    build_feedback_index_from_train_artifact,
    build_retrieval_query,
    feedback_index_from_payload,
    feedback_index_json_bytes,
    feedback_index_payload,
    load_retrieval_policy,
    retrieval_trace_from_payload,
    retrieval_trace_payload,
    retrieve_feedback,
)
from cvf_iotql.training.split_artifacts import load_split_training_artifact


def _dataset() -> CompiledDataset:
    return compile_feedback_dataset(load_compiler_config())


def _query_for_episode(episode_id: str) -> RetrievalQuery:
    record = next(
        record
        for record in _dataset().records
        if record.record_type is CompiledRecordType.SFT
        and record.source_feedback_episode_id == episode_id
    )
    prompt = record.prompt
    return build_retrieval_query(
        query_id=f"retrieval-{episode_id}",
        source_episode_id=episode_id,
        task=prompt.task,
        schema_profile=prompt.schema_profile,
        context_title=prompt.context_title,
        context_scenario_family=prompt.context_scenario_family,
        observable_conditions=prompt.observable_conditions,
        context_policy_ids=prompt.context_policy_ids,
        causal_time_contract=prompt.causal_time_contract,
        current_query=prompt.query_before,
    )


def test_feedback_index_is_deterministic_and_contains_train_sft_only() -> None:
    dataset = _dataset()
    policy = load_retrieval_policy()

    first = build_feedback_index(dataset, policy)
    second = build_feedback_index(dataset, policy)

    assert first == second
    assert first.index_sha256 == (
        "ec678ac8bcc4d33705acd7dd9f7a201b81e4708170e52eec2cb0c5653caff753"
    )
    assert {document.episode_id for document in first.documents} == {
        "feedback-qd-01-correction-draft-v2",
        "feedback-qd-02-correction-draft-v2",
        "feedback-qd-10-correction-draft-v2",
    }
    assert all(document.split is DatasetSplit.TRAIN for document in first.documents)
    held_out_ids = {
        record.source_feedback_episode_id
        for record in dataset.records
        if record.record_type is CompiledRecordType.SFT
        and record.split in {DatasetSplit.VALIDATION, DatasetSplit.TEST}
    }
    assert held_out_ids.isdisjoint(document.episode_id for document in first.documents)


def test_operational_index_uses_only_train_projection_records() -> None:
    artifact = load_split_training_artifact(
        Path("data/model_inputs/pilot-operational-v1/train/artifact.json")
    )
    policy = load_retrieval_policy()

    first = build_feedback_index_from_train_artifact(artifact, policy)
    second = build_feedback_index_from_train_artifact(artifact, policy)

    assert first == second
    assert first.schema_version == 2
    assert first.dataset_id == artifact.artifact_id
    assert first.dataset_records_sha256 == artifact.records_sha256
    assert len(first.documents) == 3
    assert all(document.split is DatasetSplit.TRAIN for document in first.documents)
    serialized = json.dumps(feedback_index_payload(first), sort_keys=True)
    assert "operational_critique" in serialized
    assert "labeled interval" not in serialized
    assert "expected_behavior" not in serialized
    assert feedback_index_from_payload(feedback_index_payload(first)) == first


def test_index_document_rejects_intentionally_contaminated_split() -> None:
    index = build_feedback_index(_dataset(), load_retrieval_policy())

    with pytest.raises(ValueError, match="must be train split"):
        replace(index.documents[0], split=DatasetSplit.TEST)


def test_index_rejects_intentionally_duplicated_episode() -> None:
    index = build_feedback_index(_dataset(), load_retrieval_policy())
    duplicated = (index.documents[0], index.documents[0])

    with pytest.raises(ValueError, match="episode IDs must be unique"):
        FeedbackIndex(
            schema_version=index.schema_version,
            index_id=index.index_id,
            index_version=index.index_version,
            index_sha256=index.index_sha256,
            policy_id=index.policy_id,
            policy_version=index.policy_version,
            policy_config_sha256=index.policy_config_sha256,
            scorer_id=index.scorer_id,
            corpus_split=index.corpus_split,
            dataset_id=index.dataset_id,
            dataset_version=index.dataset_version,
            dataset_records_sha256=index.dataset_records_sha256,
            documents=duplicated,
        )


def test_retrieval_excludes_current_episode_and_records_stable_scores() -> None:
    policy = load_retrieval_policy()
    index = build_feedback_index(_dataset(), policy)
    current = "feedback-qd-01-correction-draft-v2"
    query = _query_for_episode(current)

    first = retrieve_feedback(index, query, policy)
    second = retrieve_feedback(index, query, policy)

    assert first == second
    assert first.excluded_episode_ids == (current,)
    assert len(first.hits) == 2
    assert [hit.rank for hit in first.hits] == [1, 2]
    assert all(hit.document.episode_id != current for hit in first.hits)
    observed_order = [(-hit.score, hit.document.episode_id) for hit in first.hits]
    assert observed_order == sorted(
        (-hit.score, hit.document.episode_id) for hit in first.hits
    )
    assert all(hit.score > 0.0 for hit in first.hits)


def test_held_out_query_retrieves_only_train_feedback_not_its_own_critique() -> None:
    policy = load_retrieval_policy()
    index = build_feedback_index(_dataset(), policy)
    held_out = "feedback-qd-05-correction-draft-v2"

    trace = retrieve_feedback(index, _query_for_episode(held_out), policy)

    assert trace.excluded_episode_ids == (held_out,)
    assert all(hit.document.split is DatasetSplit.TRAIN for hit in trace.hits)
    assert all(hit.document.episode_id != held_out for hit in trace.hits)


def test_index_and_trace_payloads_omit_private_compiler_and_label_fields() -> None:
    policy = load_retrieval_policy()
    index = build_feedback_index(_dataset(), policy)
    trace = retrieve_feedback(
        index,
        _query_for_episode("feedback-qd-07-correction-draft-v2"),
        policy,
    )
    serialized = json.dumps(
        {
            "index": feedback_index_payload(index),
            "trace": retrieval_trace_payload(trace),
        },
        sort_keys=True,
    )

    for forbidden in (
        "native_evidence",
        "expected_behavior",
        "chosen",
        "rejected",
        "hidden_labels",
        "anomaly_interval_id",
        "defective_artifact_id",
        "reviewer_id",
    ):
        assert forbidden not in serialized


def test_index_and_trace_round_trip_through_strict_schemas() -> None:
    policy = load_retrieval_policy()
    index = build_feedback_index(_dataset(), policy)
    trace = retrieve_feedback(
        index,
        _query_for_episode("feedback-qd-07-correction-draft-v2"),
        policy,
    )

    assert feedback_index_from_payload(feedback_index_payload(index)) == index
    assert retrieval_trace_from_payload(retrieval_trace_payload(trace)) == trace
    assert feedback_index_json_bytes(index).endswith(b"\n")


def test_index_loader_rejects_hash_inconsistent_payload() -> None:
    index = build_feedback_index(_dataset(), load_retrieval_policy())
    payload = feedback_index_payload(index)
    payload["dataset_id"] = "contaminated-dataset"

    with pytest.raises(RetrievalSerializationError, match="SHA-256 is inconsistent"):
        feedback_index_from_payload(payload)


def test_index_loader_rejects_inconsistent_document_text_hash() -> None:
    index = build_feedback_index(_dataset(), load_retrieval_policy())
    payload = feedback_index_payload(index)
    documents = payload["documents"]
    assert isinstance(documents, list)
    first = documents[0]
    assert isinstance(first, dict)
    first["source_query"] = "IoTTelemetry | take 99"

    with pytest.raises(
        RetrievalSerializationError, match="retrieval_text_sha256 is inconsistent"
    ):
        feedback_index_from_payload(payload)
