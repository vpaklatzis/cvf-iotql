"""Train-only SFT projection, provenance, and deterministic hashing tests."""

from pathlib import Path

import pytest

from cvf_iotql.compiler import DatasetSplit
from cvf_iotql.training import (
    SFTConfigurationError,
    build_sft_dataset,
    load_sft_training_config,
    resolved_sft_run_sha256,
)


def test_committed_sft_profiles_resolve_same_train_only_dataset() -> None:
    e4b = load_sft_training_config(Path("configs/training/gemma4_e4b_sft_smoke.toml"))
    primary = load_sft_training_config(Path("configs/training/gemma4_12b_sft.toml"))

    first = build_sft_dataset(e4b)
    second = build_sft_dataset(primary)

    assert first == second
    assert len(first.conversations) == 3
    assert first.training_dataset_sha256 == (
        "44e6807350098cf0c04104e5b0e64fca1cd483929e3a946cbc0e218fa50bd6f8"
    )
    assert e4b.expected_training_dataset_sha256 == first.training_dataset_sha256
    assert primary.expected_training_dataset_sha256 == first.training_dataset_sha256
    assert tuple(item.record_id for item in first.conversations) == tuple(
        sorted(item.record_id for item in first.conversations)
    )
    assert all(
        "scenario:device_rate_fleet_aggregation" in item.protected_group_ids
        for item in first.conversations
    )
    assert e4b.allowed_split is DatasetSplit.TRAIN


def test_sft_model_visible_text_excludes_private_evaluator_fields() -> None:
    config = load_sft_training_config()
    dataset = build_sft_dataset(config)
    text = "\n".join(
        message.content
        for conversation in dataset.conversations
        for message in conversation.messages
    ).casefold()

    for forbidden in (
        "pilot-feedback-native-evidence-v1",
        "must_detect_label_ids",
        "missed_anomaly_interval_ids",
        "data/labels",
        "hiddenanomalyinterval",
    ):
        assert forbidden not in text


def test_smoke_step_override_is_bounded_and_hash_bound() -> None:
    config = load_sft_training_config()

    one_step = resolved_sft_run_sha256(config, max_steps=1)
    two_steps = resolved_sft_run_sha256(config, max_steps=2)

    assert one_step != two_steps
    with pytest.raises(SFTConfigurationError, match="no larger than"):
        resolved_sft_run_sha256(config, max_steps=config.max_steps + 1)
