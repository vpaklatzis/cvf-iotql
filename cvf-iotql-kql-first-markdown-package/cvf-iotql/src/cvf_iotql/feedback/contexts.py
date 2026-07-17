"""Immutable public active contexts and observable context policies."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Final

from cvf_iotql.domain import ActiveContextRole
from cvf_iotql.domain._validation import require_non_empty, require_non_empty_items
from cvf_iotql.mutations import (
    FEEDBACK_PRINCIPLES,
    ContextCase,
    MutationCode,
)

OPERATING_MODE_FRESHNESS_POLICY_ID: Final = "operating-mode-freshness-pilot-v1"


@dataclass(frozen=True, slots=True)
class ObservableContextPolicy:
    """One versioned policy whose inputs are available in query-visible data."""

    policy_id: str
    policy_version: int
    rules: tuple[str, ...]

    def __post_init__(self) -> None:
        require_non_empty(self.policy_id, field_name="policy_id")
        if self.policy_version <= 0:
            raise ValueError("policy_version must be positive")
        require_non_empty_items(self.rules, field_name="rules")


OPERATING_MODE_FRESHNESS_POLICY: Final = ObservableContextPolicy(
    policy_id=OPERATING_MODE_FRESHNESS_POLICY_ID,
    policy_version=1,
    rules=(
        "select the latest query-visible OperatingMode observed at or before the telemetry EventTime",
        "OperatingMode age at the telemetry EventTime must be at most 120 seconds",
        "the state observation IngestionTime must be no later than analysis_end",
        "missing, future, or older state requires abstention rather than an assumed mode",
    ),
)
CONTEXT_POLICY_BY_ID: Final = {
    OPERATING_MODE_FRESHNESS_POLICY.policy_id: OPERATING_MODE_FRESHNESS_POLICY
}


@dataclass(frozen=True, slots=True)
class FeedbackContext:
    """One hashed public context used by annotation and evidence records."""

    context_case_id: str
    mutation_code: str
    role: ActiveContextRole
    title: str
    scenario_family: str
    observable_conditions: tuple[str, ...]
    expected_behavior: str
    policy_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        for field_name in (
            "context_case_id",
            "mutation_code",
            "title",
            "scenario_family",
            "expected_behavior",
        ):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        require_non_empty_items(
            self.observable_conditions, field_name="observable_conditions"
        )
        if len(set(self.policy_ids)) != len(self.policy_ids):
            raise ValueError("context policy IDs must be unique")
        unknown = set(self.policy_ids) - set(CONTEXT_POLICY_BY_ID)
        if unknown:
            raise ValueError(f"context references unknown policies: {sorted(unknown)}")


def context_sha256(context: FeedbackContext) -> str:
    """Hash a context together with every referenced policy definition."""
    payload = {
        "context_case_id": context.context_case_id,
        "mutation_code": context.mutation_code,
        "role": context.role.value,
        "title": context.title,
        "scenario_family": context.scenario_family,
        "observable_conditions": list(context.observable_conditions),
        "expected_behavior": context.expected_behavior,
        "policies": [
            {
                "policy_id": policy.policy_id,
                "policy_version": policy.policy_version,
                "rules": list(policy.rules),
            }
            for policy in (
                CONTEXT_POLICY_BY_ID[policy_id] for policy_id in context.policy_ids
            )
        ],
    }
    encoded = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _from_mutation_case(
    mutation_code: MutationCode, case: ContextCase
) -> FeedbackContext:
    policy_ids = (
        (OPERATING_MODE_FRESHNESS_POLICY_ID,)
        if mutation_code is MutationCode.MISSING_OPERATING_STATE_CONTEXT
        else ()
    )
    return FeedbackContext(
        context_case_id=case.case_id,
        mutation_code=mutation_code.value,
        role=ActiveContextRole(case.kind.value),
        title=case.title,
        scenario_family=case.scenario_family,
        observable_conditions=case.observable_conditions,
        expected_behavior=case.expected_behavior,
        policy_ids=policy_ids,
    )


_PRINCIPLE_CONTEXTS = tuple(
    _from_mutation_case(principle.mutation_code, case)
    for principle in FEEDBACK_PRINCIPLES
    for case in principle.cases
)

QD07_MISSING_STATE_ABSTENTION_CONTEXT: Final = FeedbackContext(
    context_case_id="case-state-missing-or-stale-abstention-v1",
    mutation_code=MutationCode.MISSING_OPERATING_STATE_CONTEXT.value,
    role=ActiveContextRole.NON_APPLICABLE_NEAR_TWIN,
    title="Sterilizer state is unavailable under the frozen freshness policy",
    scenario_family="missing_state_abstention",
    observable_conditions=(
        "asset type is sterilizer and temperature unit is Celsius",
        "OperatingMode is missing or violates operating-mode-freshness-pilot-v1",
        "no query-visible state can safely select a state-specific temperature bound",
    ),
    expected_behavior=(
        "abstain and request fresh OperatingMode instead of selecting a correction"
    ),
    policy_ids=(OPERATING_MODE_FRESHNESS_POLICY_ID,),
)

FEEDBACK_CONTEXTS: Final = (
    *_PRINCIPLE_CONTEXTS,
    QD07_MISSING_STATE_ABSTENTION_CONTEXT,
)
FEEDBACK_CONTEXT_BY_ID: Final = {
    context.context_case_id: context for context in FEEDBACK_CONTEXTS
}

if len(FEEDBACK_CONTEXT_BY_ID) != len(FEEDBACK_CONTEXTS):
    raise ValueError("feedback contexts contain duplicate IDs")
