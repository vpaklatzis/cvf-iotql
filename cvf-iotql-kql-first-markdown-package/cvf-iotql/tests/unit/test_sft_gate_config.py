"""Offline fail-closed tests for the frozen primary 12B development gate."""

from pathlib import Path

import pytest

from cvf_iotql.models import model_system_message_sha256
from cvf_iotql.training.gate_config import (
    SFTGateConfigurationError,
    load_sft_gate_config,
    load_sft_gate_resources,
    parse_sft_gate_config,
)


def test_committed_gate_resolves_all_frozen_resources_without_external_contact() -> (
    None
):
    resources = load_sft_gate_resources()
    config = resources.config

    assert config.gate_id == "gemma4-12b-sft-development-gate-v1"
    assert config.system_message_sha256 == model_system_message_sha256()
    assert resources.dataset.training_dataset_sha256 == (
        "44e6807350098cf0c04104e5b0e64fca1cd483929e3a946cbc0e218fa50bd6f8"
    )
    assert resources.source.record_id == "compiled-sft-1691572ce255a2b90244"
    assert resources.reference_fixture.fixture_id == "kql-device-rate-good-v1"
    assert config.behavior_case_ids == (
        "case-rate-intended-v1",
        "case-rate-normal-device-v1",
        "case-rate-preservation-device-v1",
    )
    assert config.candidate_count == 1
    assert config.provider_retry_count == 0
    assert config.syntax_repair_attempts == 0
    assert config.final_test_records_allowed is False
    assert config.hidden_labels_available_to_model is False


def test_gate_rejects_unknown_fields_and_label_exposure() -> None:
    source = Path("configs/evaluation/gemma4_12b_sft_gate.toml").read_bytes()
    with pytest.raises(SFTGateConfigurationError, match="extra"):
        parse_sft_gate_config(source + b"\nrepair_fences = true\n")

    exposed = source.replace(
        b"hidden_labels_available_to_model = false",
        b"hidden_labels_available_to_model = true",
    )
    with pytest.raises(SFTGateConfigurationError, match="hidden labels"):
        parse_sft_gate_config(exposed)


def test_gate_rejects_stale_external_binding(tmp_path: Path) -> None:
    source = Path("configs/evaluation/gemma4_12b_sft_gate.toml").read_text(
        encoding="utf-8"
    )
    changed = source.replace(
        "a23f9aa3b7fbdcd92fba5e1c0f2b6cf0129ca49b6bd7fc69fad06d4e35fc5552",
        "0" * 64,
    )
    path = tmp_path / "stale.toml"
    path.write_text(changed, encoding="utf-8")

    parsed = load_sft_gate_config(path)
    assert parsed.expected_expectations_file_sha256 == "0" * 64
    with pytest.raises(SFTGateConfigurationError, match="expectations file hash"):
        load_sft_gate_resources(path)
