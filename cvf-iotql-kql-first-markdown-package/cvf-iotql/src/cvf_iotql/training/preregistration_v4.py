"""Deterministic Issue 016 terminal-valid preregistration candidate v4."""

from __future__ import annotations

import copy
import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from cvf_iotql.baselines import (
    load_terminal_generation_config,
    load_terminal_reranking_policy,
)
from cvf_iotql.training.preregistration import (
    PreregistrationError,
    validate_preregistration_candidate,
)

SOURCE_PROTOCOL_PATH = Path(
    "experiments/preregistration/pilot-scientific-protocol-candidate-v3.json"
)
PROTOCOL_PATH = Path(
    "experiments/preregistration/pilot-scientific-protocol-candidate-v4.json"
)
SEMANTIC_DIFF_PATH = Path(
    "experiments/preregistration/pilot-scientific-protocol-candidate-v3-to-v4-diff.json"
)
REVIEW_REQUEST_PATH = Path(
    "experiments/preregistration/"
    "pilot-scientific-protocol-candidate-v4-review-request.json"
)
GENERATION_CONFIG_PATH = Path("configs/baselines/pilot-rerank-v2.toml")
LABEL_BLIND_POLICY_PATH = Path(
    "configs/evaluation/candidate-reranking-terminal-valid-label-blind-v2.toml"
)
BEHAVIOR_POLICY_PATH = Path(
    "configs/evaluation/candidate-reranking-terminal-valid-behavior-development-v2.toml"
)
PREFLIGHT_CONFIG_PATH = Path(
    "configs/evaluation/issue_016_gemma_terminal_preflight_v1.json"
)
PREFLIGHT_ATTESTATION_PATH = Path(
    "experiments/attestations/issue-016-terminal-gemma-preflight-v1.json"
)

SOURCE_PROTOCOL_SHA256 = (
    "cf43d4083b99717414c5b61bca0f7c76e17b5c406941aa42c126c54fa6ef009c"
)
SOURCE_DIFF_SHA256 = "db724229d50ce067230c6a8c8533e3168c990c967e39f216ec9feced135624a5"
SOURCE_REVIEW_REQUEST_SHA256 = (
    "d05ca62272a68ec7b34cc9e45c5058cc8aa5f69ec60bcbf5f429404016100840"
)
PREFLIGHT_ATTESTATION_SHA256 = (
    "8f1f9861844351866e6da3db0a93e7a76148a9722a97371853cdf1bedd7b7e03"
)
PREFLIGHT_ATTESTATION_PAYLOAD_SHA256 = (
    "4a015171425666e4ff57d1502e011949c2feecac2014ea3df9f8a94d4021059e"
)

ISSUE_016_SUCCESSOR_SOURCE_PATHS = (
    Path("src/cvf_iotql/baselines/evaluator.py"),
    Path("src/cvf_iotql/baselines/terminal_reranking.py"),
    Path("src/cvf_iotql/models/gemma4.py"),
    Path("src/cvf_iotql/models/parsing.py"),
    Path("src/cvf_iotql/training/issue016_preflight.py"),
    Path("src/cvf_iotql/training/preregistration_v4.py"),
    Path("scripts/run_issue_016_terminal_gemma_preflight.py"),
)


@dataclass(frozen=True, slots=True)
class V4Artifacts:
    """Deterministic v4 protocol, complete diff, and review request bytes."""

    protocol: dict[str, object]
    protocol_bytes: bytes
    protocol_file_sha256: str
    semantic_diff: dict[str, object]
    semantic_diff_bytes: bytes
    semantic_diff_file_sha256: str
    review_request: dict[str, object]
    review_request_bytes: bytes
    review_request_file_sha256: str


@dataclass(frozen=True, slots=True)
class V4Validation:
    """Fail-closed v4 result that records no protected artifact opens."""

    protocol_id: str
    protocol_version: int
    file_sha256: str
    payload_sha256: str
    scientific_run_authorized: bool
    authorization_blockers: tuple[str, ...]
    final_test_opened: bool
    protected_artifacts_opened_by_validator: tuple[str, ...]


