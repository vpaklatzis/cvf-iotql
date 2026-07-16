"""Strict TOML loading for deterministic pilot scenario generation."""

from __future__ import annotations

import tomllib
from collections.abc import Mapping
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Final, cast

from cvf_iotql.domain._validation import require_utc
from cvf_iotql.generation.determinism import canonical_json_bytes, sha256_bytes
from cvf_iotql.generation.models import (
    GeneratorConfig,
    MissingnessScenarioConfig,
    RateScenarioConfig,
    TemperatureScenarioConfig,
    TimingConfig,
)

DEFAULT_GENERATOR_CONFIG: Final = Path("configs/scenarios/pilot.toml")


class GenerationConfigurationError(ValueError):
    """Raised when a generator configuration is missing, malformed, or unsafe."""


def load_generator_config(
    path: str | Path = DEFAULT_GENERATOR_CONFIG,
) -> GeneratorConfig:
    """Load and strictly validate one local pilot generator configuration."""
    config_path = Path(path)
    try:
        with config_path.open("rb") as stream:
            raw_config = tomllib.load(stream)
    except FileNotFoundError as error:
        raise GenerationConfigurationError(
            f"file does not exist: {config_path}"
        ) from error
    except OSError as error:
        detail = error.strerror or type(error).__name__
        raise GenerationConfigurationError(
            f"cannot read generator configuration {config_path}: {detail}"
        ) from error
    except tomllib.TOMLDecodeError as error:
        raise GenerationConfigurationError(
            f"invalid TOML in generator configuration {config_path}: {error}"
        ) from error
    return parse_generator_config(raw_config)


def parse_generator_config(raw_config: Mapping[str, object]) -> GeneratorConfig:
    """Validate an already decoded generator configuration."""
    _check_keys(
        raw_config,
        location="root",
        required={
            "schema_version",
            "seed",
            "dataset_version",
            "generator_version",
            "telemetry_schema_version",
            "scenario_catalog_version",
            "label_version",
            "split_version",
            "start_time",
            "timing",
            "temperature",
            "rate",
            "missingness",
        },
    )
    timing_raw = _section(raw_config, "timing", location="root")
    _check_keys(
        timing_raw,
        location="timing",
        required={
            "sample_interval_seconds",
            "event_jitter_seconds",
            "ingestion_delay_seconds",
            "ingestion_jitter_seconds",
        },
    )
    temperature_raw = _section(raw_config, "temperature", location="root")
    _check_keys(
        temperature_raw,
        location="temperature",
        required={
            "device_count",
            "anomalous_device_index",
            "first_idle_minutes",
            "heating_minutes",
            "sterilizing_minutes",
            "cooling_minutes",
            "final_idle_minutes",
            "idle_temperature_c",
            "sterilizing_temperature_c",
            "cooling_target_temperature_c",
            "anomaly_start_offset_minutes",
            "anomaly_duration_minutes",
            "anomaly_temperature_c",
            "noise_amplitude_c",
        },
    )
    rate_raw = _section(raw_config, "rate", location="root")
    _check_keys(
        rate_raw,
        location="rate",
        required={
            "device_count",
            "anomalous_device_index",
            "duration_minutes",
            "baseline_messages_per_minute",
            "device_offset_amplitude",
            "noise_amplitude",
            "anomaly_start_offset_minutes",
            "anomaly_duration_minutes",
            "anomaly_multiplier",
            "fleet_mean_visibility_ceiling",
        },
    )
    missingness_raw = _section(raw_config, "missingness", location="root")
    _check_keys(
        missingness_raw,
        location="missingness",
        required={
            "duration_minutes",
            "shutdown_start_offset_minutes",
            "shutdown_duration_minutes",
            "outage_start_offset_minutes",
            "outage_duration_minutes",
            "normal_flow_lpm",
            "noise_amplitude_lpm",
        },
    )

    try:
        return GeneratorConfig(
            schema_version=_integer(raw_config, "schema_version", location="root"),
            seed=_integer(raw_config, "seed", location="root"),
            dataset_version=_string(raw_config, "dataset_version", location="root"),
            generator_version=_string(raw_config, "generator_version", location="root"),
            telemetry_schema_version=_string(
                raw_config, "telemetry_schema_version", location="root"
            ),
            scenario_catalog_version=_string(
                raw_config, "scenario_catalog_version", location="root"
            ),
            label_version=_string(raw_config, "label_version", location="root"),
            split_version=_string(raw_config, "split_version", location="root"),
            start_time=_utc_datetime(
                _string(raw_config, "start_time", location="root"),
                field_name="start_time",
            ),
            timing=TimingConfig(
                sample_interval_seconds=_integer(
                    timing_raw, "sample_interval_seconds", location="timing"
                ),
                event_jitter_seconds=_integer(
                    timing_raw, "event_jitter_seconds", location="timing"
                ),
                ingestion_delay_seconds=_integer(
                    timing_raw, "ingestion_delay_seconds", location="timing"
                ),
                ingestion_jitter_seconds=_integer(
                    timing_raw, "ingestion_jitter_seconds", location="timing"
                ),
            ),
            temperature=TemperatureScenarioConfig(
                device_count=_integer(
                    temperature_raw, "device_count", location="temperature"
                ),
                anomalous_device_index=_integer(
                    temperature_raw,
                    "anomalous_device_index",
                    location="temperature",
                ),
                first_idle_minutes=_integer(
                    temperature_raw, "first_idle_minutes", location="temperature"
                ),
                heating_minutes=_integer(
                    temperature_raw, "heating_minutes", location="temperature"
                ),
                sterilizing_minutes=_integer(
                    temperature_raw,
                    "sterilizing_minutes",
                    location="temperature",
                ),
                cooling_minutes=_integer(
                    temperature_raw, "cooling_minutes", location="temperature"
                ),
                final_idle_minutes=_integer(
                    temperature_raw, "final_idle_minutes", location="temperature"
                ),
                idle_temperature_c=_number(
                    temperature_raw, "idle_temperature_c", location="temperature"
                ),
                sterilizing_temperature_c=_number(
                    temperature_raw,
                    "sterilizing_temperature_c",
                    location="temperature",
                ),
                cooling_target_temperature_c=_number(
                    temperature_raw,
                    "cooling_target_temperature_c",
                    location="temperature",
                ),
                anomaly_start_offset_minutes=_integer(
                    temperature_raw,
                    "anomaly_start_offset_minutes",
                    location="temperature",
                ),
                anomaly_duration_minutes=_integer(
                    temperature_raw,
                    "anomaly_duration_minutes",
                    location="temperature",
                ),
                anomaly_temperature_c=_number(
                    temperature_raw,
                    "anomaly_temperature_c",
                    location="temperature",
                ),
                noise_amplitude_c=_number(
                    temperature_raw, "noise_amplitude_c", location="temperature"
                ),
            ),
            rate=RateScenarioConfig(
                device_count=_integer(rate_raw, "device_count", location="rate"),
                anomalous_device_index=_integer(
                    rate_raw, "anomalous_device_index", location="rate"
                ),
                duration_minutes=_integer(
                    rate_raw, "duration_minutes", location="rate"
                ),
                baseline_messages_per_minute=_number(
                    rate_raw, "baseline_messages_per_minute", location="rate"
                ),
                device_offset_amplitude=_number(
                    rate_raw, "device_offset_amplitude", location="rate"
                ),
                noise_amplitude=_number(rate_raw, "noise_amplitude", location="rate"),
                anomaly_start_offset_minutes=_integer(
                    rate_raw, "anomaly_start_offset_minutes", location="rate"
                ),
                anomaly_duration_minutes=_integer(
                    rate_raw, "anomaly_duration_minutes", location="rate"
                ),
                anomaly_multiplier=_number(
                    rate_raw, "anomaly_multiplier", location="rate"
                ),
                fleet_mean_visibility_ceiling=_number(
                    rate_raw, "fleet_mean_visibility_ceiling", location="rate"
                ),
            ),
            missingness=MissingnessScenarioConfig(
                duration_minutes=_integer(
                    missingness_raw, "duration_minutes", location="missingness"
                ),
                shutdown_start_offset_minutes=_integer(
                    missingness_raw,
                    "shutdown_start_offset_minutes",
                    location="missingness",
                ),
                shutdown_duration_minutes=_integer(
                    missingness_raw,
                    "shutdown_duration_minutes",
                    location="missingness",
                ),
                outage_start_offset_minutes=_integer(
                    missingness_raw,
                    "outage_start_offset_minutes",
                    location="missingness",
                ),
                outage_duration_minutes=_integer(
                    missingness_raw,
                    "outage_duration_minutes",
                    location="missingness",
                ),
                normal_flow_lpm=_number(
                    missingness_raw, "normal_flow_lpm", location="missingness"
                ),
                noise_amplitude_lpm=_number(
                    missingness_raw,
                    "noise_amplitude_lpm",
                    location="missingness",
                ),
            ),
        )
    except ValueError as error:
        raise GenerationConfigurationError(str(error)) from error


