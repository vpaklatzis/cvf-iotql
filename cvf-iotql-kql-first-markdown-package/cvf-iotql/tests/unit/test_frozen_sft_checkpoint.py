"""Offline tests for the machine-readable Issue 013 checkpoint freeze."""

from dataclasses import replace
from pathlib import Path

import pytest

from cvf_iotql.training import (
    FrozenSFTCheckpoint,
    FrozenSFTCheckpointError,
    RemediationSFTCheckpoint,
    load_frozen_sft_checkpoint,
    parse_frozen_sft_checkpoint,
    validate_frozen_sft_checkpoint_artifacts,
)


def test_committed_checkpoint_metadata_is_strict_and_scope_limited() -> None:
    checkpoint = load_frozen_sft_checkpoint()

    assert isinstance(checkpoint, FrozenSFTCheckpoint)
    assert checkpoint.checkpoint_id == "gemma4-12b-sft-engineering-start-v1"
    assert checkpoint.decision_id == "D-028"
    assert checkpoint.purpose == "issue-014-engineering-start-only"
    assert checkpoint.adapter_sha256 == (
        "ea84e6088566ef9d523520ac11f6565447a436710395d8b34a6ff958b69ab099"
    )
    assert checkpoint.gate_record_sha256 == (
        "a77ea56bd99bb5c4ecf57df1650d2bcbd4ca639794fc0c82ea578162532be3ef"
    )
    assert checkpoint.candidate_count == 1
    assert checkpoint.provider_retry_count == 0
    assert checkpoint.syntax_repair_attempts == 0
    assert checkpoint.smoke_only is True
    assert checkpoint.final_test_records_used is False
    assert checkpoint.hidden_labels_available_to_model is False
    assert checkpoint.research_result is False
    assert checkpoint.performance_benchmark is False
    assert len(checkpoint.config_sha256) == 64


def test_checkpoint_parser_rejects_unknown_fields_and_scope_inflation() -> None:
    source = Path("configs/training/gemma4_12b_sft_frozen.toml").read_bytes()

    with pytest.raises(FrozenSFTCheckpointError, match="extra"):
        parse_frozen_sft_checkpoint(source + b"\nselected_on_final_test = true\n")

    inflated = source.replace(b"research_result = false", b"research_result = true")
    with pytest.raises(FrozenSFTCheckpointError, match="overstates scope"):
        parse_frozen_sft_checkpoint(inflated)


def test_local_evidence_validation_explains_unavailable_ignored_artifact() -> None:
    checkpoint = replace(
        load_frozen_sft_checkpoint(),
        training_manifest_path=Path(
            "experiments/outputs/intentionally-missing/manifest.json"
        ),
    )

    with pytest.raises(FrozenSFTCheckpointError, match="unavailable locally"):
        validate_frozen_sft_checkpoint_artifacts(checkpoint)


def test_remediation_checkpoint_is_chain_scoped_without_a_behavioral_gate() -> None:
    path = Path("configs/training/gemma4_12b_sft_remediation_frozen.toml")
    checkpoint = load_frozen_sft_checkpoint(path)

    assert isinstance(checkpoint, RemediationSFTCheckpoint)
    assert checkpoint.training_run_id == (
        "issue-015r-12b-operational-sft-smoke-seed-13001"
    )
    assert checkpoint.behavioral_gate_completed is False
    assert checkpoint.native_execution_completed is False
    assert checkpoint.scientific_comparison_eligible is False
    assert checkpoint.general_warm_start_eligible is False
    assert checkpoint.remediation_chain_warm_start_eligible is True
    assert checkpoint.config_sha256 == (
        "ea2a11653d76555c51e0f8310aa9f143ea736c81d35a4388e61a79bea7d71cf8"
    )


def test_remediation_checkpoint_rejects_general_warm_start_eligibility() -> None:
    path = Path("configs/training/gemma4_12b_sft_remediation_frozen.toml")
    source = path.read_bytes()
    inflated = source.replace(
        b"general_warm_start_eligible = false",
        b"general_warm_start_eligible = true",
    )

    with pytest.raises(FrozenSFTCheckpointError, match="overstates evidence"):
        parse_frozen_sft_checkpoint(inflated)
