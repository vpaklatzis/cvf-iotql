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