def resolved_generator_config(config: GeneratorConfig) -> dict[str, object]:
    """Return a canonical JSON-compatible representation of a typed config."""
    resolved = cast(dict[str, object], asdict(config))
    resolved["start_time"] = _format_datetime(config.start_time)
    return resolved


def generator_config_sha256(config: GeneratorConfig) -> str:
    """Hash the semantic resolved configuration rather than TOML formatting."""
    return sha256_bytes(canonical_json_bytes(resolved_generator_config(config)))


def _check_keys(
    section: Mapping[str, object],
    *,
    location: str,
    required: set[str],
) -> None:
    actual = set(section)
    missing = sorted(required - actual)
    unknown = sorted(actual - required)
    if missing:
        raise GenerationConfigurationError(
            f"{location} is missing fields: {', '.join(missing)}"
        )
    if unknown:
        raise GenerationConfigurationError(
            f"{location} has unknown fields: {', '.join(unknown)}"
        )


def _section(
    section: Mapping[str, object], key: str, *, location: str
) -> Mapping[str, object]:
    value = section[key]
    if not isinstance(value, Mapping):
        raise GenerationConfigurationError(f"{location}.{key} must be a TOML table")
    return cast(Mapping[str, object], value)


def _string(section: Mapping[str, object], key: str, *, location: str) -> str:
    value = section[key]
    if not isinstance(value, str) or not value.strip():
        raise GenerationConfigurationError(
            f"{location}.{key} must be a non-empty string"
        )
    return value


def _integer(section: Mapping[str, object], key: str, *, location: str) -> int:
    value = section[key]
    if isinstance(value, bool) or not isinstance(value, int):
        raise GenerationConfigurationError(f"{location}.{key} must be an integer")
    return value


def _number(section: Mapping[str, object], key: str, *, location: str) -> float:
    value = section[key]
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise GenerationConfigurationError(f"{location}.{key} must be numeric")
    return float(value)


def _utc_datetime(value: str, *, field_name: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        require_utc(parsed, field_name=field_name)
    except ValueError as error:
        raise GenerationConfigurationError(str(error)) from error
    return parsed


def _format_datetime(value: datetime) -> str:
    return value.isoformat(timespec="microseconds").replace("+00:00", "Z")