def build_v4_artifacts() -> V4Artifacts:
    """Build deterministic v4 bytes from immutable, validated v3."""
    source_bytes = SOURCE_PROTOCOL_PATH.read_bytes()
    if _sha256(source_bytes) != SOURCE_PROTOCOL_SHA256:
        raise PreregistrationError("immutable preregistration v3 hash differs")
    validate_preregistration_candidate(SOURCE_PROTOCOL_PATH)
    source = _object(json.loads(source_bytes), label="preregistration v3")
    attestation = _load_preflight_attestation()
    protocol = _build_protocol(source, attestation=attestation)
    protocol_bytes = _pretty_json_bytes(protocol)
    protocol_file_sha256 = _sha256(protocol_bytes)
    semantic_diff = _build_semantic_diff(
        source,
        protocol,
        protocol_file_sha256=protocol_file_sha256,
    )
    semantic_diff_bytes = _pretty_json_bytes(semantic_diff)
    review_request = _build_review_request(
        protocol,
        protocol_file_sha256=protocol_file_sha256,
        semantic_diff_file_sha256=_sha256(semantic_diff_bytes),
    )
    review_request_bytes = _pretty_json_bytes(review_request)
    return V4Artifacts(
        protocol=protocol,
        protocol_bytes=protocol_bytes,
        protocol_file_sha256=protocol_file_sha256,
        semantic_diff=semantic_diff,
        semantic_diff_bytes=semantic_diff_bytes,
        semantic_diff_file_sha256=_sha256(semantic_diff_bytes),
        review_request=review_request,
        review_request_bytes=review_request_bytes,
        review_request_file_sha256=_sha256(review_request_bytes),
    )


def validate_v4_candidate(path: Path = PROTOCOL_PATH) -> V4Validation:
    """Validate exact v4 semantics without opening validation or final test."""
    expected = build_v4_artifacts()
    try:
        data = path.read_bytes()
    except OSError as error:
        raise PreregistrationError(f"cannot read v4 candidate: {error}") from error
    if data != expected.protocol_bytes:
        raise PreregistrationError("v4 candidate differs from deterministic protocol")
    raw = _object(json.loads(data), label="preregistration v4")
    if (
        raw.get("schema_version") != 4
        or raw.get("protocol_version") != 4
        or raw.get("status") != "preregistration_candidate"
        or raw.get("scientific_run_authorized") is not False
        or raw.get("final_test_opened") is not False
        or raw.get("full_multi_seed_experiment_run") is not False
    ):
        raise PreregistrationError("v4 candidate state differs")
    blockers = _strings(raw.get("authorization_blockers"), label="blockers")
    expected_blocker = (
        "Human approval of the exact terminal-valid preregistration candidate v4 "
        "file and payload SHA-256 values has not been recorded.",
    )
    if blockers != expected_blocker:
        raise PreregistrationError("v4 human-approval blocker differs")
    if raw.get("protocol_payload_sha256") != _payload_sha256(raw):
        raise PreregistrationError("v4 protocol payload SHA-256 differs")
    return V4Validation(
        protocol_id=_text(raw, "protocol_id"),
        protocol_version=_integer(raw, "protocol_version"),
        file_sha256=_sha256(data),
        payload_sha256=_text(raw, "protocol_payload_sha256"),
        scientific_run_authorized=False,
        authorization_blockers=blockers,
        final_test_opened=False,
        protected_artifacts_opened_by_validator=(),
    )


