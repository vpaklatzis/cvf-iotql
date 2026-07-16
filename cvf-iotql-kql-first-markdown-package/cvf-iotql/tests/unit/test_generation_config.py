"""Tests for strict deterministic pilot generator configuration."""

from copy import deepcopy
from pathlib import Path
from typing import cast

import pytest

from cvf_iotql.generation import (
    GenerationConfigurationError,
    generator_config_sha256,
    load_generator_config,
)
from cvf_iotql.generation.config import parse_generator_config

CONFIG_PATH = Path("configs/scenarios/pilot.toml")


def _valid_mapping() -> dict[str, object]:
    import tomllib

    with CONFIG_PATH.open("rb") as stream:
        return cast(dict[str, object], tomllib.load(stream))


def test_committed_generator_configuration_is_typed_and_utc() -> None:
    config = load_generator_config(CONFIG_PATH)

    assert config.schema_version == 1
    assert config.seed == 170042
    assert config.start_time.isoformat().endswith("+00:00")
    assert config.timing.sample_interval_seconds == 60
    assert config.temperature.device_count == 2
    assert config.rate.device_count == 12
    assert config.missingness.normal_flow_lpm == 24.0
    assert len(generator_config_sha256(config)) == 64


def test_config_hash_uses_semantics_not_mapping_insertion_order() -> None:
    first = _valid_mapping()
    second = dict(reversed(tuple(deepcopy(first).items())))

    first_config = parse_generator_config(first)
    second_config = parse_generator_config(second)

    assert first_config == second_config
    assert generator_config_sha256(first_config) == generator_config_sha256(
        second_config
    )


def test_unknown_generator_field_fails_closed() -> None:
    raw = _valid_mapping()
    raw["model_provider"] = "not-allowed"

    with pytest.raises(GenerationConfigurationError, match="unknown fields"):
        parse_generator_config(raw)


def test_sampling_jitter_cannot_cross_a_sample_slot() -> None:
    raw = _valid_mapping()
    timing = cast(dict[str, object], raw["timing"])
    timing["event_jitter_seconds"] = timing["sample_interval_seconds"]

    with pytest.raises(GenerationConfigurationError, match="event_jitter_seconds"):
        parse_generator_config(raw)


def test_rate_configuration_must_preserve_fleet_dilution() -> None:
    raw = _valid_mapping()
    rate = cast(dict[str, object], raw["rate"])
    rate["fleet_mean_visibility_ceiling"] = 11.0

    with pytest.raises(GenerationConfigurationError, match="diluted mean"):
        parse_generator_config(raw)


def test_temperature_anomaly_must_leave_normal_cooling_boundaries() -> None:
    raw = _valid_mapping()
    temperature = cast(dict[str, object], raw["temperature"])
    temperature["anomaly_start_offset_minutes"] = 16

    with pytest.raises(GenerationConfigurationError, match="normal cooling slots"):
        parse_generator_config(raw)
