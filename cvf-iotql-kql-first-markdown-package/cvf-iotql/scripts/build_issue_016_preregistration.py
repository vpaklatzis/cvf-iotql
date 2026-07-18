"""Build or verify the post-Issue-016 scientific preregistration candidate."""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import cast

from cvf_iotql.baselines.config import load_baseline_config
from cvf_iotql.baselines.reranking import load_candidate_reranking_policy
from cvf_iotql.training.review_approvals import (
    PROJECTION_APPROVAL_PATH,
    PROMPT_APPROVAL_PATH,
    approval_record_payload_sha256,
    validate_issue_015_human_review_approvals,
)

SOURCE_PROTOCOL_PATH = Path(
    "experiments/preregistration/pilot-scientific-protocol-candidate-v2.json"
)
PROTOCOL_PATH = Path(
    "experiments/preregistration/pilot-scientific-protocol-candidate-v3.json"
)
SEMANTIC_DIFF_PATH = Path(
    "experiments/preregistration/pilot-scientific-protocol-candidate-v2-to-v3-diff.json"
)
REVIEW_REQUEST_PATH = Path(
    "experiments/preregistration/"
    "pilot-scientific-protocol-candidate-v3-review-request.json"
)
GENERATION_CONFIG_PATH = Path("configs/baselines/pilot-rerank-v1.toml")
LABEL_BLIND_POLICY_PATH = Path(
    "configs/evaluation/candidate-reranking-label-blind-v1.toml"
)
BEHAVIOR_POLICY_PATH = Path(
    "configs/evaluation/candidate-reranking-behavior-aware-v1.toml"
)
SOURCE_PROTOCOL_SHA256 = (
    "5ffadbf1e42eac4fc1d542ac8dcd3377c71183f1d7dcb64211485df1fbefb613"
)
ISSUE_016_SOURCE_PATHS = (
    Path("src/cvf_iotql/baselines/config.py"),
    Path("src/cvf_iotql/baselines/evaluator.py"),
    Path("src/cvf_iotql/baselines/reranking.py"),
    Path("src/cvf_iotql/baselines/runner.py"),
    Path("src/cvf_iotql/training/preregistration.py"),
)


def main(argv: Sequence[str] | None = None) -> int:
    """Write new immutable artifacts or verify exact deterministic bytes."""
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    arguments = parser.parse_args(argv)

    source_bytes = SOURCE_PROTOCOL_PATH.read_bytes()
    if _sha256(source_bytes) != SOURCE_PROTOCOL_SHA256:
        raise RuntimeError("immutable preregistration v2 hash differs")
    source = _object(json.loads(source_bytes), label="preregistration v2")
    protocol = _build_protocol(source)
    protocol_bytes = _pretty_json_bytes(protocol)
    protocol_file_sha256 = _sha256(protocol_bytes)
    semantic_diff = _build_semantic_diff(
        protocol=protocol,
        protocol_file_sha256=protocol_file_sha256,
    )
    review_request = _build_review_request(
        protocol=protocol,
        protocol_file_sha256=protocol_file_sha256,
    )
    outputs = (
        (PROTOCOL_PATH, protocol_bytes),
        (SEMANTIC_DIFF_PATH, _pretty_json_bytes(semantic_diff)),
        (REVIEW_REQUEST_PATH, _pretty_json_bytes(review_request)),
    )
    for path, data in outputs:
        _materialize_or_check(path, data, write=arguments.write)

    print(
        json.dumps(
            {
                "artifact_sha256": {
                    path.as_posix(): _sha256(data) for path, data in outputs
                },
                "authorization_blockers": protocol["authorization_blockers"],
                "candidate_count": 4,
                "final_test_artifacts_opened": [],
                "model_generation_performed": False,
                "model_training_performed": False,
                "primary_selector": "validity-first-label-blind-v1",
                "scientific_run_authorized": False,
                "status": "written" if arguments.write else "verified",
            },
            sort_keys=True,
        )
    )
    return 0


