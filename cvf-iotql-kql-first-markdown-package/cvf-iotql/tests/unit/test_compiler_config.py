"""Strict configuration tests for the feedback compiler."""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import cast

import pytest

from cvf_iotql.compiler import (
    CompilerConfigurationError,
    DatasetSplit,
    compiler_config_sha256,
    load_compiler_config,
    parse_compiler_config,
)
from cvf_iotql.generation import ScenarioFamily


def _raw_config() -> dict[str, object]:
    return cast(
        dict[str, object],
        tomllib.loads(
            Path("configs/feedback/compiler-pilot.toml").read_text(encoding="utf-8")
        ),
    )


def test_committed_compiler_configuration_is_frozen_and_complete() -> None:
    config = load_compiler_config()

    assert config.compiler_id == "pilot-feedback-compiler-v1"
    assert config.feedback_catalog_sha256 == (
        "0ce3657197f783b35a04564cad1a59be384b63ff00f875ae655d955e53933ffd"
    )
    assert config.requested_mutation_codes == (
        "QD-01",
        "QD-02",
        "QD-05",
        "QD-07",
        "QD-08",
        "QD-09",
        "QD-10",
    )
    assert config.split_for(ScenarioFamily.DEVICE_RATE_FLEET_AGGREGATION) is (
        DatasetSplit.TRAIN
    )
    assert config.split_for(ScenarioFamily.STATE_DEPENDENT_TEMPERATURE) is (
        DatasetSplit.VALIDATION
    )
    assert config.split_for(ScenarioFamily.MISSING_TELEMETRY_VS_ZERO) is (
        DatasetSplit.TEST
    )
    assert len(compiler_config_sha256(config)) == 64


def test_config_rejects_unknown_fields_and_incomplete_split_mapping() -> None:
    unknown = _raw_config()
    unknown["unexpected"] = True
    with pytest.raises(CompilerConfigurationError, match=r"extra=.*unexpected"):
        parse_compiler_config(unknown)

    incomplete = _raw_config()
    splits = cast(dict[str, object], incomplete["scenario_splits"])
    del splits["missing_telemetry_vs_zero"]
    with pytest.raises(
        CompilerConfigurationError, match=r"missing=.*missing_telemetry"
    ):
        parse_compiler_config(incomplete)


def test_config_rejects_syntax_repair_and_partial_record_types() -> None:
    syntax = _raw_config()
    syntax["syntax_repair_study"] = True
    with pytest.raises(CompilerConfigurationError, match="does not permit syntax"):
        parse_compiler_config(syntax)

    partial = _raw_config()
    partial["record_types"] = ["sft", "preference"]
    with pytest.raises(CompilerConfigurationError, match="every supported type"):
        parse_compiler_config(partial)
