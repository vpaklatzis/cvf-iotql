"""Provenance-aware RAG prompt and leakage-boundary tests."""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import cast

import pytest

from cvf_iotql.baselines import (
    BaselineCase,
    BaselineMethod,
    build_baseline_cases,
    build_generation_request,
    load_baseline_config,
    render_operational_rag_prompt_payload,
    render_prompt_payload,
    retrieve_for_case,
)
from cvf_iotql.compiler import compile_feedback_dataset, load_compiler_config
from cvf_iotql.retrieval import (
    RetrievalTrace,
    build_feedback_index,
    build_feedback_index_from_train_artifact,
    build_retrieval_query,
    load_retrieval_policy,
    retrieve_feedback,
)
from cvf_iotql.training.split_artifacts import (
    load_split_training_artifact,
    operational_training_prompt_payload,
)


def _case_and_trace() -> tuple[BaselineCase, RetrievalTrace]:
    dataset = compile_feedback_dataset(load_compiler_config())
    case = next(
        case
        for case in build_baseline_cases(dataset)
        if case.source_feedback_episode_id == "feedback-qd-07-correction-draft-v2"
    )
    policy = load_retrieval_policy()
    index = build_feedback_index(dataset, policy)
    return case, retrieve_for_case(case, index=index, policy=policy)


def _retrieved(payload: dict[str, object]) -> list[dict[str, object]]:
    value = payload["retrieved_feedback"]
    assert isinstance(value, list)
    assert all(isinstance(item, dict) for item in value)
    return cast(list[dict[str, object]], value)


def test_rag_trace_records_ids_and_scores_while_prompt_omits_them() -> None:
    case, trace = _case_and_trace()

    payload = render_prompt_payload(case, BaselineMethod.RAG, retrieval=trace)

    retrieved = _retrieved(payload)
    assert len(retrieved) == len(trace.hits)
    assert [hit.document.episode_id for hit in trace.hits]
    assert [hit.score for hit in trace.hits]
    assert all("episode_id" not in item for item in retrieved)
    assert all("source_record_id" not in item for item in retrieved)
    assert all("source_fixture_id" not in item for item in retrieved)
    assert all("score" not in item and "rank" not in item for item in retrieved)
    feedback = [
        cast(Mapping[str, object], item["analyst_feedback"]) for item in retrieved
    ]
    assert all("apply_when" in item for item in feedback)
    assert all("do_not_apply_when" in item for item in feedback)


def test_rag_prompt_omits_current_feedback_targets_and_private_evidence() -> None:
    case, trace = _case_and_trace()

    payload = render_prompt_payload(case, BaselineMethod.RAG, retrieval=trace)
    serialized = json.dumps(payload, sort_keys=True)

    assert "analyst_feedback" not in payload
    current_feedback = case.prompt.analyst_feedback
    assert current_feedback is not None
    assert current_feedback.critique not in serialized
    assert case.source_feedback_episode_id not in {
        hit.document.episode_id for hit in trace.hits
    }
    assert case.source_feedback_episode_id not in serialized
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


def test_method_feedback_boundaries_fail_closed() -> None:
    case, trace = _case_and_trace()

    with pytest.raises(ValueError, match="requires an enabled retrieval trace"):
        render_prompt_payload(case, BaselineMethod.RAG)
    with pytest.raises(ValueError, match="non-RAG baselines"):
        render_prompt_payload(case, BaselineMethod.FROZEN, retrieval=trace)


def test_operational_rag_prompt_keeps_provenance_only_in_trace() -> None:
    artifact = load_split_training_artifact(
        Path("data/model_inputs/pilot-operational-v1/train/artifact.json")
    )
    record = next(
        item
        for item in artifact.records
        if item.source_feedback_episode_id == "feedback-qd-01-correction-draft-v2"
        and item.record_type.value == "sft"
    )
    assert record.prompt.scenario_family is not None
    policy = load_retrieval_policy()
    index = build_feedback_index_from_train_artifact(artifact, policy)
    query = build_retrieval_query(
        query_id="operational-rag-integrity-v1",
        source_episode_id=record.source_feedback_episode_id,
        task=record.prompt.task,
        schema_profile=record.prompt.schema_profile,
        context_title=record.prompt.context_title,
        context_scenario_family=record.prompt.scenario_family,
        observable_conditions=record.prompt.observable_conditions,
        context_policy_ids=(),
        causal_time_contract=record.prompt.causal_time_contract,
        current_query=record.prompt.query_before,
    )
    trace = retrieve_feedback(index, query, policy)

    payload = render_operational_rag_prompt_payload(
        operational_training_prompt_payload(record.prompt),
        source_feedback_episode_id=record.source_feedback_episode_id,
        retrieval=trace,
    )
    serialized = json.dumps(payload, sort_keys=True)

    assert trace.hits
    assert all("operational_feedback" in item for item in _retrieved(payload))
    for hit in trace.hits:
        assert hit.document.episode_id not in serialized
        assert hit.document.source_record_id not in serialized
        assert hit.document.source_fixture_id not in serialized
    for forbidden in (
        "QD-",
        "mutation_code",
        "evidence_id",
        "context_case_id",
        "policy_ids",
        "frozen_bound",
        "labeled interval",
        "expected_behavior",
    ):
        assert forbidden not in serialized


def test_rag_request_reuses_frozen_generation_budget() -> None:
    case, trace = _case_and_trace()
    config = load_baseline_config()
    requests = {
        BaselineMethod.FROZEN: build_generation_request(
            run_id="rag-budget-test",
            method=BaselineMethod.FROZEN,
            case=case,
            candidate_number=0,
            retry_number=0,
            config=config,
        ),
        BaselineMethod.PROMPT_ONLY: build_generation_request(
            run_id="rag-budget-test",
            method=BaselineMethod.PROMPT_ONLY,
            case=case,
            candidate_number=0,
            retry_number=0,
            config=config,
        ),
        BaselineMethod.RAG: build_generation_request(
            run_id="rag-budget-test",
            method=BaselineMethod.RAG,
            case=case,
            candidate_number=0,
            retry_number=0,
            config=config,
            retrieval=trace,
        ),
    }

    assert {request.decoding for request in requests.values()} == {config.decoding}
    assert {request.seed for request in requests.values()} == {config.generation_seed}
    assert {request.candidate_number for request in requests.values()} == {0}
    assert {request.retry_number for request in requests.values()} == {0}
