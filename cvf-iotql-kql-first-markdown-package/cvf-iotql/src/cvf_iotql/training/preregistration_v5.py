"""Deterministic Issue 016 protocol-completeness preregistration candidate v5."""

from __future__ import annotations

import copy
import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from cvf_iotql.baselines.selector_custody import (
    DEFAULT_BEHAVIOR_AWARE_SELECTOR_USE_POLICY,
    load_behavior_aware_selector_use_policy,
)
from cvf_iotql.training.issue016_preflight_statistics import (
    STATISTICS_ATTESTATION_PATH,
    validate_preflight_statistics_attestation,
)
from cvf_iotql.training.preregistration import PreregistrationError
from cvf_iotql.training.preregistration_v4 import validate_v4_candidate

SOURCE_PROTOCOL_PATH = Path(
    "experiments/preregistration/pilot-scientific-protocol-candidate-v4.json"
)
PROTOCOL_PATH = Path(
    "experiments/preregistration/pilot-scientific-protocol-candidate-v5.json"
)
SEMANTIC_DIFF_PATH = Path(
    "experiments/preregistration/pilot-scientific-protocol-candidate-v4-to-v5-diff.json"
)
REVIEW_REQUEST_PATH = Path(
    "experiments/preregistration/"
    "pilot-scientific-protocol-candidate-v5-review-request.json"
)
SOURCE_DIFF_PATH = Path(
    "experiments/preregistration/pilot-scientific-protocol-candidate-v3-to-v4-diff.json"
)
SOURCE_REVIEW_REQUEST_PATH = Path(
    "experiments/preregistration/"
    "pilot-scientific-protocol-candidate-v4-review-request.json"
)

SOURCE_PROTOCOL_SHA256 = (
    "992894e88b699f7fb5e6bdcd32bb25e7e5969e572c64355a885f8149632ab035"
)
SOURCE_DIFF_SHA256 = "99f3a45feb3f479624477da56caf06558d68535dd194a1b8fdb523a47a4a0be6"
SOURCE_REVIEW_REQUEST_SHA256 = (
    "0258c0ccaf6e0c8e4476e5a439439c797640d9df0231994c82917dfeec0e32d6"
)
STATISTICS_ATTESTATION_SHA256 = (
    "3b45979d5b02dbdfa541e67c62c6184ddf43f0cddc2fd9d1a068fbe58d7a3b24"
)
STATISTICS_ATTESTATION_PAYLOAD_SHA256 = (
    "23896013389989bae7e80738ea3d3c04383a6c5673c8701c3134ac2b568160f9"
)

V5_SOURCE_PATHS = (
    Path("Makefile"),
    Path("src/cvf_iotql/baselines/__init__.py"),
    Path("src/cvf_iotql/baselines/candidate_diagnostics.py"),
    Path("src/cvf_iotql/baselines/selector_custody.py"),
    Path("src/cvf_iotql/training/issue016_preflight_statistics.py"),
    Path("src/cvf_iotql/training/preregistration_v5.py"),
    Path("scripts/build_issue_016_preflight_statistics.py"),
    Path("scripts/validate_issue_016_preflight_statistics.py"),
    Path("scripts/build_issue_016_preregistration_v5.py"),
    Path("scripts/validate_issue_016_preregistration_v5.py"),
)

_ALL_FAILED_SELECTED_FIELDS = {
    "run_disposition": "abstain_no_terminal_valid_candidate",
    "selected_candidate_id": None,
    "selected_candidate_number": None,
    "selected_terminal_kind": None,
    "selected_raw_response_sha256": None,
    "selected_query": None,
    "selected_query_sha256": None,
    "behavioral_credit_eligible": False,
}

_CANDIDATE_DIAGNOSTIC_FIELDS = (
    "configured_candidate_count",
    "provider_response_count",
    "raw_response_unique_count",
    "parsed_candidate_count",
    "parsed_query_count",
    "parsed_query_unique_count",
    "terminal_valid_candidate_count",
    "terminal_valid_executable_query_count",
    "terminal_valid_abstention_count",
    "invalid_candidate_count",
    "duplicate_raw_response_groups",
    "duplicate_query_groups",
    "candidate_1_identity",
    "first_terminal_valid_identity",
    "primary_selected_candidate_identity",
)