def _build_protocol(source: dict[str, object]) -> dict[str, object]:
    approvals = validate_issue_015_human_review_approvals()
    projection_record = _object(
        json.loads(PROJECTION_APPROVAL_PATH.read_bytes()),
        label="projection approval",
    )
    prompt_record = _object(
        json.loads(PROMPT_APPROVAL_PATH.read_bytes()), label="prompt approval"
    )
    generation = load_baseline_config(GENERATION_CONFIG_PATH)
    primary = load_candidate_reranking_policy(LABEL_BLIND_POLICY_PATH)
    behavior = load_candidate_reranking_policy(BEHAVIOR_POLICY_PATH)

    body = copy.deepcopy(source)
    body["schema_version"] = 3
    body["protocol_id"] = "cvf-iotql-pilot-scientific-protocol-candidate-v3"
    body["protocol_version"] = 3
    body["authorization_blockers"] = [
        "Human approval of the exact post-Issue-016 preregistration candidate "
        "SHA-256 has not been recorded."
    ]
    body["scientific_run_authorized"] = False
    body["final_test_opened"] = False
    body["full_multi_seed_experiment_run"] = False

    feedback = _object(body.get("feedback_separation"), label="feedback separation")
    feedback["operational_projection_human_approved"] = True
    feedback["operational_projection_approval_record"] = (
        PROJECTION_APPROVAL_PATH.as_posix()
    )
    feedback["projection_review_human_approved"] = True
    feedback["projection_review_approval_record"] = PROJECTION_APPROVAL_PATH.as_posix()
    feedback["projection_review_approval_file_sha256"] = (
        approvals.projection_approval_file_sha256
    )
    feedback["projection_review_approval_payload_sha256"] = (
        approval_record_payload_sha256(projection_record)
    )
    feedback["prompt_rendering_human_approved"] = True
    feedback["prompt_rendering_approval_record"] = PROMPT_APPROVAL_PATH.as_posix()
    feedback["prompt_rendering_approval_file_sha256"] = (
        approvals.prompt_approval_file_sha256
    )
    feedback["prompt_rendering_approval_payload_sha256"] = (
        approval_record_payload_sha256(prompt_record)
    )
    feedback["successor_reviewed_at_utc"] = approvals.reviewed_at_utc
    feedback["successor_reviewer_id"] = approvals.reviewer_id

    body["generation"] = {
        "candidate_count": generation.candidate_count,
        "candidate_seeds": [
            generation.generation_seed + number
            for number in range(generation.candidate_count)
        ],
        "config_file_sha256": _file_sha256(GENERATION_CONFIG_PATH),
        "config_path": GENERATION_CONFIG_PATH.as_posix(),
        "config_semantic_sha256": generation.config_sha256,
        "do_sample": generation.do_sample,
        "execution_timeout_seconds": generation.execution_timeout_seconds,
        "max_output_tokens": generation.max_output_tokens,
        "policy_id": generation.policy_id,
        "policy_version": generation.policy_version,
        "provider_retry_count": generation.provider_retry_count,
        "selection_order": list(generation.selection_order),
        "selection_policy_id": generation.selection_policy_id,
        "syntax_repair_attempts": generation.syntax_repair_attempts,
        "temperature": generation.temperature,
        "thinking_enabled": generation.thinking_enabled,
        "top_p": generation.top_p,
    }
    seeds = _object(body.get("seeds"), label="seeds")
    seeds["generation_seed"] = generation.generation_seed
    seeds["generation_candidate_seeds"] = [
        generation.generation_seed + number
        for number in range(generation.candidate_count)
    ]
    body["candidate_selection"] = {
        "behavior_aware_development": {
            "allowed_source_splits": ["train", "validation"],
            "candidate_count": behavior.candidate_count,
            "config_file_sha256": _file_sha256(BEHAVIOR_POLICY_PATH),
            "config_path": BEHAVIOR_POLICY_PATH.as_posix(),
            "config_semantic_sha256": behavior.config_sha256,
            "final_test_eligible": False,
            "final_test_labels_allowed": False,
            "mode": behavior.mode.value,
            "policy_id": behavior.policy_id,
            "policy_version": behavior.policy_version,
            "selection_order": list(behavior.selection_order),
        },
        "execution": {
            "candidate_failures_retained": True,
            "execute_every_parsed_non_abstaining_candidate": True,
            "execution_timeout_seconds": generation.execution_timeout_seconds,
            "invalid_or_non_executable_behavioral_credit": 0,
            "native_rows_returned_to_model_or_selector": False,
            "performance_benchmark": False,
            "raw_output_recorded_before_parse_and_execution": True,
        },
        "primary": {
            "behavior_evidence_used": False,
            "candidate_count": primary.candidate_count,
            "config_file_sha256": _file_sha256(LABEL_BLIND_POLICY_PATH),
            "config_path": LABEL_BLIND_POLICY_PATH.as_posix(),
            "config_semantic_sha256": primary.config_sha256,
            "final_test_labels_used": False,
            "final_test_selector": True,
            "mode": primary.mode.value,
            "native_result_rows_available_to_selector": False,
            "policy_id": primary.policy_id,
            "policy_version": primary.policy_version,
            "selection_order": list(primary.selection_order),
        },
    }
    body["issue_016_engineering_gate"] = {
        "candidate_selection_record_schema_version": 1,
        "engineering_only": True,
        "final_test_artifact_opened": False,
        "scientific_model_generation_performed": False,
        "scientific_training_performed": False,
        "source_file_sha256": {
            path.as_posix(): _file_sha256(path) for path in ISSUE_016_SOURCE_PATHS
        },
    }

    opening = _object(
        body.get("final_test_opening_procedure"), label="opening procedure"
    )
    preconditions = _strings(opening.get("preconditions"), label="preconditions")
    opening["preconditions"] = [
        item for item in preconditions if "record human approval" not in item.lower()
    ] + [
        "validate the detached Issue 015 projection and prompt approvals",
        "record human approval of this exact post-Issue-016 protocol version and SHA-256",
    ]
    opening_steps = _strings(opening.get("opening_steps"), label="opening steps")
    opening["opening_steps"] = [
        (
            "keep training, retrieval indexing, repair, behavior-aware reranking, "
            "and checkpoint selection disabled; use only the frozen label-blind "
            "selector"
            if "keep training, retrieval indexing, repair, reranking" in item
            else item
        )
        for item in opening_steps
    ]
    body["protocol_payload_sha256"] = _payload_sha256(body)
    return body


