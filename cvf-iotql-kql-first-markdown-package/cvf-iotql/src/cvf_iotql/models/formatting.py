"""Shared model-visible prompt formatting for inference and adaptation."""

from __future__ import annotations

from cvf_iotql.compiler import ModelPrompt, PromptFeedback

MODEL_SYSTEM_MESSAGE = (
    "Refine defensive KQL over synthetic IoT telemetry. Return only one JSON "
    "object matching the supplied output contract. Keep explanations concise "
    "and do not provide hidden chain-of-thought."
)


def model_prompt_payload(
    prompt: ModelPrompt,
    *,
    analyst_feedback: PromptFeedback | None,
) -> dict[str, object]:
    """Project one audited compiler prompt into the public model envelope."""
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
    if analyst_feedback is not None:
        payload["analyst_feedback"] = feedback_payload(analyst_feedback)
    return payload


def feedback_payload(feedback: PromptFeedback) -> dict[str, object]:
    """Return only the reviewed feedback fields approved for model input."""
    return {
        "diagnosis": list(feedback.diagnosis),
        "critique": feedback.critique,
        "apply_when": list(feedback.apply_when),
        "do_not_apply_when": list(feedback.do_not_apply_when),
        "desired_changes": list(feedback.desired_changes),
    }
