"""Protocol-complete Issue 016 preregistration v5 custody tests."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import cast

import pytest

from cvf_iotql.training.preregistration import PreregistrationError
from cvf_iotql.training.preregistration_v5 import (
    PROTOCOL_PATH,
    REVIEW_REQUEST_PATH,
    SEMANTIC_DIFF_PATH,
    SOURCE_DIFF_PATH,
    SOURCE_DIFF_SHA256,
    SOURCE_PROTOCOL_PATH,
    SOURCE_PROTOCOL_SHA256,
    SOURCE_REVIEW_REQUEST_PATH,
    SOURCE_REVIEW_REQUEST_SHA256,
    build_v5_artifacts,
    validate_v5_candidate,
)


def test_v5_freezes_complete_all_failed_and_valid_abstention_contracts() -> None:
    result = validate_v5_candidate()
    payload = json.loads(PROTOCOL_PATH.read_bytes())
    primary = payload["candidate_selection"]["primary"]
    all_failed = primary["all_failed_run_contract"]
    preservation = primary["all_failed_preservation_contract"]
    abstention = primary["valid_abstention_selection_contract"]

    assert result.protocol_version == 5
    assert result.scientific_run_authorized is False
    assert result.final_test_opened is False
    assert result.protected_artifact_opens == ()
    assert all_failed == {
        "run_disposition": "abstain_no_terminal_valid_candidate",
        "selected_candidate_id": None,
        "selected_candidate_number": None,
        "selected_terminal_kind": None,
        "selected_raw_response_sha256": None,
        "selected_query": None,
        "selected_query_sha256": None,
        "behavioral_credit_eligible": False,
    }
    assert all(
        value is True
        for key, value in preservation.items()
        if key != "invalid_kql_exposed_as_operational_selection"
    )
    assert preservation["invalid_kql_exposed_as_operational_selection"] is False
    assert abstention["selected_candidate_id_non_null"] is True
    assert abstention["selected_terminal_kind"] == "valid_abstention"
    assert abstention["selected_query"] is None
    assert abstention["selected_query_sha256"] is None


def test_v5_freezes_all_behavior_aware_prohibitions_and_seed_reporting() -> None:
    payload = json.loads(PROTOCOL_PATH.read_bytes())
    behavior = payload["candidate_selection"]["behavior_aware_development"]

    assert behavior["prohibited_uses"] == [
        "final_test_candidate_selection",
        "scientific_checkpoint_selection",
        "early_stopping",
        "hyperparameter_selection",
        "reported_seed_selection",
        "preregistered_seed_suppression",
        "final_test_response_repair",
        "final_test_response_replacement",
        "post_hoc_final_test_candidate_substitution",
    ]
    for field in (
        "reported_seed_selection_eligible",
        "preregistered_seed_suppression_eligible",
        "final_test_response_repair_eligible",
        "final_test_response_replacement_eligible",
        "post_hoc_final_test_candidate_substitution_eligible",
    ):
        assert behavior[field] is False
    assert behavior["all_preregistered_seeds_must_be_reported"] is True


def test_v5_requires_first_class_candidate_diagnostics_without_label_input() -> None:
    payload = json.loads(PROTOCOL_PATH.read_bytes())
    contract = payload["candidate_selection"]["candidate_diagnostics"]

    assert contract["required_in_every_scientific_run_manifest"] is True
    assert contract["required_in_every_scientific_selection_manifest"] is True
    assert contract["required_first_class_fields"] == [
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
    ]
    for field in (
        "hidden_label_input",
        "native_result_row_input",
        "expected_interval_input",
        "behavior_metric_input",
        "model_prompt_visible",
        "modifies_primary_selector",
    ):
        assert contract[field] is False


def test_v5_distinguishes_artifact_replay_from_model_regeneration() -> None:
    payload = json.loads(PROTOCOL_PATH.read_bytes())
    scope = payload["reproducibility_scope"]
    stored = scope["stored_artifact_replay"]
    regeneration = scope["model_regeneration"]

    assert stored["byte_exact_raw_artifact_reload_required"] is True
    assert stored["exact_selection_recomputation_from_stored_artifacts_required"]
    assert stored["original_provider_outputs_immutable"] is True
    assert stored["scientific_evaluation_uses_original_immutable_outputs"] is True
    assert regeneration["byte_identical_regeneration_required"] is False
    assert regeneration["gpu_or_model_regeneration_may_be_nondeterministic"] is True
    assert regeneration["regenerated_outputs_may_replace_original_outputs"] is False
    assert regeneration["raw_hash_equality_is_approval_criterion"] is False


def test_v5_changes_only_protocol_completion_surfaces() -> None:
    v4 = json.loads(SOURCE_PROTOCOL_PATH.read_bytes())
    v5 = json.loads(PROTOCOL_PATH.read_bytes())
    for key in (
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
    ):
        assert v5[key] == v4[key]
    for key in (
        "terminal_validity",
        "policy_interpretation",
        "execution",
        "post_hoc_sensitivity",
    ):
        assert v5["candidate_selection"][key] == v4["candidate_selection"][key]


def test_v4_and_historical_artifacts_remain_byte_identical() -> None:
    assert _file_sha256(SOURCE_PROTOCOL_PATH) == SOURCE_PROTOCOL_SHA256
    assert _file_sha256(SOURCE_DIFF_PATH) == SOURCE_DIFF_SHA256
    assert _file_sha256(SOURCE_REVIEW_REQUEST_PATH) == SOURCE_REVIEW_REQUEST_SHA256


def test_v5_diff_and_unfilled_review_request_reproduce_exactly() -> None:
    artifacts = build_v5_artifacts()
    changes = cast(list[dict[str, object]], artifacts.semantic_diff["changes"])
    paths = {cast(str, change["path"]) for change in changes}
    requested = cast(
        dict[str, object], artifacts.review_request["requested_attestations"]
    )

    assert PROTOCOL_PATH.read_bytes() == artifacts.protocol_bytes
    assert SEMANTIC_DIFF_PATH.read_bytes() == artifacts.semantic_diff_bytes
    assert REVIEW_REQUEST_PATH.read_bytes() == artifacts.review_request_bytes
    assert artifacts.semantic_diff["change_count"] == len(changes) == 20
    assert all(
        path.startswith(
            (
                "$.authorization_blockers",
                "$.candidate_selection",
                "$.issue_016_engineering_gate",
                "$.protocol_",
                "$.reproducibility_scope",
                "$.schema_version",
            )
        )
        for path in paths
    )
    assert artifacts.review_request["status"] == "pending_human_review"
    assert all(value is None for value in requested.values())


def test_v5_builder_opens_no_validation_or_final_test_artifact(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened: list[str] = []
    original = Path.read_bytes

    def tracked(path: Path) -> bytes:
        opened.append(path.as_posix())
        return original(path)

    monkeypatch.setattr(Path, "read_bytes", tracked)
    build_v5_artifacts()

    assert opened
    assert all("/validation/" not in path for path in opened)
    assert all("/test/" not in path for path in opened)
    assert all("final-test" not in path for path in opened)


def test_v5_validator_rejects_modified_candidate_even_with_rehashed_payload(
    tmp_path: Path,
) -> None:
    payload = json.loads(PROTOCOL_PATH.read_bytes())
    payload["candidate_selection"]["behavior_aware_development"][
        "reported_seed_selection_eligible"
    ] = True
    payload["protocol_payload_sha256"] = _payload_sha256(payload)
    changed = tmp_path / "changed-v5.json"
    changed.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    with pytest.raises(PreregistrationError, match="deterministic protocol"):
        validate_v5_candidate(changed)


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
