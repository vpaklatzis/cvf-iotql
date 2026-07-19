"""Fail-closed validation for the detached Issue 016 v5 approval."""

from __future__ import annotations

import hashlib
import json
import subprocess
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import cast

APPROVAL_PATH = Path(
    "experiments/preregistration/"
    "pilot-scientific-protocol-candidate-v5-approval-v1.json"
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
STATISTICS_ATTESTATION_PATH = Path(
    "experiments/attestations/issue-016-terminal-gemma-preflight-statistics-v2.json"
)
SOURCE_PROTOCOL_PATH = Path(
    "experiments/preregistration/pilot-scientific-protocol-candidate-v4.json"
)

APPROVAL_FILE_SHA256 = (
    "03ac9323e31b6285a229718863bc3e92c3e2385af338a35a6795327d338febe0"
)
PROTOCOL_FILE_SHA256 = (
    "353e3d0bb501e2cad696e06f13bef03b12ea5136738e76e63202f54e2ba7d1c5"
)
PROTOCOL_PAYLOAD_SHA256 = (
    "5353aeb07be4ab11dbad064fcc1b49933dda773a5a78d344fd90241b980f7973"
)
SEMANTIC_DIFF_FILE_SHA256 = (
    "498a116ae8bf141865ba274c52e8a32f60e0434653125c9545a8f409ff644e9b"
)
SEMANTIC_DIFF_PAYLOAD_SHA256 = (
    "457f408c7c26c3b8ea58aa1f5ce3a49ff8084974e34758bd108a95710e9f78ac"
)
REVIEW_REQUEST_FILE_SHA256 = (
    "a50d4f22a84a21435d28a6e386c21c1a827a030bc6b78cc42ded4b9679b8bad1"
)
REVIEW_REQUEST_PAYLOAD_SHA256 = (
    "42eba023faa8f5afa12e821e5c4e48c17c8b2d08fe7a4868e717d514f767e6c6"
)
STATISTICS_ATTESTATION_FILE_SHA256 = (
    "3b45979d5b02dbdfa541e67c62c6184ddf43f0cddc2fd9d1a068fbe58d7a3b24"
)
STATISTICS_ATTESTATION_PAYLOAD_SHA256 = (
    "23896013389989bae7e80738ea3d3c04383a6c5673c8701c3134ac2b568160f9"
)
SOURCE_PROTOCOL_FILE_SHA256 = (
    "992894e88b699f7fb5e6bdcd32bb25e7e5969e572c64355a885f8149632ab035"
)
SOURCE_PROTOCOL_PAYLOAD_SHA256 = (
    "38ae90ea5ca8c13327429f7be97560b6bcf6f5a6b1556672d58eac573fe0cbde"
)
REVIEWED_SOURCE_COMMIT = "64393dc5b2b15f7e9e93aa013b76aaaebce0cd93"
REVIEWED_SOURCE_TREE = "d86a3f2713bff6bc11620d4890ead8d648a9b509"
REVIEWED_AT_UTC = "2026-07-19T02:18:20Z"

_REVIEWER = {
    "reviewer_id": "analyst-vpaklatzis-01",
    "reviewer_role": "SOC Analyst",
}
_PROHIBITED_BEHAVIOR_AWARE_USES = [
    "scientific_checkpoint_selection",
    "early_stopping",
    "hyperparameter_selection",
    "final_test_candidate_selection",
    "reported_seed_selection",
    "preregistered_seed_suppression",
    "final_test_response_repair",
    "final_test_response_replacement",
    "post_hoc_final_test_candidate_substitution",
]
_EXPECTED_PILOT_SCOPE: dict[str, object] = {
    "final_test_principles": ["QD-05"],
    "held_out_cross_principle_pilot": True,
    "held_out_within_principle_transfer": False,
    "scope_limitations": [
        "small_pilot",
        "does_not_establish_broad_cross_principle_generalization",
    ],
    "train_principles": ["QD-01", "QD-02", "QD-10"],
    "validation_principles": ["QD-07", "QD-09"],
}


class PreregistrationApprovalError(ValueError):
    """Raised when the detached approval is stale, incomplete, or uncommitted."""


@dataclass(frozen=True, slots=True)
class PreregistrationApprovalValidation:
    """Validated v5 approval and its effective authorization state."""

    approval_record_id: str
    approval_file_sha256: str
    approval_payload_sha256: str
    reviewer_id: str
    reviewed_at_utc: str
    reviewed_source_commit: str
    reviewed_source_tree: str
    approval_record_committed: bool
    scientific_training_authorized: bool
    final_test_access_authorized: bool
    protected_artifact_opens: tuple[str, ...]


def approval_record_payload_sha256(record: dict[str, object]) -> str:
    """Hash an approval record without its self-referential payload digest."""
    payload = dict(record)
    payload.pop("approval_payload_sha256", None)
    return _sha256(_canonical_json_bytes(payload))


def validate_issue_016_preregistration_approval(
    *,
    approval_path: Path = APPROVAL_PATH,
    require_committed: bool = True,
) -> PreregistrationApprovalValidation:
    """Validate the exact detached approval without protected-split access."""
    data = _read(approval_path, label="preregistration approval")
    if approval_path == APPROVAL_PATH and _sha256(data) != APPROVAL_FILE_SHA256:
        raise PreregistrationApprovalError("approval record file SHA-256 differs")
    record = _object(json.loads(data), label="preregistration approval")
    if record.get("approval_payload_sha256") != approval_record_payload_sha256(record):
        raise PreregistrationApprovalError("approval payload SHA-256 differs")
    _validate_common(record)
    _validate_reviewed_artifacts(record)
    _validate_attestations(record)
    _validate_repository_binding(record)

    committed = False
    if require_committed:
        committed_data = _git_show("HEAD", APPROVAL_PATH)
        if committed_data != data:
            raise PreregistrationApprovalError(
                "approval record is not committed unchanged at HEAD"
            )
        _require_ancestor(REVIEWED_SOURCE_COMMIT, "HEAD")
        if _git_status_porcelain():
            raise PreregistrationApprovalError(
                "worktree must be clean before approval becomes effective"
            )
        committed = True

    authorization = _object(record.get("authorization"), label="authorization")
    return PreregistrationApprovalValidation(
        approval_record_id=_text(record, "approval_record_id"),
        approval_file_sha256=_sha256(data),
        approval_payload_sha256=_text(record, "approval_payload_sha256"),
        reviewer_id="analyst-vpaklatzis-01",
        reviewed_at_utc=REVIEWED_AT_UTC,
        reviewed_source_commit=REVIEWED_SOURCE_COMMIT,
        reviewed_source_tree=REVIEWED_SOURCE_TREE,
        approval_record_committed=committed,
        scientific_training_authorized=(
            committed and authorization["scientific_training_authorized"] is True
        ),
        final_test_access_authorized=False,
        protected_artifact_opens=(),
    )


def _validate_common(record: dict[str, object]) -> None:
    if record.get("schema_version") != 1:
        raise PreregistrationApprovalError("unsupported approval schema")
    if record.get("approval_record_id") != (
        "pilot-scientific-protocol-candidate-v5-approval-v1"
    ):
        raise PreregistrationApprovalError("approval record identity differs")
    if record.get("approval_record_version") != 1:
        raise PreregistrationApprovalError("approval record version differs")
    if record.get("decision") != "approve":
        raise PreregistrationApprovalError("human decision is not approve")
    if record.get("reviewer") != _REVIEWER:
        raise PreregistrationApprovalError("reviewer identity differs")
    if record.get("reviewer_confidence") is not None:
        raise PreregistrationApprovalError("unstated reviewer confidence fabricated")
    if record.get("reviewer_confidence_status") != "not_stated_in_approval":
        raise PreregistrationApprovalError("reviewer confidence status differs")
    timestamp = _text(record, "reviewed_at_utc")
    if timestamp != REVIEWED_AT_UTC:
        raise PreregistrationApprovalError("review timestamp differs")
    try:
        parsed = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    except ValueError as error:
        raise PreregistrationApprovalError("review timestamp is invalid") from error
    if not timestamp.endswith("Z") or parsed.utcoffset() is None:
        raise PreregistrationApprovalError("review timestamp is not UTC")
    if record.get("review_source") != {
        "captured_at_utc": REVIEWED_AT_UTC,
        "kind": "explicit_user_instruction",
    }:
        raise PreregistrationApprovalError("review source differs")


def _validate_reviewed_artifacts(record: dict[str, object]) -> None:
    bindings = _object(record.get("reviewed_artifacts"), label="reviewed artifacts")
    expected = {
        "preregistration_v5": _binding(
            PROTOCOL_PATH,
            file_sha256=PROTOCOL_FILE_SHA256,
            payload_sha256=PROTOCOL_PAYLOAD_SHA256,
        ),
        "semantic_diff_v4_to_v5": _binding(
            SEMANTIC_DIFF_PATH,
            file_sha256=SEMANTIC_DIFF_FILE_SHA256,
            payload_sha256=SEMANTIC_DIFF_PAYLOAD_SHA256,
        ),
        "successor_preflight_statistics_attestation": _binding(
            STATISTICS_ATTESTATION_PATH,
            file_sha256=STATISTICS_ATTESTATION_FILE_SHA256,
            payload_sha256=STATISTICS_ATTESTATION_PAYLOAD_SHA256,
        ),
        "v5_review_request": _binding(
            REVIEW_REQUEST_PATH,
            file_sha256=REVIEW_REQUEST_FILE_SHA256,
            payload_sha256=REVIEW_REQUEST_PAYLOAD_SHA256,
        ),
    }
    if bindings != expected:
        raise PreregistrationApprovalError("reviewed artifact binding differs")
    _validate_bound_payload(
        PROTOCOL_PATH,
        file_sha256=PROTOCOL_FILE_SHA256,
        payload_field="protocol_payload_sha256",
        payload_sha256=PROTOCOL_PAYLOAD_SHA256,
    )
    protocol = _load_object(PROTOCOL_PATH, label="preregistration v5")
    if (
        protocol.get("protocol_id")
        != "cvf-iotql-pilot-scientific-protocol-candidate-v5"
        or protocol.get("protocol_version") != 5
        or protocol.get("scientific_run_authorized") is not False
        or protocol.get("final_test_opened") is not False
    ):
        raise PreregistrationApprovalError("reviewed v5 candidate state differs")
    _validate_bound_payload(
        SEMANTIC_DIFF_PATH,
        file_sha256=SEMANTIC_DIFF_FILE_SHA256,
        payload_field="diff_payload_sha256",
        payload_sha256=SEMANTIC_DIFF_PAYLOAD_SHA256,
    )
    diff = _load_object(SEMANTIC_DIFF_PATH, label="v4-to-v5 semantic diff")
    if diff.get("change_count") != 20:
        raise PreregistrationApprovalError("semantic diff change count differs")
    _validate_bound_payload(
        STATISTICS_ATTESTATION_PATH,
        file_sha256=STATISTICS_ATTESTATION_FILE_SHA256,
        payload_field="attestation_payload_sha256",
        payload_sha256=STATISTICS_ATTESTATION_PAYLOAD_SHA256,
    )
    statistics = _load_object(
        STATISTICS_ATTESTATION_PATH, label="successor statistics attestation"
    )
    custody = _object(statistics.get("custody"), label="statistics custody")
    if (
        custody.get("model_provider_invoked") is not False
        or custody.get("protected_artifact_opens") != []
        or custody.get("final_test_artifact_opened") is not False
    ):
        raise PreregistrationApprovalError("statistics custody differs")
    _validate_bound_payload(
        REVIEW_REQUEST_PATH,
        file_sha256=REVIEW_REQUEST_FILE_SHA256,
        payload_field="request_payload_sha256",
        payload_sha256=REVIEW_REQUEST_PAYLOAD_SHA256,
    )
    request = _load_object(REVIEW_REQUEST_PATH, label="v5 review request")
    requested = _object(
        request.get("requested_attestations"), label="requested attestations"
    )
    if request.get("status") != "pending_human_review" or any(
        value is not None for value in requested.values()
    ):
        raise PreregistrationApprovalError("review request was modified in place")


def _validate_attestations(record: dict[str, object]) -> None:
    authorization = _object(record.get("authorization"), label="authorization")
    if authorization != {
        "approval_effective_only_when_record_is_committed_and_validated": True,
        "final_test_access_authorized": False,
        "final_test_opening_ceremony_required": True,
        "performance_claim_authorized": False,
        "protocol_status": "approved_frozen_scientific_protocol",
        "required_final_test_approver_count": 2,
        "scientific_training_authorized": True,
    }:
        raise PreregistrationApprovalError("approval authorization scope differs")
    if record.get("pilot_scope") != _EXPECTED_PILOT_SCOPE:
        raise PreregistrationApprovalError("approved pilot scope differs")
    attestations = _object(record.get("attestations"), label="attestations")
    if attestations.get("behavior_aware_selector_prohibited_uses") != (
        _PROHIBITED_BEHAVIOR_AWARE_USES
    ):
        raise PreregistrationApprovalError("selector prohibited uses differ")
    required_true = (
        "all_failed_diagnostics_preserved",
        "all_preregistered_seeds_must_be_reported",
        "candidate_diagnostics_are_descriptive_custody_only",
        "candidate_diagnostics_excluded_from_model_and_primary_selector",
        "common_best_of_four_is_not_a_causal_reranking_treatment",
        "frozen_scientific_settings_unchanged_from_v4",
        "no_hidden_label_scoring_during_v5_preparation",
        "no_scientific_training_during_v5_preparation",
        "no_validation_selection_during_v5_preparation",
        "original_provider_outputs_are_immutable",
        "stored_artifacts_reload_and_selection_recompute_exactly",
        "v4_and_historical_preflight_artifacts_preserved_unapproved",
        "valid_abstention_has_selected_candidate_without_selected_query",
        "valid_abstention_is_terminal_valid",
        "valid_executable_query_is_terminal_valid",
    )
    if any(attestations.get(key) is not True for key in required_true):
        raise PreregistrationApprovalError("required approval attestation differs")
    if attestations.get("final_test_opened_during_v5_preparation") is not False:
        raise PreregistrationApprovalError("final-test preparation custody differs")
    if attestations.get("byte_identical_model_regeneration_required") is not False:
        raise PreregistrationApprovalError("model-regeneration scope differs")
    all_failed = _object(
        attestations.get("all_failed_terminal_contract"),
        label="approved all-failed contract",
    )
    if all_failed != {
        "behavioral_credit_eligible": False,
        "run_disposition": "abstain_no_terminal_valid_candidate",
        "selected_candidate_id": None,
        "selected_candidate_number": None,
        "selected_query": None,
        "selected_query_sha256": None,
        "selected_raw_response_sha256": None,
        "selected_terminal_kind": None,
    }:
        raise PreregistrationApprovalError("approved all-failed contract differs")
    generation = _object(
        attestations.get("equal_generation_budget"), label="generation budget"
    )
    if generation != {
        "candidate_count": 4,
        "candidate_seeds": [16001, 16002, 16003, 16004],
        "max_output_tokens": 768,
        "repairs": 0,
        "retries": 0,
        "temperature": 0.2,
        "top_p": 0.95,
    }:
        raise PreregistrationApprovalError("approved generation budget differs")


def _validate_repository_binding(record: dict[str, object]) -> None:
    repository = _object(record.get("reviewed_repository"), label="reviewed repository")
    expected_paths = [
        PROTOCOL_PATH.as_posix(),
        SEMANTIC_DIFF_PATH.as_posix(),
        REVIEW_REQUEST_PATH.as_posix(),
        STATISTICS_ATTESTATION_PATH.as_posix(),
    ]
    if repository != {
        "reviewed_artifact_paths": expected_paths,
        "reviewed_artifacts_commit": REVIEWED_SOURCE_COMMIT,
        "reviewed_artifacts_git_tree": REVIEWED_SOURCE_TREE,
        "worktree_clean_at_review": True,
    }:
        raise PreregistrationApprovalError("reviewed repository binding differs")
    if _git_rev_parse(f"{REVIEWED_SOURCE_COMMIT}^{{tree}}") != REVIEWED_SOURCE_TREE:
        raise PreregistrationApprovalError("reviewed source Git tree differs")
    expected_hashes = {
        PROTOCOL_PATH: PROTOCOL_FILE_SHA256,
        SEMANTIC_DIFF_PATH: SEMANTIC_DIFF_FILE_SHA256,
        REVIEW_REQUEST_PATH: REVIEW_REQUEST_FILE_SHA256,
        STATISTICS_ATTESTATION_PATH: STATISTICS_ATTESTATION_FILE_SHA256,
    }
    for path, expected_sha256 in expected_hashes.items():
        if _sha256(_git_show(REVIEWED_SOURCE_COMMIT, path)) != expected_sha256:
            raise PreregistrationApprovalError(
                f"reviewed source commit artifact differs: {path.as_posix()}"
            )
    historical = _object(
        record.get("historical_protocol_custody"),
        label="historical protocol custody",
    )
    if historical != {
        "preregistration_v4": {
            "approved": False,
            "file_sha256": SOURCE_PROTOCOL_FILE_SHA256,
            "path": SOURCE_PROTOCOL_PATH.as_posix(),
            "payload_sha256": SOURCE_PROTOCOL_PAYLOAD_SHA256,
            "preserved_unchanged": True,
        }
    }:
        raise PreregistrationApprovalError("historical v4 custody differs")
    _validate_bound_payload(
        SOURCE_PROTOCOL_PATH,
        file_sha256=SOURCE_PROTOCOL_FILE_SHA256,
        payload_field="protocol_payload_sha256",
        payload_sha256=SOURCE_PROTOCOL_PAYLOAD_SHA256,
    )


def _binding(
    path: Path,
    *,
    file_sha256: str,
    payload_sha256: str,
) -> dict[str, object]:
    return {
        "file_sha256": file_sha256,
        "path": path.as_posix(),
        "payload_sha256": payload_sha256,
        "preserved_unchanged": True,
    }


def _validate_bound_payload(
    path: Path,
    *,
    file_sha256: str,
    payload_field: str,
    payload_sha256: str,
) -> None:
    data = _read(path, label=path.as_posix())
    if _sha256(data) != file_sha256:
        raise PreregistrationApprovalError(f"bound file SHA-256 differs: {path}")
    payload = _object(json.loads(data), label=path.as_posix())
    if payload.get(payload_field) != payload_sha256:
        raise PreregistrationApprovalError(f"bound payload SHA-256 differs: {path}")


def _load_object(path: Path, *, label: str) -> dict[str, object]:
    return _object(json.loads(_read(path, label=label)), label=label)


def _read(path: Path, *, label: str) -> bytes:
    try:
        return path.read_bytes()
    except OSError as error:
        raise PreregistrationApprovalError(f"cannot read {label}: {error}") from error


def _git_show(revision: str, path: Path) -> bytes:
    repository_path = f"{_git_show_prefix()}{path.as_posix()}"
    result = subprocess.run(
        ["git", "show", f"{revision}:{repository_path}"],
        check=False,
        capture_output=True,
    )
    if result.returncode != 0:
        raise PreregistrationApprovalError(
            f"cannot read {path.as_posix()} from Git revision {revision}"
        )
    return result.stdout


def _git_show_prefix() -> str:
    result = subprocess.run(
        ["git", "rev-parse", "--show-prefix"],
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise PreregistrationApprovalError("cannot resolve Git worktree prefix")
    return result.stdout.strip("\n")


def _git_rev_parse(revision: str) -> str:
    result = subprocess.run(
        ["git", "rev-parse", revision],
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise PreregistrationApprovalError(f"cannot resolve Git revision {revision}")
    return result.stdout.strip()


def _require_ancestor(ancestor: str, descendant: str) -> None:
    result = subprocess.run(
        ["git", "merge-base", "--is-ancestor", ancestor, descendant],
        check=False,
        capture_output=True,
    )
    if result.returncode != 0:
        raise PreregistrationApprovalError(
            "approval commit does not descend from reviewed source commit"
        )


def _git_status_porcelain() -> str:
    result = subprocess.run(
        ["git", "status", "--porcelain=v1", "--untracked-files=all"],
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise PreregistrationApprovalError("cannot inspect Git worktree status")
    return result.stdout.strip()


def _canonical_json_bytes(value: dict[str, object]) -> bytes:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")


def _sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _object(value: object, *, label: str) -> dict[str, object]:
    if not isinstance(value, dict) or any(not isinstance(key, str) for key in value):
        raise PreregistrationApprovalError(f"{label} must be an object")
    return cast(dict[str, object], value)


def _text(value: dict[str, object], key: str) -> str:
    item = value.get(key)
    if not isinstance(item, str) or not item:
        raise PreregistrationApprovalError(f"{key} must be non-empty text")
    return item
