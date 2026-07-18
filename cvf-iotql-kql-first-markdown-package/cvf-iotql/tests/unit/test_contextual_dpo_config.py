"""Strict contextual-preservation DPO profile tests."""

from dataclasses import replace
from pathlib import Path

import pytest

from cvf_iotql.compiler import CompiledRecordType, DatasetSplit
from cvf_iotql.training import (
    ContextualDPOConfigurationError,
    build_preference_dataset,
    hash_python_source_tree,
    load_contextual_dpo_training_config,
    parse_contextual_dpo_training_config,
    resolve_contextual_preference_dataset,
    resolved_contextual_dpo_run_sha256,
)

CONFIGS = tuple(
    Path(f"configs/training/gemma4_12b_contextual_dpo_seed_{seed}.toml")
    for seed in (14001, 14002, 14003)
)
REMEDIATION_CONFIG = Path(
    "configs/training/gemma4_12b_contextual_dpo_remediation_seed_14001.toml"
)


def test_committed_contextual_profiles_share_base_data_and_three_seeds() -> None:
    configs = tuple(load_contextual_dpo_training_config(path) for path in CONFIGS)

    assert tuple(config.seed for config in configs) == (14001, 14002, 14003)
    assert len({config.config_sha256 for config in configs}) == 3
    assert {config.expected_contextual_dataset_sha256 for config in configs} == {
        "21eeae1f1bdad9616c3b328b10c8208527cbbbcf0f62ac4f54f8ff2556b92861"
    }
    assert {config.expected_framework_dataset_sha256 for config in configs} == {
        "6f9685957987da6369e34a3d485fa0ff00c1fd85f191bcb203d9603b16353b58"
    }
    assert {config.expected_ordinary_dataset_sha256 for config in configs} == {
        "9e6938a21596449ba782b81737797c0ca23333616ccf04c3b449c3be86e0cba5"
    }
    assert {config.expected_code_sha256 for config in configs} == {
        "1d49e8584ffd54eb578056248ffff947b98e5a9579ee94aa42459eb6cc2a58c0"
    }
    assert all(
        config.expected_code_sha256 != hash_python_source_tree() for config in configs
    )
    assert len({config.ordinary_dpo_config.config_sha256 for config in configs}) == 3
    assert len({config.ordinary_dpo_config.model.descriptor for config in configs}) == 1
    assert (
        len(
            {
                config.ordinary_dpo_config.frozen_sft_checkpoint.adapter_sha256
                for config in configs
            }
        )
        == 1
    )
    assert all(config.allowed_split is DatasetSplit.TRAIN for config in configs)
    assert all(
        config.included_record_types
        == (
            CompiledRecordType.PREFERENCE,
            CompiledRecordType.TRANSFER,
            CompiledRecordType.PRESERVATION,
        )
        for config in configs
    )
    assert all(
        config.output_root != config.ordinary_dpo_config.output_root
        for config in configs
    )
    assert len({config.output_root for config in configs}) == 3


def test_disabled_contextual_mode_is_exact_issue_014_ordinary_dataset() -> None:
    path = CONFIGS[0]
    enabled = load_contextual_dpo_training_config(path)
    disabled_bytes = path.read_bytes().replace(
        b"contextual_enabled = true", b"contextual_enabled = false"
    )
    disabled = parse_contextual_dpo_training_config(
        disabled_bytes,
        ordinary=enabled.ordinary_dpo_config,
    )

    resolved = resolve_contextual_preference_dataset(disabled)
    ordinary = build_preference_dataset(enabled.ordinary_dpo_config)

    assert disabled.contextual_enabled is False
    assert disabled.config_sha256 != enabled.config_sha256
    assert resolved == ordinary
    assert resolved.preference_dataset_sha256 == (
        enabled.expected_ordinary_dataset_sha256
    )


def test_contextual_profile_rejects_objective_or_weight_drift() -> None:
    config = load_contextual_dpo_training_config()

    with pytest.raises(ValueError, match="objective identity"):
        replace(config, objective_id="unregistered-objective")
    with pytest.raises(ValueError, match="weights must all equal"):
        replace(config, pair_type_weights=(1.0, 1.0, 0.5))


def test_contextual_smoke_step_override_is_bounded_and_hash_bound() -> None:
    config = load_contextual_dpo_training_config()

    assert resolved_contextual_dpo_run_sha256(
        config, max_steps=1
    ) != resolved_contextual_dpo_run_sha256(config, max_steps=2)
    with pytest.raises(ContextualDPOConfigurationError, match="no larger than"):
        resolved_contextual_dpo_run_sha256(
            config,
            max_steps=config.max_steps + 1,
        )


def test_remediated_contextual_profile_preserves_launch_code_and_train_rows() -> None:
    config = load_contextual_dpo_training_config(REMEDIATION_CONFIG)

    assert config.schema_version == 2
    assert config.expected_code_sha256 == (
        "158da47e2fe89fc7eb84c4c902886f9bbf8cefe83a60e3463b7ae4ca878297bb"
    )
    assert config.expected_code_sha256 != hash_python_source_tree()
    assert config.expected_contextual_dataset_sha256 == (
        "d0c34ca36f631b750d7f49167c49a078e05cdeb3cbbde26adcefceeb6b407462"
    )
    assert config.expected_framework_dataset_sha256 == (
        "f659606a7831bc1f93505d3044e7f04ce7fd0c61ef7cae203e7b47f9255f0ffe"
    )
    assert config.expected_train_records_sha256 == (
        "52aed6785b512e3b67033726e7b7d809d5d3abde97504506a08253e72cc6095f"
    )
    assert config.config_sha256 == (
        "18e1d4a29ab54f1f14a7e380cba4e6600180f79b7e70bd95f4f8f1032fbee2d9"
    )
