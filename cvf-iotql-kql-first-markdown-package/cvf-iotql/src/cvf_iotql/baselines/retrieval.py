"""Adapters between public baseline cases and the feedback retriever."""

from __future__ import annotations

from cvf_iotql.baselines.models import BaselineCase
from cvf_iotql.retrieval import (
    FeedbackIndex,
    RetrievalPolicy,
    RetrievalQuery,
    RetrievalTrace,
    build_retrieval_query,
    retrieve_feedback,
)


def build_case_retrieval_query(case: BaselineCase) -> RetrievalQuery:
    """Project one public case without exposing its current analyst feedback."""
    prompt = case.prompt
    return build_retrieval_query(
        query_id=f"rag-{case.case_id}-v1",
        source_episode_id=case.source_feedback_episode_id,
        task=prompt.task,
        schema_profile=prompt.schema_profile,
        context_title=prompt.context_title,
        context_scenario_family=prompt.context_scenario_family,
        observable_conditions=prompt.observable_conditions,
        context_policy_ids=prompt.context_policy_ids,
        causal_time_contract=prompt.causal_time_contract,
        current_query=prompt.query_before,
    )


def retrieve_for_case(
    case: BaselineCase,
    *,
    index: FeedbackIndex,
    policy: RetrievalPolicy,
) -> RetrievalTrace:
    """Retrieve prior train feedback for one case under the frozen policy."""
    return retrieve_feedback(index, build_case_retrieval_query(case), policy)
