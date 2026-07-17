"""Build the deterministic Issue 009 review candidate from the v1 drafts."""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import cast

from cvf_iotql.feedback.catalog import canonical_sha256
from cvf_iotql.feedback.contexts import (
    FEEDBACK_CONTEXT_BY_ID,
    QD07_MISSING_STATE_ABSTENTION_CONTEXT,
    context_sha256,
)
from cvf_iotql.feedback.native_evidence import (
    NativeCaseEvidence,
    load_native_evidence_report,
    native_case_evidence_sha256,
)
from cvf_iotql.mutations import FEEDBACK_PRINCIPLES, ContextCaseKind

SOURCE_CATALOG = Path("data/annotations/pilot-feedback-drafts-v1.json")
MUTATION_SEED = 7007

CRITIQUE_BY_EPISODE = {
    "feedback-qd-01-correction-draft-v1": (
        "The query drops DeviceId from the existing required device-and-time "
        "grouping, diluting an independently evaluated publisher into a fleet mean."
    ),
    "feedback-qd-02-correction-draft-v1": (
        "The coarse time bin averages the bounded publication burst below the "
        "source threshold, so the labeled interval is not detected within the "
        "frozen temporal tolerance."
    ),
    "feedback-qd-05-correction-draft-v1": (
        "Zero coercion erases missing-observation evidence. An absent expected "
        "sample can support a missingness finding, but does not by itself confirm "
        "communication loss."
    ),
    "feedback-qd-07-correction-draft-v1": (
        "The query ignores a query-visible OperatingMode that satisfies the frozen "
        "freshness policy, so normal high-temperature states are treated like cooling."
    ),
    "feedback-qd-09-correction-draft-v1": (
        "OperatingMode remains query-visible, but the defective query collapses "
        "state-specific temperature thresholds into one global threshold."
    ),
    "feedback-qd-10-correction-draft-v1": (
        "The query attributes device behavior to IngestionTime. EventTime must carry "
        "behavioral attribution while IngestionTime remains the causal availability "
        "cutoff, retaining late-arrival delay and excluding post-cutoff rows."
    ),
    "feedback-qd-07-abstention-draft-v1": (
        "No query-visible OperatingMode satisfies the frozen freshness policy, so a "
        "state-conditioned correction would assume unavailable context."
    ),
}


