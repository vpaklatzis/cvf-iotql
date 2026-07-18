"""Strict ordinary-DPO profile tests."""

from dataclasses import replace
from pathlib import Path

import pytest

from cvf_iotql.compiler import CompiledRecordType, DatasetSplit
from cvf_iotql.training import (
    DPOConfigurationError,
    load_dpo_training_config,
    resolved_dpo_run_sha256,
)

CONFIGS = tuple(
    Path(f"configs/training/gemma4_12b_dpo_seed_{seed}.toml")
    for seed in (14001, 14002, 14003)
)
REMEDIATION_CONFIG = Path("configs/training/gemma4_12b_dpo_remediation_seed_14001.toml")


def test_committed_dpo_profiles_bind_one_dataset_and_three_seeds() -> None:
    configs = tuple(load_dpo_training_config(path) for path in CONFIGS)

    assert tuple(config.seed for config in configs) == (14001, 14002, 14003)
    assert len({config.config_sha256 for config in configs}) == 3
    assert {config.expected_preference_dataset_sha256 for config in configs} == {
        "9e6938a21596449ba782b81737797c0ca23333616ccf04c3b449c3be86e0cba5"
    }
    assert {config.expected_framework_dataset_sha256 for config in configs} == {
        "2893309b8f659f343a00989b3cf62262714b654164fe01447f013570d0ed6081"
    }
    assert all(config.allowed_split is DatasetSplit.TRAIN for config in configs)
    assert all(
        config.allowed_record_type is CompiledRecordType.PREFERENCE
        for config in configs
    )
    assert all(
        config.excluded_record_types
        == (CompiledRecordType.PRESERVATION, CompiledRecordType.TRANSFER)
        for config in configs
    )
    assert all(config.precompute_ref_log_probs for config in configs)


def test_dpo_profile_rejects_preservation_selection() -> None:
    config = load_dpo_training_config()

    with pytest.raises(ValueError, match="exclude preservation/transfer"):
        replace(config, excluded_record_types=(CompiledRecordType.TRANSFER,))


def test_dpo_smoke_step_override_is_bounded_and_hash_bound() -> None:
    config = load_dpo_training_config()

    assert resolved_dpo_run_sha256(config, max_steps=1) != resolved_dpo_run_sha256(
        config, max_steps=2
    )
    with pytest.raises(DPOConfigurationError, match="no larger than"):
        resolved_dpo_run_sha256(config, max_steps=config.max_steps + 1)


def test_remediated_dpo_profile_binds_train_only_operational_upstream() -> None:
    config = load_dpo_training_config(REMEDIATION_CONFIG)

    assert config.schema_version == 2
    assert config.train_artifact_path == Path(
        "data/model_inputs/pilot-operational-v1/train/artifact.json"
    )
    assert config.expected_preference_dataset_sha256 == (
        "ca6d37968901116b17a46d77056ccd0e66984642b0b887bdad41ed61c3bb793f"
    )
    assert config.expected_framework_dataset_sha256 == (
        "b43d0c9c979bcff1e3c29d45982f1060873d45b389eee34dad884bc4c6d41b10"
    )
    assert config.frozen_sft_checkpoint.checkpoint_id == (
        "gemma4-12b-sft-operational-remediation-upstream-v1"
    )
    assert config.config_sha256 == (
        "3b620d299e4cd318249cd89d0fe86337850d56a4ac7ef7fd0758fe7d8df56f5d"
    )
