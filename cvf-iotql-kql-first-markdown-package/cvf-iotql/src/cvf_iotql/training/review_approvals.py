"""Fail-closed validation for detached Issue 015 human-review approvals."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import cast

PROJECTION_APPROVAL_PATH = Path(
    "experiments/reviews/issue-015-operational-projection-review-approval-v1.json"
)
PROMPT_APPROVAL_PATH = Path(
    "experiments/reviews/issue-015-operational-prompt-review-approval-v1.json"
)
PROJECTION_CANDIDATE_PATH = Path(
    "experiments/reviews/issue-015-operational-projection-review-candidate-v2.json"
)
PROMPT_PACKET_PATH = Path(
    "experiments/reviews/issue-015-operational-prompt-review-candidate-v2.json"
)

PROJECTION_CANDIDATE_SHA256 = (
    "641eb558411a0a406bb71e990149ba5d6201e5bafb9f08eba32e7d5279145489"
)
PROMPT_PACKET_SHA256 = (
    "5d8c7dfff3f752c098c6eabfcac64f4de2758b4f555356567c9c8c47bea46feb"
)
PROJECTION_CANDIDATE_PAYLOAD_SHA256 = (
    "1ca5ed9920034de6011d462c16e76694a95f7bf6fb0546fed76e523aa22010c7"
)
PROMPT_PACKET_PAYLOAD_SHA256 = (
    "18c017ed6d072006db5e0db1dcc7508caf564fd1bc2b1d81cf61ae6a410794ea"
)

_REVIEWER = {
    "reviewer_id": "analyst-vpaklatzis-01",
    "reviewer_role": "SOC Analyst",
}
_PROJECTION_ATTESTATIONS: dict[str, object] = {
    "faithful_model_visible_rendering": True,
    "approved_annotation_semantics_preserved": {
        "abstention_requirement": True,
        "apply_when": True,
        "desired_changes": True,
        "diagnosis": True,
        "do_not_apply_when": True,
        "operational_critique": True,
    },
    "model_visible_exclusions_verified": {
        "benchmark_specific_tolerances": True,
        "context_role_labels": True,
        "evaluator_contracts": True,
        "evidence_identifiers": True,
        "fixture_identifiers": True,
        "hidden_label_terminology": True,
        "internal_pilot_policy_identifiers": True,
        "mutation_identifiers": True,
        "split_metadata": True,
    },
}
_PROMPT_ATTESTATIONS: dict[str, object] = {
    "all_nine_selected_train_prompts_approved": True,
    "feedback_conditioned": {
        "faithful_operational_projection_renderings": True,
        "record_count": 6,
    },
    "feedback_free_transfer": {
        "analyst_feedback_omission_is_intentional": True,
        "analyst_feedback_omission_is_not_missing_data": True,
        "analyst_feedback_omission_must_not_be_silently_changed": True,
        "record_count": 3,
    },
    "identical_prompts_have_compatible_targets": True,
    "model_visible_checks": {
        "applicability_roles_absent": True,
        "construction_roles_absent": True,
        "evaluator_roles_absent": True,
        "evidence_identifiers_absent": True,
        "fixture_identifiers_absent": True,
        "mutation_identifiers_absent": True,
        "near_twin_roles_absent": True,
        "operationally_neutral_scenario_descriptions": True,
        "preservation_roles_absent": True,
        "raw_scenario_family_absent": True,
        "split_metadata_absent": True,
    },
    "prompt_coverage_matches_frozen_grouped_split": True,
    "query_text_unchanged": True,
    "same_nine_framework_rows_selected": True,
    "three_exclusions_are_deterministic_and_documented": True,
    "time_semantics_unchanged": {
        "event_time_behavioral_attribution": True,
        "ingestion_time_availability_cutoff": True,
    },
}
_EXPECTED_MEASUREMENT_SCOPE: dict[str, object] = {
    "final_test_principles": ["QD-05"],
    "held_out_cross_principle_generalization": True,
    "held_out_within_principle_transfer": False,
    "train_principles": ["QD-01", "QD-02", "QD-10"],
    "validation_principles": ["QD-07", "QD-09"],
}
_EXPECTED_EXCLUSIONS = [
    {
        "reason": "record_type_not_contextual_pair",
        "record_id": "compiled-sft-1691572ce255a2b90244",
    },
    {
        "reason": "record_type_not_contextual_pair",
        "record_id": "compiled-sft-91f4bd037fc33de2e035",
    },
    {
        "reason": "record_type_not_contextual_pair",
        "record_id": "compiled-sft-c95a5f851b1973eebe83",
    },
]


class HumanReviewApprovalError(ValueError):
    """Raised when a detached approval is stale, incomplete, or over-broad."""


@dataclass(frozen=True, slots=True)
class HumanReviewApprovalValidation:
    """Validated approval identities without scientific authorization."""

    reviewer_id: str
    reviewed_at_utc: str
    projection_approval_record_id: str
    projection_approval_file_sha256: str
    prompt_approval_record_id: str
    prompt_approval_file_sha256: str
    scientific_training_authorized: bool
    final_test_access_authorized: bool
    protected_split_artifacts_opened: tuple[str, ...]


def approval_record_payload_sha256(record: dict[str, object]) -> str:
    """Hash a review record without its self-referential payload digest."""
    payload = dict(record)
    payload.pop("approval_payload_sha256", None)
    return hashlib.sha256(
        json.dumps(
            payload,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")
    ).hexdigest()


def validate_issue_015_human_review_approvals(
    *,
    projection_approval_path: Path = PROJECTION_APPROVAL_PATH,
    prompt_approval_path: Path = PROMPT_APPROVAL_PATH,
) -> HumanReviewApprovalValidation:
    """Validate both detached approvals without opening protected split files."""
    projection_approval = _load_object(
        projection_approval_path, label="projection approval"
    )
    prompt_approval = _load_object(prompt_approval_path, label="prompt approval")
    _validate_payload_hash(projection_approval, label="projection approval")
    _validate_payload_hash(prompt_approval, label="prompt approval")

    projection_timestamp = _validate_common(
        projection_approval,
        expected_record_id="pilot-operational-projection-review-approval-v1",
    )
    prompt_timestamp = _validate_common(
        prompt_approval,
        expected_record_id="pilot-operational-prompt-review-approval-v1",
    )
    if projection_timestamp != prompt_timestamp:
        raise HumanReviewApprovalError("approval timestamps differ")

    _validate_reviewed_artifact(
        projection_approval,
        expected_path=PROJECTION_CANDIDATE_PATH,
        expected_file_sha256=PROJECTION_CANDIDATE_SHA256,
        expected_id="pilot-operational-projection-review-candidate-v2",
        expected_version=2,
        expected_payload_field="review_payload_sha256",
        expected_payload_sha256=PROJECTION_CANDIDATE_PAYLOAD_SHA256,
    )
    if projection_approval.get("attestations") != _PROJECTION_ATTESTATIONS:
        raise HumanReviewApprovalError("projection attestations differ")
    projection_scope = _object(
        projection_approval.get("review_scope"), label="projection review scope"
    )
    if projection_scope != {
        "applies_only_to_exact_artifact_sha256": True,
        "approves": ["operational_projection_model_visible_rendering"],
        "does_not_approve": [
            "adapter",
            "experiment_result",
            "model_output",
            "performance_claim",
            "rendered_prompt",
        ],
    }:
        raise HumanReviewApprovalError("projection review scope differs")

    packet = _validate_reviewed_artifact(
        prompt_approval,
        expected_path=PROMPT_PACKET_PATH,
        expected_file_sha256=PROMPT_PACKET_SHA256,
        expected_id="pilot-operational-prompt-review-candidate-v2",
        expected_version=2,
        expected_payload_field="packet_payload_sha256",
        expected_payload_sha256=PROMPT_PACKET_PAYLOAD_SHA256,
    )
    if prompt_approval.get("attestations") != _PROMPT_ATTESTATIONS:
        raise HumanReviewApprovalError("prompt attestations differ")
    if prompt_approval.get("measurement_scope") != _EXPECTED_MEASUREMENT_SCOPE:
        raise HumanReviewApprovalError("approved measurement scope differs")
    prompt_scope = _object(
        prompt_approval.get("review_scope"), label="prompt review scope"
    )
    if prompt_scope != {
        "applies_only_to_exact_artifact_sha256": True,
        "approves": ["nine_selected_train_prompt_renderings"],
        "does_not_authorize": [
            "final_test_access",
            "performance_claim",
            "scientific_training",
        ],
    }:
        raise HumanReviewApprovalError("prompt review scope differs")

    rendered = _object(
        packet.get("rendered_train_prompts"), label="rendered train prompts"
    )
    selected = _object(
        prompt_approval.get("selected_records"), label="selected records"
    )
    if selected != {
        "feedback_conditioned_record_ids": rendered.get(
            "feedback_conditioned_record_ids"
        ),
        "feedback_free_transfer_record_ids": rendered.get(
            "feedback_free_transfer_record_ids"
        ),
        "record_count": 9,
    }:
        raise HumanReviewApprovalError("approved selected prompt identities differ")
    if prompt_approval.get("excluded_train_records") != _EXPECTED_EXCLUSIONS:
        raise HumanReviewApprovalError("approved train exclusions differ")
    _validate_train_selection(packet)
    _validate_measurement_scope(packet)

    return HumanReviewApprovalValidation(
        reviewer_id="analyst-vpaklatzis-01",
        reviewed_at_utc=projection_timestamp,
        projection_approval_record_id=_text(projection_approval, "approval_record_id"),
        projection_approval_file_sha256=_file_sha256(projection_approval_path),
        prompt_approval_record_id=_text(prompt_approval, "approval_record_id"),
        prompt_approval_file_sha256=_file_sha256(prompt_approval_path),
        scientific_training_authorized=False,
        final_test_access_authorized=False,
        protected_split_artifacts_opened=(),
    )


def _validate_common(record: dict[str, object], *, expected_record_id: str) -> str:
    if record.get("schema_version") != 1:
        raise HumanReviewApprovalError("unsupported approval schema")
    if record.get("approval_record_id") != expected_record_id:
        raise HumanReviewApprovalError("approval record identity differs")
    if record.get("approval_record_version") != 1:
        raise HumanReviewApprovalError("approval record version differs")
    if record.get("decision") != "approve":
        raise HumanReviewApprovalError("human decision is not approve")
    if record.get("reviewer") != _REVIEWER:
        raise HumanReviewApprovalError("reviewer identity differs")
    if record.get("reviewer_confidence") is not None:
        raise HumanReviewApprovalError("unstated reviewer confidence was fabricated")
    if record.get("reviewer_confidence_status") != "not_stated_in_approval":
        raise HumanReviewApprovalError("reviewer confidence status differs")
    if (
        record.get("scientific_training_authorized") is not False
        or record.get("final_test_access_authorized") is not False
        or record.get("performance_claim_authorized") is not False
    ):
        raise HumanReviewApprovalError("approval over-broadly authorizes research")
    timestamp = _text(record, "reviewed_at_utc")
    try:
        parsed = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    except ValueError as error:
        raise HumanReviewApprovalError("review timestamp is invalid") from error
    if not timestamp.endswith("Z") or parsed.utcoffset() is None:
        raise HumanReviewApprovalError("review timestamp is not UTC")
    if record.get("review_source") != {
        "captured_at_utc": timestamp,
        "kind": "explicit_user_instruction",
    }:
        raise HumanReviewApprovalError("review source differs")
    return timestamp


def _validate_reviewed_artifact(
    approval: dict[str, object],
    *,
    expected_path: Path,
    expected_file_sha256: str,
    expected_id: str,
    expected_version: int,
    expected_payload_field: str,
    expected_payload_sha256: str,
) -> dict[str, object]:
    reviewed = _object(approval.get("reviewed_artifact"), label="reviewed artifact")
    if reviewed != {
        "artifact_id": expected_id,
        "artifact_version": expected_version,
        "file_sha256": expected_file_sha256,
        "path": expected_path.as_posix(),
        "payload_sha256": expected_payload_sha256,
        "preserved_unchanged": True,
    }:
        raise HumanReviewApprovalError("reviewed artifact binding differs")
    data = _read(expected_path)
    if hashlib.sha256(data).hexdigest() != expected_file_sha256:
        raise HumanReviewApprovalError("reviewed artifact hash differs")
    artifact = _object(json.loads(data), label="reviewed artifact payload")
    identity_field = (
        "review_artifact_id" if "review_artifact_id" in artifact else "packet_id"
    )
    version_field = (
        "review_artifact_version"
        if "review_artifact_version" in artifact
        else "packet_version"
    )
    if (
        artifact.get(identity_field) != expected_id
        or artifact.get(version_field) != expected_version
        or artifact.get(expected_payload_field) != expected_payload_sha256
        or artifact.get("review_status") != "pending_human_review"
        or artifact.get("scientific_training_authorized") is not False
    ):
        raise HumanReviewApprovalError("reviewed candidate metadata differs")
    return artifact


def _validate_train_selection(packet: dict[str, object]) -> None:
    immutable = _object(packet.get("immutable_inputs"), label="immutable inputs")
    binding = _object(
        immutable.get("successor_train_artifact"), label="train artifact binding"
    )
    path = Path(_text(binding, "path"))
    if {"validation", "test"}.intersection(path.parts):
        raise HumanReviewApprovalError("approval validator attempted protected split")
    data = _read(path)
    if hashlib.sha256(data).hexdigest() != _text(binding, "file_sha256"):
        raise HumanReviewApprovalError("successor train artifact hash differs")
    train = _object(json.loads(data), label="successor train artifact")
    if (
        train.get("split") != "train"
        or train.get("record_count") != 12
        or train.get("selection_policy_id") != "contextual-train-pairs-only-v2"
    ):
        raise HumanReviewApprovalError("successor train selection metadata differs")
    decisions = _objects(train.get("selection_decisions"), label="selection decisions")
    excluded = [
        {
            "reason": item.get("reason"),
            "record_id": item.get("record_id"),
        }
        for item in decisions
        if item.get("disposition") == "excluded"
    ]
    if excluded != _EXPECTED_EXCLUSIONS:
        raise HumanReviewApprovalError("train selection exclusions differ")
    records = {
        _text(item, "record_id"): item
        for item in _objects(train.get("records"), label="train records")
    }
    for item in _EXPECTED_EXCLUSIONS:
        record = records[item["record_id"]]
        if (
            record.get("split") != "train"
            or record.get("record_type") != "sft"
            or record.get("pair_type") is not None
        ):
            raise HumanReviewApprovalError("excluded train record semantics differ")


def _validate_measurement_scope(packet: dict[str, object]) -> None:
    matrix = _object(packet.get("split_coverage_matrix"), label="coverage matrix")
    coverage = _objects(matrix.get("split_coverage"), label="split coverage")
    mutation_codes = {
        _text(item, "split"): item.get("mutation_codes") for item in coverage
    }
    if mutation_codes != {
        "train": ["QD-01", "QD-02", "QD-10"],
        "validation": ["QD-07", "QD-09"],
        "test": ["QD-05"],
    }:
        raise HumanReviewApprovalError("frozen principle coverage differs")
    protocol_scope = _object(
        matrix.get("protocol_measurement_scope"), label="measurement scope"
    )
    if protocol_scope.get("measures") != ["cross_principle_generalization"]:
        raise HumanReviewApprovalError("protocol measurement scope differs")


def _validate_payload_hash(record: dict[str, object], *, label: str) -> None:
    expected = _text(record, "approval_payload_sha256")
    if approval_record_payload_sha256(record) != expected:
        raise HumanReviewApprovalError(f"{label} payload hash differs")


def _load_object(path: Path, *, label: str) -> dict[str, object]:
    try:
        return _object(json.loads(_read(path)), label=label)
    except json.JSONDecodeError as error:
        raise HumanReviewApprovalError(f"{label} is not valid JSON") from error


def _object(value: object, *, label: str) -> dict[str, object]:
    if not isinstance(value, dict) or any(not isinstance(key, str) for key in value):
        raise HumanReviewApprovalError(f"{label} must be an object")
    return cast(dict[str, object], value)


def _objects(value: object, *, label: str) -> list[dict[str, object]]:
    if not isinstance(value, list):
        raise HumanReviewApprovalError(f"{label} must be a list")
    return [
        _object(item, label=f"{label}[{index}]") for index, item in enumerate(value)
    ]


def _text(value: dict[str, object], key: str) -> str:
    item = value.get(key)
    if not isinstance(item, str) or not item:
        raise HumanReviewApprovalError(f"{key} must be non-empty text")
    return item


def _read(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except OSError as error:
        raise HumanReviewApprovalError(f"cannot read {path}: {error}") from error


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(_read(path)).hexdigest()