def _build_semantic_diff(
    *,
    protocol: dict[str, object],
    protocol_file_sha256: str,
) -> dict[str, object]:
    body: dict[str, object] = {
        "schema_version": 1,
        "diff_id": "pilot-scientific-protocol-v2-to-v3-diff",
        "source": {
            "path": SOURCE_PROTOCOL_PATH.as_posix(),
            "file_sha256": SOURCE_PROTOCOL_SHA256,
            "protocol_version": 2,
        },
        "successor": {
            "path": PROTOCOL_PATH.as_posix(),
            "file_sha256": protocol_file_sha256,
            "payload_sha256": protocol["protocol_payload_sha256"],
            "protocol_version": 3,
        },
        "semantic_changes": [
            {
                "field": "feedback_separation",
                "before": "two successor human approvals pending",
                "after": "exact detached projection and prompt approvals recorded and hash-bound",
            },
            {
                "field": "generation.candidate_count",
                "before": 1,
                "after": 4,
            },
            {
                "field": "generation.sampling",
                "before": "deterministic greedy single candidate",
                "after": "four fixed seeded candidates at temperature 0.2 and top_p 0.95",
            },
            {
                "field": "candidate_selection.primary",
                "before": "single-candidate no-rerank",
                "after": "validity-first label-blind total order",
            },
            {
                "field": "candidate_selection.behavior_aware_development",
                "before": "absent",
                "after": "train/validation-only engineering selector; forbidden on final test",
            },
            {
                "field": "authorization_blockers",
                "before": "Issue 015 projection and prompt approvals",
                "after": "human approval of the exact protocol v3 SHA-256",
            },
        ],
        "unchanged_contracts": [
            "model and tokenizer revisions",
            "training seeds and adapter configurations",
            "frozen grouped split membership and hashes",
            "primary and secondary evaluation metrics",
            "invalid-query zero-credit policy",
            "validation checkpoint-selection rule",
            "final-test two-person opening requirement",
        ],
        "scientific_run_authorized": False,
        "final_test_artifacts_opened": [],
    }
    body["diff_payload_sha256"] = _payload_sha256(body)
    return body