def _build_protocol(
    source: dict[str, object],
    *,
    attestation: dict[str, object],
) -> dict[str, object]:
    generation = load_terminal_generation_config(GENERATION_CONFIG_PATH)
    primary = load_terminal_reranking_policy(LABEL_BLIND_POLICY_PATH)
    behavior = load_terminal_reranking_policy(BEHAVIOR_POLICY_PATH)
    body = copy.deepcopy(source)
    body["schema_version"] = 4
    body["protocol_id"] = "cvf-iotql-pilot-scientific-protocol-candidate-v4"
    body["protocol_version"] = 4
    body["authorization_blockers"] = [
        "Human approval of the exact terminal-valid preregistration candidate v4 "
        "file and payload SHA-256 values has not been recorded."
    ]
    body["scientific_run_authorized"] = False
    body["final_test_opened"] = False
    body["full_multi_seed_experiment_run"] = False
    body["prior_test_results_inspected"] = False
    body["engineering_train_preflight_output_inspected"] = True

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
        "policy_interpretation": {
            "common_inference_policy_across_all_model_methods": True,
            "causal_claim_about_reranking_effect": False,
            "same_generated_candidate_set_for_primary_and_sensitivity": True,
            "primary_result_changed_by_sensitivity_analysis": False,
        },
        "terminal_validity": {
            "policy_id": primary.terminal_validity_policy_id,
            "executable_query": {
                "structured_parse_success": True,
                "output_schema_success": True,
                "abstain": False,
                "query_present": True,
                "static_kql_validation_success": True,
                "native_execution_success": True,
                "terminal_valid": True,
            },
            "structured_abstention": {
                "structured_parse_success": True,
                "output_schema_success": True,
                "abstain": True,
                "abstain_reason_non_empty": True,
                "query_present": False,
                "terminal_valid": True,
            },
            "non_abstention_universally_rewarded": False,
            "query_complexity_compares_query_against_abstention": False,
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
            "query_complexity_scope": primary.query_complexity_scope,
            "mixed_terminal_kind_tie_breaker": (
                primary.mixed_terminal_kind_tie_breaker
            ),
            "query_only_selection_order": list(primary.query_only_selection_order),
            "all_failure_disposition": primary.all_failure_disposition.value,
            "all_failure_selected_candidate_id": None,
            "all_failure_selected_query": None,
            "all_failure_behavioral_credit_eligible": False,
            "all_failed_candidates_retained_diagnostically": True,
            "selector_inputs": {
                "hidden_labels": False,
                "expected_intervals": False,
                "native_result_rows": False,
                "accepted_canonical_queries": False,
                "evaluator_only_tolerances": False,
                "correction_or_spillover_scores": False,
                "test_evidence": False,
            },
        },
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
            "query_only_selection_order": list(behavior.query_only_selection_order),
            "scientific_checkpoint_selection_eligible": False,
            "early_stopping_eligible": False,
            "hyperparameter_selection_eligible": False,
            "final_test_candidate_selection_eligible": False,
            "future_use_requires_new_preregistration": True,
        },
        "execution": {
            "candidate_failures_retained": True,
            "execute_every_parsed_non_abstaining_candidate_once": True,
            "execution_timeout_seconds": generation.execution_timeout_seconds,
            "invalid_or_non_executable_behavioral_credit": 0,
            "native_rows_returned_to_model_or_selector": False,
            "performance_benchmark": False,
            "raw_output_recorded_before_parse_and_execution": True,
        },
        "post_hoc_sensitivity": {
            "strategies": [
                "candidate_1",
                "first_terminal_valid_candidate",
                "selected_label_blind_candidate",
            ],
            "same_generated_candidate_set": True,
            "additional_generation_allowed": False,
            "changes_primary_preregistered_result": False,
            "reported_separately": True,
        },
    }

    model = _object(body.get("model"), label="model")
    stack = _object(attestation.get("model_stack"), label="attested model stack")
    model["actual_preflight_stack"] = {
        "provider_id": stack["provider_id"],
        "model_id": stack["model_id"],
        "model_revision": stack["model_revision"],
        "model_binding_sha256": stack["model_binding_sha256"],
        "tokenizer_id": stack["tokenizer_id"],
        "tokenizer_revision": stack["tokenizer_revision"],
        "tokenizer_binding_sha256": stack["tokenizer_binding_sha256"],
        "chat_template_sha256": stack["chat_template_sha256"],
        "quantization_sha256": stack["quantization_sha256"],
        "framework_sha256": stack["framework_sha256"],
        "thinking_enabled": stack["thinking_enabled"],
    }

    outputs = _object(attestation.get("immutable_outputs"), label="outputs")
    selection = _object(attestation.get("selection"), label="selection")
    verification = _object(attestation.get("verification"), label="verification")
    body["issue_016_engineering_gate"] = {
        "candidate_selection_record_schema_version": 2,
        "engineering_only": True,
        "engineering_provider_preflight_performed": True,
        "scientific_model_generation_performed": False,
        "scientific_training_performed": False,
        "validation_selection_performed": False,
        "final_test_artifact_opened": False,
        "preflight_attestation": {
            "path": PREFLIGHT_ATTESTATION_PATH.as_posix(),
            "file_sha256": PREFLIGHT_ATTESTATION_SHA256,
            "payload_sha256": PREFLIGHT_ATTESTATION_PAYLOAD_SHA256,
            "run_id": attestation["run_id"],
            "source_commit": _object(attestation["source"], label="source")[
                "git_commit"
            ],
            "custody_file_sha256": _object(outputs["custody"], label="custody")[
                "file_sha256"
            ],
            "run_manifest_file_sha256": _object(
                outputs["run_manifest"], label="run manifest"
            )["file_sha256"],
            "terminal_selection_file_sha256": _object(
                outputs["terminal_selection"], label="terminal selection"
            )["file_sha256"],
            "observed_run_disposition": selection["run_disposition"],
            "observed_selected_candidate_id": selection["selected_candidate_id"],
            "behavioral_outcome_evaluated": selection["behavioral_outcome_evaluated"],
            "raw_first_verified": verification["raw_recorded_before_parse"],
            "selection_recomputed_identically": verification[
                "selection_recomputed_identically"
            ],
        },
        "historical_v3": {
            "protocol_file_sha256": SOURCE_PROTOCOL_SHA256,
            "semantic_diff_file_sha256": SOURCE_DIFF_SHA256,
            "review_request_file_sha256": SOURCE_REVIEW_REQUEST_SHA256,
            "preserved_byte_identical": True,
            "approved": False,
            "superseded_for_future_approval": True,
        },
        "source_file_sha256": {
            path.as_posix(): _file_sha256(path)
            for path in ISSUE_016_SUCCESSOR_SOURCE_PATHS
        },
    }

    opening = _object(
        body.get("final_test_opening_procedure"), label="opening procedure"
    )
    opening["preconditions"] = [
        "record detached human approval of this exact v4 file and payload SHA-256",
        "complete all method and seed training from clean committed sources",
        "freeze validation-selected checkpoint hashes before opening final test",
        "verify the v4-bound model, tokenizer, data, code, configuration, and adapter hashes",
        "record raw model output for every method before any final-test execution",
        "verify the attested final-test hash without opening its rows",
    ]
    opening["opening_steps"] = [
        "append a signed first-open record with UTC timestamp and both reviewer identities",
        "mount the final-test artifact read-only into an evaluation-only process",
        "keep training, retrieval indexing, repair, behavior-aware reranking, checkpoint selection, early stopping, and hyperparameter selection disabled",
        "generate four candidates for every frozen method with seeds 16001 through 16004, zero retries, zero repairs, and 768 output tokens per candidate",
        "execute each parsed non-abstaining candidate once and apply only terminal-valid-label-blind-v2",
        "if every candidate fails, record abstain_no_terminal_valid_candidate with no selected candidate or query",
        "record candidate 1, first terminal-valid, and selected-label-blind sensitivity references from the same candidate set",
        "record invalid, parse-failed, and execution-failed outputs with zero behavioral credit",
        "publish all primary and secondary metrics without replacing them with a composite",
    ]
    opening["primary_selector"] = primary.policy_id
    opening["behavior_aware_selector_allowed"] = False
    opening["final_test_candidate_count"] = generation.candidate_count
    opening["final_test_candidate_seeds"] = [16001, 16002, 16003, 16004]
    opening["final_test_provider_retry_count"] = 0
    opening["final_test_syntax_repair_attempts"] = 0
    opening["final_test_max_output_tokens_per_candidate"] = 768

    body["protocol_claim_scope"] = {
        "best_of_four_label_blind_selection_is_common_inference_policy": True,
        "causal_effect_of_reranking_is_primary_or_secondary_claim": False,
        "candidate_sensitivity_is_post_hoc_reporting_only": True,
        "engineering_preflight_is_research_result": False,
        "engineering_preflight_behavioral_correctness_required": False,
    }
    body["protocol_payload_sha256"] = _payload_sha256(body)
    return body


