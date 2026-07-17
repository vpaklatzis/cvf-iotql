"""Canonical paired prompt rendering for frozen and prompt-only controls."""

from __future__ import annotations

import json

from cvf_iotql.baselines.config import BaselineGenerationConfig
from cvf_iotql.baselines.models import BaselineCase, BaselineMethod
from cvf_iotql.compiler import PromptFeedback
from cvf_iotql.models import ChatMessage, ChatRole, GenerationRequest

_SYSTEM_MESSAGE = (
    "Refine defensive KQL over synthetic IoT telemetry. Return only one JSON "
    "object matching the supplied output contract. Keep explanations concise "
    "and do not provide hidden chain-of-thought."
)


def render_prompt_payload(
    case: BaselineCase, method: BaselineMethod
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
    return payload


def build_generation_request(
    *,
    run_id: str,
    method: BaselineMethod,
    case: BaselineCase,
    candidate_number: int,
    retry_number: int,
    config: BaselineGenerationConfig,
) -> GenerationRequest:
    """Build a deterministic request under one shared generation policy."""
    user_payload = render_prompt_payload(case, method)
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
