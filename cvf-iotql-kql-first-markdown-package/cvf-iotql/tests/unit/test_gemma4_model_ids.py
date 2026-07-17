"""Gemma 4 target identity and strict profile tests."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from cvf_iotql.models import (
    GEMMA4_12B_ID,
    GEMMA4_12B_REVISION,
    GEMMA4_E4B_ID,
    GEMMA4_E4B_REVISION,
    Gemma4ConfigurationError,
    load_gemma4_model_config,
    parse_gemma4_model_config,
    validate_gemma4_target,
)
from cvf_iotql.training.runtime import (
    TrainableParameterError,
    resolve_lora_targets,
)

_PEFT_GEMMA4_TARGET = r".*language_model\..*\.(q_proj|v_proj)"


def _peft_with_target(target: str = _PEFT_GEMMA4_TARGET) -> SimpleNamespace:
    constants = SimpleNamespace(
        TRANSFORMERS_MODELS_TO_LORA_TARGET_MODULES_MAPPING={"gemma4": target}
    )
    return SimpleNamespace(utils=SimpleNamespace(constants=constants))


def test_committed_gemma_profiles_pin_target_and_processor_revisions() -> None:
    e4b = load_gemma4_model_config(Path("configs/models/gemma4_e4b_smoke.toml"))
    primary = load_gemma4_model_config(Path("configs/models/gemma4_12b_primary.toml"))

    assert (e4b.model_id, e4b.model_revision) == (
        GEMMA4_E4B_ID,
        GEMMA4_E4B_REVISION,
    )
    assert (primary.model_id, primary.model_revision) == (
        GEMMA4_12B_ID,
        GEMMA4_12B_REVISION,
    )
    for config in (e4b, primary):
        assert config.processor_id == config.model_id
        assert config.processor_revision == config.model_revision
        assert config.thinking_enabled is False
        assert config.trust_remote_code is False
        assert config.quantization.quant_type == "nf4"
        assert config.quantization.use_double_quant is True
        assert len(config.config_sha256) == 64


def test_gemma_assistant_drafter_is_rejected_as_target() -> None:
    with pytest.raises(ValueError, match="speculative-decoding drafters"):
        validate_gemma4_target(
            f"{GEMMA4_E4B_ID}-assistant",
            GEMMA4_E4B_REVISION,
        )


def test_unpinned_model_revision_is_rejected() -> None:
    with pytest.raises(ValueError, match="pinned immutable revision"):
        validate_gemma4_target(GEMMA4_E4B_ID, "0" * 40)


def test_primary_profile_cannot_enable_thinking() -> None:
    source = Path("configs/models/gemma4_12b_primary.toml").read_bytes()
    changed = source.replace(b"thinking_enabled = false", b"thinking_enabled = true")

    with pytest.raises(Gemma4ConfigurationError, match="thinking must remain disabled"):
        parse_gemma4_model_config(changed)


def test_model_profile_rejects_unknown_fields() -> None:
    source = Path("configs/models/gemma4_e4b_smoke.toml").read_bytes()

    with pytest.raises(Gemma4ConfigurationError, match=r"extra=.*api_key"):
        parse_gemma4_model_config(source + b'\napi_key = "forbidden"\n')


@pytest.mark.parametrize(
    ("model_type", "expected_policy"),
    [
        ("gemma4", "peft-gemma4-default-v1"),
        ("gemma4_unified", "peft-gemma4-default-for-gemma4-unified-v1"),
    ],
)
def test_lora_targets_use_only_pinned_peft_gemma4_language_default(
    model_type: str,
    expected_policy: str,
) -> None:
    model = SimpleNamespace(config=SimpleNamespace(model_type=model_type))

    resolution = resolve_lora_targets(model, _peft_with_target())

    assert resolution.peft_value == _PEFT_GEMMA4_TARGET
    assert resolution.policy == expected_policy


def test_lora_target_resolution_rejects_unknown_model_or_peft_drift() -> None:
    unknown = SimpleNamespace(config=SimpleNamespace(model_type="another_family"))
    with pytest.raises(TrainableParameterError, match="unsupported"):
        resolve_lora_targets(unknown, _peft_with_target())

    gemma = SimpleNamespace(config=SimpleNamespace(model_type="gemma4"))
    with pytest.raises(TrainableParameterError, match="differs"):
        resolve_lora_targets(gemma, _peft_with_target("q_proj"))