def _build_semantic_diff(
    source: dict[str, object],
    successor: dict[str, object],
    *,
    protocol_file_sha256: str,
) -> dict[str, object]:
    changes = _semantic_changes(source, successor)
    body: dict[str, object] = {
        "schema_version": 1,
        "diff_id": "pilot-scientific-protocol-v3-to-v4-complete-semantic-diff",
        "source": {
            "path": SOURCE_PROTOCOL_PATH.as_posix(),
            "file_sha256": SOURCE_PROTOCOL_SHA256,
            "protocol_version": 3,
        },
        "successor": {
            "path": PROTOCOL_PATH.as_posix(),
            "file_sha256": protocol_file_sha256,
            "payload_sha256": successor["protocol_payload_sha256"],
            "protocol_version": 4,
        },
        "change_count": len(changes),
        "changes": changes,
        "unchanged_contracts": [
            "approved operational projection and prompt-rendering approvals",
            "frozen grouped split membership and train/validation/test hashes",
            "base model and tokenizer revisions",
            "training seeds and adapter configurations",
            "primary and secondary evaluation metrics",
            "invalid-query zero-credit policy",
            "validation checkpoint-selection rule and early stopping",
            "two-person final-test opening requirement",
        ],
        "final_test_artifacts_opened": [],
        "scientific_training_performed": False,
        "scientific_run_authorized": False,
    }
    body["diff_payload_sha256"] = _payload_sha256(body)
    return body


