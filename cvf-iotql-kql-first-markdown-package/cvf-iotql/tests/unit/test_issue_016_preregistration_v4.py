"""Terminal-valid Issue 016 preregistration v4 custody tests."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import cast

import pytest

from cvf_iotql.training.preregistration import PreregistrationError
from cvf_iotql.training.preregistration_v4 import (
    PREFLIGHT_ATTESTATION_PATH,
    PROTOCOL_PATH,
    REVIEW_REQUEST_PATH,
    SEMANTIC_DIFF_PATH,
    SOURCE_PROTOCOL_PATH,
    build_v4_artifacts,
    validate_v4_candidate,
)

V3_HASH = "cf43d4083b99717414c5b61bca0f7c76e17b5c406941aa42c126c54fa6ef009c"
V3_DIFF_HASH = "db724229d50ce067230c6a8c8533e3168c990c967e39f216ec9feced135624a5"
V3_REVIEW_HASH = "d05ca62272a68ec7b34cc9e45c5058cc8aa5f69ec60bcbf5f429404016100840"


def test_v4_freezes_terminal_valid_abstention_and_nullable_all_failure() -> None:
    result = validate_v4_candidate()
    payload = json.loads(PROTOCOL_PATH.read_bytes())
    selection = payload["candidate_selection"]
    validity = selection["terminal_validity"]
    primary = selection["primary"]

    assert result.protocol_version == 4
    assert result.scientific_run_authorized is False
    assert result.final_test_opened is False
    assert result.protected_artifacts_opened_by_validator == ()
    assert validity["executable_query"]["terminal_valid"] is True
    assert validity["structured_abstention"]["terminal_valid"] is True
    assert validity["non_abstention_universally_rewarded"] is False
    assert validity["query_complexity_compares_query_against_abstention"] is False
    assert primary["mixed_terminal_kind_tie_breaker"] == "candidate_number_ascending"
    assert primary["all_failure_disposition"] == ("abstain_no_terminal_valid_candidate")
    assert primary["all_failure_selected_candidate_id"] is None
    assert primary["all_failure_selected_query"] is None
    assert primary["all_failure_behavioral_credit_eligible"] is False


def test_v4_freezes_selector_custody_and_behavior_selector_prohibitions() -> None:
    payload = json.loads(PROTOCOL_PATH.read_bytes())
    selection = payload["candidate_selection"]
    primary_inputs = selection["primary"]["selector_inputs"]
    behavior = selection["behavior_aware_development"]

    assert set(primary_inputs.values()) == {False}
    assert behavior["allowed_source_splits"] == ["train", "validation"]
    assert behavior["scientific_checkpoint_selection_eligible"] is False
    assert behavior["early_stopping_eligible"] is False
    assert behavior["hyperparameter_selection_eligible"] is False
    assert behavior["final_test_candidate_selection_eligible"] is False
    assert behavior["future_use_requires_new_preregistration"] is True


def test_v4_binds_actual_stack_preflight_and_common_inference_claim() -> None:
    payload = json.loads(PROTOCOL_PATH.read_bytes())
    model = payload["model"]["actual_preflight_stack"]
    gate = payload["issue_016_engineering_gate"]
    claim = payload["protocol_claim_scope"]
    policy = payload["candidate_selection"]["policy_interpretation"]

    assert model["model_revision"] == ("12ace6d648d72bd41519e140f1185f34d38c7e3d")
    assert model["thinking_enabled"] is False
    assert gate["engineering_provider_preflight_performed"] is True
    assert gate["scientific_model_generation_performed"] is False
    assert gate["scientific_training_performed"] is False
    assert gate["final_test_artifact_opened"] is False
    assert claim["best_of_four_label_blind_selection_is_common_inference_policy"]
    assert claim["causal_effect_of_reranking_is_primary_or_secondary_claim"] is False
    assert policy["causal_claim_about_reranking_effect"] is False


def test_v4_freezes_same_set_sensitivity_and_final_test_ceremony() -> None:
    payload = json.loads(PROTOCOL_PATH.read_bytes())
    sensitivity = payload["candidate_selection"]["post_hoc_sensitivity"]
    opening = payload["final_test_opening_procedure"]

    assert sensitivity["strategies"] == [
        "candidate_1",
        "first_terminal_valid_candidate",
        "selected_label_blind_candidate",
    ]
    assert sensitivity["same_generated_candidate_set"] is True
    assert sensitivity["additional_generation_allowed"] is False
    assert sensitivity["changes_primary_preregistered_result"] is False
    assert opening["required_approver_count"] == 2
    assert opening["primary_selector"] == "terminal-valid-label-blind-v2"
    assert opening["behavior_aware_selector_allowed"] is False
    assert opening["final_test_candidate_count"] == 4
    assert opening["final_test_candidate_seeds"] == [16001, 16002, 16003, 16004]
    assert opening["final_test_provider_retry_count"] == 0
    assert opening["final_test_syntax_repair_attempts"] == 0
    assert opening["final_test_max_output_tokens_per_candidate"] == 768


def test_v3_and_historical_review_artifacts_remain_byte_identical() -> None:
    assert _file_sha256(SOURCE_PROTOCOL_PATH) == V3_HASH
    assert (
        _file_sha256(
            Path(
                "experiments/preregistration/"
                "pilot-scientific-protocol-candidate-v2-to-v3-diff.json"
            )
        )
        == V3_DIFF_HASH
    )
    assert (
        _file_sha256(
            Path(
                "experiments/preregistration/"
                "pilot-scientific-protocol-candidate-v3-review-request.json"
            )
        )
        == V3_REVIEW_HASH
    )


def test_v4_diff_and_review_request_reproduce_exactly() -> None:
    artifacts = build_v4_artifacts()
    changes = cast(list[object], artifacts.semantic_diff["changes"])
    requested = cast(
        dict[str, object], artifacts.review_request["requested_attestations"]
    )

    assert PROTOCOL_PATH.read_bytes() == artifacts.protocol_bytes
    assert SEMANTIC_DIFF_PATH.read_bytes() == artifacts.semantic_diff_bytes
    assert REVIEW_REQUEST_PATH.read_bytes() == artifacts.review_request_bytes
    assert artifacts.semantic_diff["change_count"] == len(changes)
    assert artifacts.semantic_diff["change_count"] > 0
    assert artifacts.review_request["status"] == "pending_human_review"
    assert all(value is None for value in requested.values())


def test_v4_preflight_attestation_is_engineering_only_and_hash_bound() -> None:
    payload = json.loads(PROTOCOL_PATH.read_bytes())
    attestation = json.loads(PREFLIGHT_ATTESTATION_PATH.read_bytes())
    binding = payload["issue_016_engineering_gate"]["preflight_attestation"]

    assert binding["file_sha256"] == _file_sha256(PREFLIGHT_ATTESTATION_PATH)
    assert attestation["classification"]["engineering_only"] is True
    assert attestation["classification"]["scientific_comparison_eligible"] is False
    assert attestation["classification"]["warm_start_eligible"] is False
    assert attestation["verification"]["behavioral_scoring_used"] is False
    assert attestation["verification"]["final_test_artifact_loaded"] is False


def test_v4_validator_rejects_modified_candidate_even_with_rehashed_payload(
    tmp_path: Path,
) -> None:
    payload = json.loads(PROTOCOL_PATH.read_bytes())
    payload["candidate_selection"]["terminal_validity"][
        "non_abstention_universally_rewarded"
    ] = True
    payload["protocol_payload_sha256"] = _payload_sha256(payload)
    changed = tmp_path / "changed-v4.json"
    changed.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    with pytest.raises(PreregistrationError, match="deterministic protocol"):
        validate_v4_candidate(changed)


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _payload_sha256(value: dict[str, object]) -> str:
    payload = dict(value)
    payload.pop("protocol_payload_sha256", None)
    return hashlib.sha256(
        json.dumps(
            payload,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode()
    ).hexdigest()
