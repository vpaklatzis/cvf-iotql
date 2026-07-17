"""Strict fixed-generation-policy tests."""

from pathlib import Path

import pytest

from cvf_iotql.baselines import (
    BaselineConfigurationError,
    load_baseline_config,
    parse_baseline_config,
)


def test_committed_policy_freezes_equal_single_candidate_budget() -> None:
    first = load_baseline_config()
    second = load_baseline_config()

    assert first == second
    assert first.policy_id == "pilot-baseline-generation-v1"
    assert first.candidate_count == 1
    assert first.provider_retry_count == 0
    assert first.syntax_repair_attempts == 0
    assert first.maximum_provider_attempts == 1
    assert first.max_output_tokens == 768
    assert first.thinking_enabled is False
    assert first.selection_policy_id == "single-candidate-no-rerank-v1"
    assert first.selection_order == ("sole_candidate",)
    assert len(first.config_sha256) == 64


def test_config_explains_missing_file(tmp_path: Path) -> None:
    with pytest.raises(BaselineConfigurationError, match="does not exist"):
        load_baseline_config(tmp_path / "missing.toml")


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        (
            b'selection_order = ["sole_candidate"]',
            b'selection_order = ["sole_candidate"]\nunknown = true',
            "keys differ",
        ),
        (b"syntax_repair_attempts = 0", b"syntax_repair_attempts = 1", "syntax repair"),
        (b"candidate_count = 1", b"candidate_count = 0", "candidate_count"),
        (b"thinking_enabled = false", b"thinking_enabled = true", "thinking"),
        (b"temperature = 0.0", b"temperature = 0.2", "non-sampling"),
        (
            b'response_schema_id = "cvf-iotql-model-output-v1"',
            b'response_schema_id = "unversioned-output"',
            "supports only cvf-iotql-model-output-v1",
        ),
        (
            b'selection_policy_id = "single-candidate-no-rerank-v1"',
            b'selection_policy_id = "best-of-n"',
            "must not enable selection",
        ),
    ],
)
def test_config_rejects_unknown_or_unfrozen_policy_settings(
    old: bytes, new: bytes, message: str
) -> None:
    data = Path("configs/baselines/pilot.toml").read_bytes().replace(old, new)
    with pytest.raises(BaselineConfigurationError, match=message):
        parse_baseline_config(data)


def test_provider_retry_budget_is_explicitly_versioned_in_config() -> None:
    data = (
        Path("configs/baselines/pilot.toml")
        .read_bytes()
        .replace(
            b'policy_id = "pilot-baseline-generation-v1"',
            b'policy_id = "provider-retry-test-policy-v1"',
        )
        .replace(b"provider_retry_count = 0", b"provider_retry_count = 1")
    )
    revised = parse_baseline_config(data)

    assert revised.provider_retry_count == 1
    assert revised.maximum_provider_attempts == 2
    assert revised.config_sha256 != load_baseline_config().config_sha256


def test_pilot_policy_identity_rejects_budget_change_without_new_version() -> None:
    data = (
        Path("configs/baselines/pilot.toml")
        .read_bytes()
        .replace(b"provider_retry_count = 0", b"provider_retry_count = 1")
    )

    with pytest.raises(BaselineConfigurationError, match="frozen by D-023"):
        parse_baseline_config(data)
