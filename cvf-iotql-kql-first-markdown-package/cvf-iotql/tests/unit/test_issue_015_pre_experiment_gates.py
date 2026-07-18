"""Integrity tests for the Issue 015G pre-experiment gate artifacts."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from cvf_iotql.training.dpo_runtime import PolicyPreferenceMargin
from cvf_iotql.training.preference_sanity import (
    _margin_checks,
    load_preference_sanity_config,
)
from cvf_iotql.training.preregistration import validate_preregistration_candidate
from cvf_iotql.training.preservation_diagnostics import (
    _lint_prompt,
    _prompt_payload,
    load_preservation_case_catalog,
    load_preservation_diagnostic_config,
)

PREFERENCE_CONFIG = Path("configs/training/issue_015_gate_preference_diagnostics.json")
CASE_CATALOG = Path("data/diagnostics/issue-015g/preservation-cases-v1.json")
PROJECTION = Path("data/annotations/pilot-operational-feedback-v1.json")
PREREGISTRATION = Path(
    "experiments/preregistration/pilot-scientific-protocol-candidate-v1.json"
)
PRESERVATION_CONFIG = Path(
    "configs/evaluation/issue_015_gate_preservation_diagnostic.json"
)
GATE_ATTESTATION = Path(
    "experiments/attestations/issue-015-pre-experiment-gates-v1.json"
)


def test_preference_diagnostics_freeze_exact_train_scoped_profiles() -> None:
    config = load_preference_sanity_config(PREFERENCE_CONFIG)
    profiles = {item.diagnostic_id: item for item in config.profiles}

    assert set(profiles) == {
        "qd02-one-step-margin-v1",
        "qd02-one-pair-overfit-v1",
        "all-nine-overfit-v1",
        "contextual-without-transfer-one-step-v1",
    }
    assert profiles["qd02-one-step-margin-v1"].selected_record_ids == (
        "compiled-preservation-5937c3ed009a45dbeae7",
    )
    assert len(profiles["all-nine-overfit-v1"].selected_record_ids) == 9
    assert (
        len(profiles["contextual-without-transfer-one-step-v1"].selected_record_ids)
        == 6
    )
    assert all(item.require_each_margin_increase for item in config.profiles)


def test_margin_gate_rejects_wrong_direction_and_checks_reload() -> None:
    before = (PolicyPreferenceMargin("row", -10.0, -12.0, 2.0),)
    improved = (PolicyPreferenceMargin("row", -9.0, -12.5, 3.5),)
    reloaded = (PolicyPreferenceMargin("row", -9.0, -12.5, 3.5),)
    checks = _margin_checks(
        before,
        improved,
        reloaded,
        reload_absolute_tolerance=0.001,
    )
    assert checks[0]["moved_in_intended_direction"] is True
    assert checks[0]["reload_within_tolerance"] is True

    reversed_margin = (PolicyPreferenceMargin("row", -11.0, -12.0, 1.0),)
    failed = _margin_checks(
        before,
        reversed_margin,
        reversed_margin,
        reload_absolute_tolerance=0.001,
    )
    assert failed[0]["moved_in_intended_direction"] is False


def test_six_preservation_prompts_use_only_public_projection_fields() -> None:
    catalog = load_preservation_case_catalog(CASE_CATALOG)
    projection = json.loads(PROJECTION.read_bytes())
    by_id = {item["projection_record_id"]: item for item in projection["records"]}

    assert len(catalog.cases) == 6
    assert sum(item.expected_disposition == "abstain" for item in catalog.cases) == 1
    for case in catalog.cases:
        prompt = _prompt_payload(case, by_id[case.projection_record_id])
        assert _lint_prompt(prompt) == ()
        analyst_feedback = prompt["analyst_feedback"]
        assert isinstance(analyst_feedback, dict)
        assert set(analyst_feedback) == {
            "diagnosis",
            "critique",
            "apply_when",
            "do_not_apply_when",
            "desired_changes",
        }
        serialized = json.dumps(prompt, sort_keys=True)
        assert case.case_id not in serialized
        assert case.projection_record_id not in serialized
        assert "expected_behavior" not in serialized
        assert "mutation_code" not in serialized


def test_preservation_diagnostic_binds_four_engineering_only_checkpoints() -> None:
    config = load_preservation_diagnostic_config(PRESERVATION_CONFIG)

    assert tuple(item.method_id for item in config.methods) == (
        "common_sft",
        "ordinary_dpo",
        "contextual_dpo",
        "contextual_dpo_plus_preservation",
    )
    assert config.output_root == Path(
        "experiments/outputs/diagnostics/issue-015g-preservation"
    )


def test_preregistration_is_blocked_and_validator_opens_no_protected_split(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened: list[Path] = []
    original = Path.read_bytes

    def recording_read(path: Path) -> bytes:
        opened.append(path)
        return original(path)

    monkeypatch.setattr(Path, "read_bytes", recording_read)
    validation = validate_preregistration_candidate(PREREGISTRATION)

    assert validation.status == "preregistration_candidate"
    assert validation.scientific_run_authorized is False
    assert validation.final_test_opened is False
    assert validation.authorization_blockers
    assert validation.protected_artifacts_opened_by_validator == ()
    assert not any(
        "data/model_inputs/pilot-operational-v1/validation" in path.as_posix()
        or "data/model_inputs/pilot-operational-v1/test" in path.as_posix()
        for path in opened
    )


def test_gate_attestation_preserves_every_observed_failure_and_human_blocker() -> None:
    attestation = json.loads(GATE_ATTESTATION.read_bytes())

    assert attestation["scope"]["final_test_artifact_opened"] is False
    assert attestation["scope"]["hidden_label_artifact_entered_model_input"] is (False)
    assert attestation["remediation_byte_identity"]["unchanged"] is True
    assert attestation["operational_projection_review"]["review_status"] == (
        "pending_human_review"
    )
    assert attestation["qd02_pair_audit"]["requested_assertions_all_passed"] is (False)
    assert attestation["ordinary_dpo_smoke"]["completed_optimizer_steps"] == 1
    assert attestation["ordinary_dpo_smoke"]["fixed_reference_unchanged"] is True
    assert attestation["ordinary_dpo_smoke"]["verification_status"] == "executed"

    preference = attestation["preference_diagnostics"]
    contextual = next(
        item
        for item in preference
        if item["run_id"] == "issue-015g-contextual-dpo-one-step-seed-14001-v2"
    )
    assert contextual["record_status"] == "failed"
    assert contextual["all_margins_moved_in_intended_direction"] is False
    assert contextual["all_reload_checks_passed"] is True

    preservation = attestation["preservation_diagnostic"]
    assert preservation["candidate_disposition_count"] == 24
    assert len(preservation["methods"]) == 4
    assert all(
        item["summary"]["preservation_credit_count"] == 0
        and item["summary"]["behavioral_credit_count"] == 0
        for item in preservation["methods"]
    )
    assert attestation["gate_status"]["scientific_training_authorized"] is False