def _build_review_request(
    protocol: dict[str, object],
    *,
    protocol_file_sha256: str,
    semantic_diff_file_sha256: str,
) -> dict[str, object]:
    body: dict[str, object] = {
        "schema_version": 1,
        "review_request_id": "pilot-scientific-protocol-candidate-v4-review-request",
        "review_request_version": 1,
        "status": "pending_human_review",
        "reviewed_artifact": {
            "path": PROTOCOL_PATH.as_posix(),
            "file_sha256": protocol_file_sha256,
            "payload_sha256": protocol["protocol_payload_sha256"],
            "protocol_id": protocol["protocol_id"],
            "protocol_version": protocol["protocol_version"],
        },
        "semantic_diff": {
            "path": SEMANTIC_DIFF_PATH.as_posix(),
            "file_sha256": semantic_diff_file_sha256,
        },
        "preflight_attestation": {
            "path": PREFLIGHT_ATTESTATION_PATH.as_posix(),
            "file_sha256": PREFLIGHT_ATTESTATION_SHA256,
            "payload_sha256": PREFLIGHT_ATTESTATION_PAYLOAD_SHA256,
        },
        "requested_attestations": {
            "terminal_validity_definitions_approved": None,
            "abstention_neutral_selection_approved": None,
            "all_failed_run_level_abstention_approved": None,
            "query_complexity_scope_approved": None,
            "label_blind_selector_custody_approved": None,
            "behavior_aware_selector_prohibitions_approved": None,
            "actual_gemma_stack_and_preflight_custody_approved": None,
            "common_inference_policy_and_no_reranking_causal_claim_approved": None,
            "post_hoc_sensitivity_policy_approved": None,
            "generation_budget_metrics_splits_and_final_test_procedure_approved": None,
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


def _load_preflight_attestation() -> dict[str, object]:
    try:
        data = PREFLIGHT_ATTESTATION_PATH.read_bytes()
    except OSError as error:
        raise PreregistrationError(
            f"cannot read preflight attestation: {error}"
        ) from error
    if _sha256(data) != PREFLIGHT_ATTESTATION_SHA256:
        raise PreregistrationError("preflight attestation file SHA-256 differs")
    raw = _object(json.loads(data), label="preflight attestation")
    if _payload_sha256(raw) != PREFLIGHT_ATTESTATION_PAYLOAD_SHA256:
        raise PreregistrationError("preflight attestation payload SHA-256 differs")
    classification = _object(raw.get("classification"), label="classification")
    verification = _object(raw.get("verification"), label="verification")
    native = _object(raw.get("native_fixture"), label="native fixture")
    if (
        classification.get("engineering_only") is not True
        or classification.get("scientific_comparison_eligible") is not False
        or classification.get("warm_start_eligible") is not False
        or classification.get("research_result") is not False
        or verification.get("raw_recorded_before_parse") is not True
        or verification.get("raw_recorded_before_execution") is not True
        or verification.get("selection_recomputed_identically") is not True
        or verification.get("behavioral_scoring_used") is not False
        or verification.get("validation_artifact_loaded") is not False
        or verification.get("final_test_artifact_loaded") is not False
        or native.get("hidden_label_artifact_loaded") is not False
        or native.get("final_test_artifact_loaded") is not False
    ):
        raise PreregistrationError("preflight attestation custody differs")
    return raw


def _semantic_changes(
    before: object,
    after: object,
    *,
    path: str = "$",
) -> list[dict[str, object]]:
    if isinstance(before, dict) and isinstance(after, dict):
        changes: list[dict[str, object]] = []
        keys = sorted(set(before) | set(after))
        for key in keys:
            child = f"{path}.{key}"
            if key not in before:
                changes.append(
                    {
                        "path": child,
                        "change": "added",
                        "before": {"state": "absent"},
                        "after": after[key],
                    }
                )
            elif key not in after:
                changes.append(
                    {
                        "path": child,
                        "change": "removed",
                        "before": before[key],
                        "after": {"state": "absent"},
                    }
                )
            else:
                changes.extend(_semantic_changes(before[key], after[key], path=child))
        return changes
    if before == after:
        return []
    return [{"path": path, "change": "modified", "before": before, "after": after}]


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
    try:
        return _sha256(path.read_bytes())
    except OSError as error:
        raise PreregistrationError(
            f"cannot read bound source {path}: {error}"
        ) from error


def _sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _object(value: object, *, label: str) -> dict[str, object]:
    if not isinstance(value, dict) or any(not isinstance(key, str) for key in value):
        raise PreregistrationError(f"{label} must be an object")
    return cast(dict[str, object], value)


def _text(value: dict[str, object], key: str) -> str:
    item = value.get(key)
    if not isinstance(item, str) or not item:
        raise PreregistrationError(f"{key} must be non-empty text")
    return item


def _integer(value: dict[str, object], key: str) -> int:
    item = value.get(key)
    if isinstance(item, bool) or not isinstance(item, int):
        raise PreregistrationError(f"{key} must be an integer")
    return item


def _strings(value: object, *, label: str) -> tuple[str, ...]:
    if not isinstance(value, list) or any(
        not isinstance(item, str) or not item for item in value
    ):
        raise PreregistrationError(f"{label} must contain text")
    return tuple(cast(list[str], value))
