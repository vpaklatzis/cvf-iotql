"""Canonical prompt rendering for frozen, prompt-only, and RAG controls."""

from __future__ import annotations

import json

from cvf_iotql.baselines.config import BaselineGenerationConfig
from cvf_iotql.baselines.models import BaselineCase, BaselineMethod
from cvf_iotql.compiler import PromptFeedback
from cvf_iotql.models import ChatMessage, ChatRole, GenerationRequest
from cvf_iotql.retrieval import RetrievalHit, RetrievalTrace

_SYSTEM_MESSAGE = (
    "Refine defensive KQL over synthetic IoT telemetry. Return only one JSON "
    "object matching the supplied output contract. Keep explanations concise "
    "and do not provide hidden chain-of-thought."
)


def render_prompt_payload(
    case: BaselineCase,
    method: BaselineMethod,
    *,
    retrieval: RetrievalTrace | None = None,
) -> dict[str, object]:
    """Return only the compiler-approved model-visible input fields."""
    prompt = case.prompt
    payload: dict[str, object] = {
        "task": prompt.task,
        "schema": prompt.schema_profile,
        "operational_context": {
            "title": prompt.context_title,
            "scenario_family": prompt.context_scenario_family,
            "observable_conditions": list(prompt.observable_conditions),
            "policy_ids": list(prompt.context_policy_ids),
        },
        "query_parameters": {
            "causal_time_contract": list(prompt.causal_time_contract),
        },
        "query_before": prompt.query_before,
        "execution_summary": None,
        "output_contract": {
            "revised_query": "string|null",
            "change_summary": ["string"],
            "applicability_rationale": "string",
            "abstain": "boolean",
            "abstain_reason": "string|null",
        },
    }
    if method is BaselineMethod.PROMPT_ONLY:
        feedback = prompt.analyst_feedback
        if feedback is None:
            raise ValueError("prompt-only baseline requires current analyst feedback")
        payload["analyst_feedback"] = _feedback_payload(feedback)
    elif method is BaselineMethod.RAG:
        if retrieval is None or not retrieval.enabled:
            raise ValueError("RAG baseline requires an enabled retrieval trace")
        if case.source_feedback_episode_id not in retrieval.excluded_episode_ids:
            raise ValueError("RAG retrieval must exclude the current feedback episode")
        payload["retrieval_guidance"] = (
            "These are prior reviewed examples, not facts about the current query. "
            "Apply a critique only when its apply_when conditions match the current "
            "observable context; preserve behavior covered by do_not_apply_when."
        )
        payload["retrieved_feedback"] = [
            _retrieval_hit_payload(hit) for hit in retrieval.hits
        ]
    elif retrieval is not None and retrieval.enabled:
        raise ValueError("non-RAG baselines cannot receive retrieved feedback")
    return payload


def build_generation_request(
    *,
    run_id: str,
    method: BaselineMethod,
    case: BaselineCase,
    candidate_number: int,
    retry_number: int,
    config: BaselineGenerationConfig,
    retrieval: RetrievalTrace | None = None,
) -> GenerationRequest:
    """Build a deterministic request under one shared generation policy."""
    user_payload = render_prompt_payload(case, method, retrieval=retrieval)
    user_content = json.dumps(
        user_payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return GenerationRequest(
        request_id=(
            f"{run_id}:{method.value}:{case.case_id}:"
            f"c{candidate_number}:r{retry_number}"
        ),
        messages=(
            ChatMessage(role=ChatRole.SYSTEM, content=_SYSTEM_MESSAGE),
            ChatMessage(role=ChatRole.USER, content=user_content),
        ),
        response_schema_id=config.response_schema_id,
        seed=config.generation_seed + candidate_number,
        candidate_number=candidate_number,
        retry_number=retry_number,
        decoding=config.decoding,
    )


def _feedback_payload(feedback: PromptFeedback) -> dict[str, object]:
    return {
        "diagnosis": list(feedback.diagnosis),
        "critique": feedback.critique,
        "apply_when": list(feedback.apply_when),
        "do_not_apply_when": list(feedback.do_not_apply_when),
        "desired_changes": list(feedback.desired_changes),
    }


def _retrieval_hit_payload(hit: RetrievalHit) -> dict[str, object]:
    document = hit.document
    return {
        "rank": hit.rank,
        "score": hit.score,
        "episode_id": document.episode_id,
        "source_record_id": document.source_record_id,
        "source_fixture_id": document.source_fixture_id,
        "source_context": {
            "title": document.context_title,
            "scenario_family": document.context_scenario_family,
            "observable_conditions": list(document.observable_conditions),
            "policy_ids": list(document.context_policy_ids),
            "causal_time_contract": list(document.causal_time_contract),
        },
        "source_query_before": document.source_query,
        "analyst_feedback": _feedback_payload(document.feedback),
    }
