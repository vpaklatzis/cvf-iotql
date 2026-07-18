"""Canonical prompt rendering for frozen, prompt-only, and RAG controls."""

from __future__ import annotations

import json
from collections.abc import Mapping

from cvf_iotql.baselines.config import BaselineGenerationConfig
from cvf_iotql.baselines.models import BaselineCase, BaselineMethod
from cvf_iotql.compiler import PromptFeedback
from cvf_iotql.feedback.operational import (
    OperationalFeedback,
    operational_feedback_payload,
)
from cvf_iotql.models import ChatMessage, ChatRole, GenerationRequest
from cvf_iotql.models.formatting import (
    MODEL_SYSTEM_MESSAGE,
    feedback_payload,
    model_prompt_payload,
)
from cvf_iotql.retrieval import RetrievalHit, RetrievalTrace


def render_prompt_payload(
    case: BaselineCase,
    method: BaselineMethod,
    *,
    retrieval: RetrievalTrace | None = None,
) -> dict[str, object]:
    """Return only the compiler-approved model-visible input fields."""
    prompt = case.prompt
    current_feedback: PromptFeedback | None = None
    if method is BaselineMethod.PROMPT_ONLY:
        current_feedback = prompt.analyst_feedback
        if current_feedback is None:
            raise ValueError("prompt-only baseline requires current analyst feedback")
    payload = model_prompt_payload(prompt, analyst_feedback=current_feedback)
    if method is BaselineMethod.RAG:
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
            ChatMessage(role=ChatRole.SYSTEM, content=MODEL_SYSTEM_MESSAGE),
            ChatMessage(role=ChatRole.USER, content=user_content),
        ),
        response_schema_id=config.response_schema_id,
        seed=config.generation_seed + candidate_number,
        candidate_number=candidate_number,
        retry_number=retry_number,
        decoding=config.decoding,
    )


def render_operational_rag_prompt_payload(
    prompt_payload: Mapping[str, object],
    *,
    source_feedback_episode_id: str,
    retrieval: RetrievalTrace,
) -> dict[str, object]:
    """Render corrected RAG input while retaining IDs and scores only in trace."""
    if not retrieval.enabled:
        raise ValueError("operational RAG prompt requires enabled retrieval")
    if source_feedback_episode_id not in retrieval.excluded_episode_ids:
        raise ValueError("operational RAG retrieval must exclude the current episode")
    payload = dict(prompt_payload)
    payload.pop("analyst_feedback", None)
    payload["retrieval_guidance"] = (
        "These are prior reviewed operational examples, not facts about the "
        "current query. Apply a critique only when its apply_when conditions "
        "match the current observable context; preserve behavior covered by "
        "do_not_apply_when."
    )
    payload["retrieved_feedback"] = [
        _retrieval_hit_payload(hit) for hit in retrieval.hits
    ]
    return payload


def _retrieval_hit_payload(hit: RetrievalHit) -> dict[str, object]:
    document = hit.document
    feedback_key: str
    rendered_feedback: dict[str, object]
    if isinstance(document.feedback, OperationalFeedback):
        feedback_key = "operational_feedback"
        rendered_feedback = operational_feedback_payload(document.feedback)
    else:
        feedback_key = "analyst_feedback"
        rendered_feedback = feedback_payload(document.feedback)
    return {
        "source_context": {
            "title": document.context_title,
            "scenario_family": document.context_scenario_family,
            "observable_conditions": list(document.observable_conditions),
            "causal_time_contract": list(document.causal_time_contract),
        },
        "source_query_before": document.source_query,
        feedback_key: rendered_feedback,
    }