def _build_review_request(
    *,
    protocol: dict[str, object],
    protocol_file_sha256: str,
) -> dict[str, object]:
    body: dict[str, object] = {
        "schema_version": 1,
        "review_request_id": "pilot-scientific-protocol-candidate-v3-review-request",
        "review_request_version": 1,
        "status": "pending_human_review",
        "reviewed_artifact": {
            "path": PROTOCOL_PATH.as_posix(),
            "file_sha256": protocol_file_sha256,
            "payload_sha256": protocol["protocol_payload_sha256"],
            "protocol_id": protocol["protocol_id"],
            "protocol_version": protocol["protocol_version"],
        },
        "requested_attestations": {
            "candidate_count_and_generation_budget_approved": None,
            "label_blind_primary_order_approved": None,
            "train_validation_only_behavior_selector_approved": None,
            "metrics_and_invalid_query_policy_approved": None,
            "split_and_final_test_custody_approved": None,
            "checkpoint_selection_and_early_stopping_approved": None,
            "decision": None,
            "reviewer_id": None,
            "reviewer_role": None,
            "reviewed_at_utc": None,
        },
        "append_policy": {
            "approval_must_be_a_new_detached_versioned_record": True,
            "automation_must_not_fill_human_fields": True,
            "protocol_candidate_must_not_be_modified": True,
            "scientific_training_blocked_until_acceptance": True,
            "final_test_access_not_authorized_by_preregistration_approval": True,
        },
    }
    body["request_payload_sha256"] = _payload_sha256(body)
    return body


def _materialize_or_check(path: Path, data: bytes, *, write: bool) -> None:
    if write:
        if path.exists() and path.read_bytes() != data:
            raise RuntimeError(f"refusing to overwrite immutable artifact: {path}")
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        return
    if not path.exists() or path.read_bytes() != data:
        raise RuntimeError(f"artifact differs from deterministic build: {path}")


def _payload_sha256(value: Mapping[str, object]) -> str:
    body = dict(value)
    for field in (
        "diff_payload_sha256",
        "protocol_payload_sha256",
        "request_payload_sha256",
    ):
        body.pop(field, None)
    return _sha256(_canonical_json_bytes(body))


def _pretty_json_bytes(value: Mapping[str, object]) -> bytes:
    return (
        json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False).encode("utf-8")
        + b"\n"
    )


def _canonical_json_bytes(value: Mapping[str, object]) -> bytes:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")


def _file_sha256(path: Path) -> str:
    return _sha256(path.read_bytes())


def _sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _object(value: object, *, label: str) -> dict[str, object]:
    if not isinstance(value, dict) or any(not isinstance(key, str) for key in value):
        raise RuntimeError(f"{label} must be an object")
    return cast(dict[str, object], value)


def _strings(value: object, *, label: str) -> tuple[str, ...]:
    if not isinstance(value, list) or any(
        not isinstance(item, str) or not item for item in value
    ):
        raise RuntimeError(f"{label} must contain text")
    return tuple(cast(list[str], value))


if __name__ == "__main__":
    raise SystemExit(main())