def main() -> int:
    """Print canonical review-candidate JSON without creating an approval."""
    source = _object(json.loads(SOURCE_CATALOG.read_text(encoding="utf-8")))
    native = load_native_evidence_report()
    principles = {
        principle.mutation_code.value: principle for principle in FEEDBACK_PRINCIPLES
    }
    executions = native.executions_by_id
    revised_episodes: list[Mapping[str, object]] = []

    for item in _array(source["episodes"]):
        episode = _object(item)
        source_id = _text(episode["episode_id"])
        query = _object(episode["query"])
        target = _object(episode["target"])
        mutation_code = _text(query["mutation_code"])
        principle = principles[mutation_code]
        is_abstention = target["kind"] == "abstain"
        code_slug = mutation_code.lower()
        accepted_execution = executions[f"native-{code_slug}-accepted-result-v1"]
        defective_execution = executions[f"native-{code_slug}-defective-result-v1"]

        if is_abstention:
            active_context = QD07_MISSING_STATE_ABSTENTION_CONTEXT
            evidence_ids = (
                "evidence-qd-07-abstention-active-context-v1",
                "evidence-qd-07-abstention-non-applicable-v1",
                "evidence-qd-07-preservation-v1",
            )
            expected_behavior = (
                principle.case(
                    ContextCaseKind.NON_APPLICABLE_NEAR_TWIN
                ).expected_behavior,
                active_context.expected_behavior,
            )
            missing_context = (
                *principle.case(
                    ContextCaseKind.NON_APPLICABLE_NEAR_TWIN
                ).observable_conditions,
                "operating-mode-freshness-pilot-v1 cannot be satisfied from query-visible telemetry",
            )
            abstain_reason = (
                "A query-visible OperatingMode satisfying "
                "operating-mode-freshness-pilot-v1 is required before selecting "
                "a state-specific temperature correction."
            )
            accepted_fixture_id: str | None = None
            accepted_query_sha256: str | None = None
        else:
            active_context = FEEDBACK_CONTEXT_BY_ID[
                principle.case(ContextCaseKind.APPLICABLE).case_id
            ]
            evidence_ids = (
                f"evidence-{code_slug}-active-v1",
                f"evidence-{code_slug}-non-applicable-v1",
                f"evidence-{code_slug}-preservation-v1",
            )
            expected_behavior = (
                principle.case(ContextCaseKind.APPLICABLE).expected_behavior,
                principle.case(
                    ContextCaseKind.MALICIOUS_PRESERVATION
                ).expected_behavior,
            )
            missing_context = ()
            abstain_reason = None
            accepted_fixture_id = accepted_execution.query_artifact_id
            accepted_query_sha256 = accepted_execution.normalized_query_sha256

        contexts: tuple[str, ...] = (
            principle.case(ContextCaseKind.APPLICABLE).case_id,
            principle.case(ContextCaseKind.NON_APPLICABLE_NEAR_TWIN).case_id,
            principle.case(ContextCaseKind.MALICIOUS_PRESERVATION).case_id,
        )
        if is_abstention:
            contexts = (*contexts, active_context.context_case_id)

        revised_episodes.append(
            {
                "schema_version": 2,
                "episode_id": source_id.removesuffix("-v1") + "-v2",
                "episode_version": 2,
                "source_episode_id": source_id,
                "source_episode_sha256": canonical_sha256(episode),
                "principle_id": principle.principle_id,
                "diagnosis": list(_array(episode["diagnosis"])),
                "critique": CRITIQUE_BY_EPISODE[source_id],
                "apply_when": list(principle.apply_when),
                "do_not_apply_when": list(principle.do_not_apply_when),
                "desired_changes": [principle.correction],
                "evidence_references": [
                    {"kind": "mutation", "evidence_id": mutation_code},
                    {
                        "kind": "query_fixture",
                        "evidence_id": principle.source_fixture_id,
                    },
                    *(
                        {"kind": "context_case", "evidence_id": context_id}
                        for context_id in contexts
                    ),
                ],
                "annotation_confidence": episode["annotation_confidence"],
                "status": episode["status"],
                "provenance": dict(_object(episode["provenance"])),
                "query": {
                    "source_fixture_id": principle.source_fixture_id,
                    "normalized_source_sha256": (
                        accepted_execution.normalized_query_sha256
                    ),
                    "mutation_code": mutation_code,
                    "mutation_seed": MUTATION_SEED,
                    "defective_artifact_id": defective_execution.query_artifact_id,
                    "defective_query_sha256": (
                        defective_execution.normalized_query_sha256
                    ),
                    "accepted_fixture_id": accepted_fixture_id,
                    "accepted_query_sha256": accepted_query_sha256,
                },
                "target": {
                    "kind": target["kind"],
                    "expected_behavior": list(expected_behavior),
                    "abstain_reason": abstain_reason,
                    "missing_context": list(missing_context),
                },
                "active_context": {
                    "context_case_id": active_context.context_case_id,
                    "context_sha256": context_sha256(active_context),
                    "role": active_context.role.value,
                },
                "native_execution_evidence": [
                    _evidence_reference(native.evidence_by_id[evidence_id])
                    for evidence_id in evidence_ids
                ],
                "applicable_case_id": contexts[0],
                "non_applicable_case_id": contexts[1],
                "malicious_preservation_case_id": contexts[2],
            }
        )

    candidate = {
        "schema_version": 2,
        "catalog_id": "pilot-feedback-review-candidate-v2",
        "catalog_version": 2,
        "source_catalog_id": _text(source["catalog_id"]),
        "source_catalog_sha256": canonical_sha256(source),
        "policy_id": source["policy_id"],
        "policy_version": source["policy_version"],
        "policy_sha256": source["policy_sha256"],
        "native_evidence_report_id": native.report_id,
        "native_evidence_report_sha256": native.report_sha256,
        "coverage": dict(_object(source["coverage"])),
        "episodes": revised_episodes,
        "analyst_reviews": [],
        "reviews": [],
        "adjudications": [],
    }
    print(json.dumps(candidate, indent=2, ensure_ascii=False))
    return 0


def _evidence_reference(evidence: NativeCaseEvidence) -> Mapping[str, object]:
    return {
        "role": evidence.role.value,
        "context_case_id": evidence.context_case_id,
        "context_sha256": evidence.context_sha256,
        "evidence_id": evidence.evidence_id,
        "evidence_sha256": native_case_evidence_sha256(evidence),
    }


def _object(value: object) -> Mapping[str, object]:
    if not isinstance(value, dict):
        raise ValueError("expected a JSON object")
    return cast(Mapping[str, object], value)


def _array(value: object) -> list[object]:
    if not isinstance(value, list):
        raise ValueError("expected a JSON array")
    return cast(list[object], value)


def _text(value: object) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError("expected a non-empty JSON string")
    return value


if __name__ == "__main__":
    raise SystemExit(main())