@dataclass(frozen=True, slots=True)
class V5Artifacts:
    """Deterministic v5 protocol, complete diff, and review request bytes."""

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
class V5Validation:
    """Fail-closed v5 result with explicit protected-artifact custody."""

    protocol_id: str
    protocol_version: int
    file_sha256: str
    payload_sha256: str
    scientific_run_authorized: bool
    authorization_blockers: tuple[str, ...]
    final_test_opened: bool
    protected_artifact_opens: tuple[str, ...]
    real_model_replay_performed: bool


def build_v5_artifacts() -> V5Artifacts:
    """Build deterministic v5 bytes from immutable, validated v4."""
    source_data = _read_exact(
        SOURCE_PROTOCOL_PATH,
        expected_sha256=SOURCE_PROTOCOL_SHA256,
        label="preregistration v4",
    )
    _read_exact(
        SOURCE_DIFF_PATH,
        expected_sha256=SOURCE_DIFF_SHA256,
        label="v3-to-v4 semantic diff",
    )
    _read_exact(
        SOURCE_REVIEW_REQUEST_PATH,
        expected_sha256=SOURCE_REVIEW_REQUEST_SHA256,
        label="v4 review request",
    )
    validate_v4_candidate(SOURCE_PROTOCOL_PATH)
    statistics = validate_preflight_statistics_attestation(STATISTICS_ATTESTATION_PATH)
    if (
        statistics.file_sha256 != STATISTICS_ATTESTATION_SHA256
        or statistics.payload_sha256 != STATISTICS_ATTESTATION_PAYLOAD_SHA256
        or statistics.protected_artifact_opens
        or statistics.real_model_replay_performed
        or statistics.final_test_opened
    ):
        raise PreregistrationError("successor statistics attestation differs")
    source = _object(json.loads(source_data), label="preregistration v4")
    protocol = _build_protocol(source)
    _assert_frozen_scientific_contracts(source, protocol)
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
    return V5Artifacts(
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


def validate_v5_candidate(path: Path = PROTOCOL_PATH) -> V5Validation:
    """Validate exact v5 semantics without model or protected-data access."""
    expected = build_v5_artifacts()
    try:
        data = path.read_bytes()
    except OSError as error:
        raise PreregistrationError(f"cannot read v5 candidate: {error}") from error
    if data != expected.protocol_bytes:
        raise PreregistrationError("v5 candidate differs from deterministic protocol")
    raw = _object(json.loads(data), label="preregistration v5")
    if (
        raw.get("schema_version") != 5
        or raw.get("protocol_version") != 5
        or raw.get("status") != "preregistration_candidate"
        or raw.get("scientific_run_authorized") is not False
        or raw.get("final_test_opened") is not False
        or raw.get("full_multi_seed_experiment_run") is not False
    ):
        raise PreregistrationError("v5 candidate state differs")
    blockers = _strings(raw.get("authorization_blockers"), label="blockers")
    expected_blocker = (
        "Human approval of the exact protocol-complete preregistration candidate "
        "v5 file and payload SHA-256 values has not been recorded.",
    )
    if blockers != expected_blocker:
        raise PreregistrationError("v5 human-approval blocker differs")
    if raw.get("protocol_payload_sha256") != _payload_sha256(raw):
        raise PreregistrationError("v5 protocol payload SHA-256 differs")
    selection = _object(raw.get("candidate_selection"), label="candidate selection")
    primary = _object(selection.get("primary"), label="primary selector")
    if (
        _object(primary.get("all_failed_run_contract"), label="all-failed contract")
        != _ALL_FAILED_SELECTED_FIELDS
    ):
        raise PreregistrationError("v5 all-failed null contract differs")
    diagnostics = _object(
        selection.get("candidate_diagnostics"), label="candidate diagnostics"
    )
    if (
        tuple(
            _strings(
                diagnostics.get("required_first_class_fields"),
                label="diagnostic fields",
            )
        )
        != _CANDIDATE_DIAGNOSTIC_FIELDS
        or diagnostics.get("required_in_every_scientific_run_manifest") is not True
        or diagnostics.get("required_in_every_scientific_selection_manifest")
        is not True
        or diagnostics.get("modifies_primary_selector") is not False
    ):
        raise PreregistrationError("v5 candidate-diagnostics contract differs")
    return V5Validation(
        protocol_id=_text(raw, "protocol_id"),
        protocol_version=_integer(raw, "protocol_version"),
        file_sha256=_sha256(data),
        payload_sha256=_text(raw, "protocol_payload_sha256"),
        scientific_run_authorized=False,
        authorization_blockers=blockers,
        final_test_opened=False,
        protected_artifact_opens=(),
        real_model_replay_performed=False,
    )


def _build_protocol(source: dict[str, object]) -> dict[str, object]:
    body = copy.deepcopy(source)
    body["schema_version"] = 5
    body["protocol_id"] = "cvf-iotql-pilot-scientific-protocol-candidate-v5"
    body["protocol_version"] = 5
    body["authorization_blockers"] = [
        "Human approval of the exact protocol-complete preregistration candidate "
        "v5 file and payload SHA-256 values has not been recorded."
    ]
    body["scientific_run_authorized"] = False
    body["final_test_opened"] = False
    body["full_multi_seed_experiment_run"] = False

    selection = _object(body.get("candidate_selection"), label="candidate selection")
    primary = _object(selection.get("primary"), label="primary selector")
    primary["all_failed_run_contract"] = dict(_ALL_FAILED_SELECTED_FIELDS)
    primary["all_failed_preservation_contract"] = {
        "all_configured_candidate_feature_rows": True,
        "all_available_raw_response_references": True,
        "parse_dispositions": True,
        "output_schema_dispositions": True,
        "static_validation_dispositions": True,
        "native_execution_dispositions": True,
        "terminal_kinds": True,
        "deterministic_failed_candidate_diagnostic_order": True,
        "highest_ranked_diagnostic_failure": True,
        "invalid_kql_exposed_as_operational_selection": False,
    }
    primary["valid_abstention_selection_contract"] = {
        "selected_candidate_id_non_null": True,
        "selected_candidate_number_non_null": True,
        "selected_terminal_kind": "valid_abstention",
        "selected_raw_response_sha256_non_null": True,
        "selected_query": None,
        "selected_query_sha256": None,
        "distinct_from_all_failed_run": True,
    }

    behavior = _object(
        selection.get("behavior_aware_development"),
        label="behavior-aware development selector",
    )
    use_policy = load_behavior_aware_selector_use_policy()
    behavior["use_custody_policy"] = {
        "path": DEFAULT_BEHAVIOR_AWARE_SELECTOR_USE_POLICY.as_posix(),
        "file_sha256": _file_sha256(DEFAULT_BEHAVIOR_AWARE_SELECTOR_USE_POLICY),
        "semantic_sha256": use_policy.config_sha256,
        "policy_id": use_policy.policy_id,
        "policy_version": use_policy.policy_version,
    }
    behavior["prohibited_uses"] = [item.value for item in use_policy.prohibited_uses]
    behavior["reported_seed_selection_eligible"] = False
    behavior["preregistered_seed_suppression_eligible"] = False
    behavior["final_test_response_repair_eligible"] = False
    behavior["final_test_response_replacement_eligible"] = False
    behavior["post_hoc_final_test_candidate_substitution_eligible"] = False
    behavior["all_preregistered_seeds_must_be_reported"] = True

    selection["candidate_diagnostics"] = {
        "schema_version": 1,
        "diagnostics_version": 1,
        "required_in_every_scientific_run_manifest": True,
        "required_in_every_scientific_selection_manifest": True,
        "required_first_class_fields": list(_CANDIDATE_DIAGNOSTIC_FIELDS),
        "candidate_row_fields": [
            "candidate_id",
            "candidate_number",
            "generation_seed",
            "request_id",
            "raw_response_sha256",
            "query_sha256",
            "parse_disposition",
            "output_schema_disposition",
            "static_validation_disposition",
            "native_execution_disposition",
            "terminal_kind",
            "terminal_valid",
        ],
        "environment_identity_sha256_required": True,
        "candidate_1_means_candidate_number_zero": True,
        "duplicate_groups_are_descriptive_only": True,
        "hidden_label_input": False,
        "native_result_row_input": False,
        "expected_interval_input": False,
        "behavior_metric_input": False,
        "model_prompt_visible": False,
        "modifies_primary_selector": False,
    }

    body["reproducibility_scope"] = {
        "stored_artifact_replay": {
            "byte_exact_raw_artifact_reload_required": True,
            "byte_exact_run_manifest_reload_required": True,
            "byte_exact_selection_reload_required": True,
            "exact_selection_recomputation_from_stored_artifacts_required": True,
            "provider_seed_arguments_recorded": True,
            "candidate_numbers_recorded": True,
            "request_ids_recorded": True,
            "environment_identity_recorded": True,
            "original_provider_outputs_immutable": True,
            "scientific_evaluation_uses_original_immutable_outputs": True,
        },
        "model_regeneration": {
            "byte_identical_regeneration_required": False,
            "gpu_or_model_regeneration_may_be_nondeterministic": True,
            "regenerated_outputs_may_replace_original_outputs": False,
            "optional_same_seed_real_model_diagnostic_allowed": True,
            "raw_hash_equality_is_approval_criterion": False,
        },
        "deterministic_provider_double_seed_forwarding_tests_required": True,
    }

    gate = _object(body.get("issue_016_engineering_gate"), label="Issue 016 gate")
    attestation = _object(
        json.loads(STATISTICS_ATTESTATION_PATH.read_bytes()),
        label="successor statistics attestation",
    )
    observed = _object(
        attestation.get("candidate_diagnostics"), label="observed diagnostics"
    )
    gate["successor_preflight_statistics_attestation"] = {
        "path": STATISTICS_ATTESTATION_PATH.as_posix(),
        "file_sha256": STATISTICS_ATTESTATION_SHA256,
        "payload_sha256": STATISTICS_ATTESTATION_PAYLOAD_SHA256,
        "candidate_diagnostics_payload_sha256": attestation[
            "candidate_diagnostics_payload_sha256"
        ],
        "configured_candidate_count": observed["configured_candidate_count"],
        "provider_response_count": observed["provider_response_count"],
        "raw_response_unique_count": observed["raw_response_unique_count"],
        "parsed_query_unique_count": observed["parsed_query_unique_count"],
        "terminal_valid_candidate_count": observed["terminal_valid_candidate_count"],
        "duplicate_raw_response_groups": observed["duplicate_raw_response_groups"],
        "duplicate_query_groups": observed["duplicate_query_groups"],
        "derived_from_preserved_artifacts": True,
        "real_model_replay_performed": False,
        "protected_artifact_opens": [],
    }
    gate["v5_successor_source_file_sha256"] = {
        path.as_posix(): _file_sha256(path) for path in V5_SOURCE_PATHS
    }
    body["protocol_payload_sha256"] = _payload_sha256(body)
    return body


def _assert_frozen_scientific_contracts(
    source: Mapping[str, object],
    successor: Mapping[str, object],
) -> None:
    unchanged_top_level = (
        "model",
        "split_custody",
        "feedback_separation",
        "prompt_contracts",
        "training",
        "evaluation",
        "seeds",
        "generation",
        "checkpoint_selection",
        "early_stopping",
        "historical_checkpoint_policy",
        "final_test_opening_procedure",
        "protocol_claim_scope",
        "status",
        "prior_test_results_inspected",
        "engineering_train_preflight_output_inspected",
    )
    for key in unchanged_top_level:
        if source.get(key) != successor.get(key):
            raise PreregistrationError(f"frozen scientific contract changed: {key}")
    before_selection = _object(
        source.get("candidate_selection"), label="source candidate selection"
    )
    after_selection = _object(
        successor.get("candidate_selection"), label="successor candidate selection"
    )
    for key in (
        "terminal_validity",
        "policy_interpretation",
        "execution",
        "post_hoc_sensitivity",
    ):
        if before_selection.get(key) != after_selection.get(key):
            raise PreregistrationError(f"frozen candidate selection changed: {key}")
    before_primary = _object(before_selection.get("primary"), label="source primary")
    after_primary = _object(after_selection.get("primary"), label="successor primary")
    if any(after_primary.get(key) != value for key, value in before_primary.items()):
        raise PreregistrationError(
            "existing label-blind primary selector fields changed"
        )
    before_behavior = _object(
        before_selection.get("behavior_aware_development"),
        label="source behavior selector",
    )
    after_behavior = _object(
        after_selection.get("behavior_aware_development"),
        label="successor behavior selector",
    )
    if any(after_behavior.get(key) != value for key, value in before_behavior.items()):
        raise PreregistrationError("existing behavior-aware selector fields changed")


def _build_semantic_diff(
    source: dict[str, object],
    successor: dict[str, object],
    *,
    protocol_file_sha256: str,
) -> dict[str, object]:
    changes = _semantic_changes(source, successor)
    body: dict[str, object] = {
        "schema_version": 1,
        "diff_id": "pilot-scientific-protocol-v4-to-v5-complete-semantic-diff",
        "source": {
            "path": SOURCE_PROTOCOL_PATH.as_posix(),
            "file_sha256": SOURCE_PROTOCOL_SHA256,
            "protocol_version": 4,
        },
        "successor": {
            "path": PROTOCOL_PATH.as_posix(),
            "file_sha256": protocol_file_sha256,
            "payload_sha256": successor["protocol_payload_sha256"],
            "protocol_version": 5,
        },
        "change_count": len(changes),
        "changes": changes,
        "unchanged_contracts": [
            "model and tokenizer revisions",
            "grouped train validation and test split membership",
            "operational projection and prompt packet contents",
            "train validation and test principles including held-out QD-05",
            "training methods objectives and adapter configurations",
            "primary and secondary metrics",
            "training seeds",
            "candidate seeds 16001 through 16004",
            "candidate count four temperature 0.2 top_p 0.95 and sampling enabled",
            "768-token ceiling zero retries and zero repairs",
            "terminal-validity logic and label-blind selection order",
            "validation checkpoint-selection procedure and early stopping",
            "invalid-query zero-credit policy",
            "two-person final-test opening procedure",
            "common inference policy and no causal claim about reranking",
            "cross-principle generalization interpretation",
        ],
        "final_test_artifacts_opened": [],
        "real_model_replay_performed": False,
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
        "review_request_id": "pilot-scientific-protocol-candidate-v5-review-request",
        "review_request_version": 1,
        "status": "pending_human_review",
        "reviewed_artifact": {
            "path": PROTOCOL_PATH.as_posix(),
            "file_sha256": protocol_file_sha256,
            "payload_sha256": protocol["protocol_payload_sha256"],
            "protocol_id": protocol["protocol_id"],
            "protocol_version": protocol["protocol_version"],
        },
        "source_protocol": {
            "path": SOURCE_PROTOCOL_PATH.as_posix(),
            "file_sha256": SOURCE_PROTOCOL_SHA256,
            "preserved_byte_identical": True,
            "approved": False,
            "superseded_for_future_review": True,
        },
        "semantic_diff": {
            "path": SEMANTIC_DIFF_PATH.as_posix(),
            "file_sha256": semantic_diff_file_sha256,
        },
        "successor_preflight_statistics_attestation": {
            "path": STATISTICS_ATTESTATION_PATH.as_posix(),
            "file_sha256": STATISTICS_ATTESTATION_SHA256,
            "payload_sha256": STATISTICS_ATTESTATION_PAYLOAD_SHA256,
            "real_model_replay_performed": False,
        },
        "requested_attestations": {
            "complete_all_failed_null_contract_approved": None,
            "all_failed_diagnostic_preservation_approved": None,
            "valid_abstention_distinction_approved": None,
            "behavior_aware_selector_prohibited_uses_approved": None,
            "all_preregistered_seeds_reporting_requirement_approved": None,
            "first_class_candidate_diagnostics_approved": None,
            "stored_artifact_reproducibility_scope_approved": None,
            "model_regeneration_nondeterminism_scope_approved": None,
            "successor_preflight_statistics_custody_approved": None,
            "unchanged_scientific_protocol_contracts_approved": None,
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


def _semantic_changes(
    before: object,
    after: object,
    *,
    path: str = "$",
) -> list[dict[str, object]]:
    if isinstance(before, dict) and isinstance(after, dict):
        changes: list[dict[str, object]] = []
        for key in sorted(set(before) | set(after)):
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
        "attestation_payload_sha256",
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


def _read_exact(path: Path, *, expected_sha256: str, label: str) -> bytes:
    try:
        data = path.read_bytes()
    except OSError as error:
        raise PreregistrationError(f"cannot read {label}: {error}") from error
    if _sha256(data) != expected_sha256:
        raise PreregistrationError(f"immutable {label} hash differs")
    return data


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


def _text(value: Mapping[str, object], key: str) -> str:
    item = value.get(key)
    if not isinstance(item, str) or not item:
        raise PreregistrationError(f"{key} must be non-empty text")
    return item


def _integer(value: Mapping[str, object], key: str) -> int:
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
