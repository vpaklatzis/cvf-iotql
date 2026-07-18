"""Strict versioned generation policy shared by non-training baselines."""

from __future__ import annotations

import hashlib
import json
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from math import isfinite
from pathlib import Path
from typing import cast

from cvf_iotql.domain._validation import require_non_empty, require_non_empty_items
from cvf_iotql.models import DecodingConfig

DEFAULT_BASELINE_CONFIG = Path("configs/baselines/pilot.toml")


class BaselineConfigurationError(ValueError):
    """Raised when a baseline generation policy is missing or unsafe."""


@dataclass(frozen=True, slots=True)
class BaselineGenerationConfig:
    """Complete generation and execution budget shared by all three baselines."""

    schema_version: int
    policy_id: str
    policy_version: int
    response_schema_id: str
    generation_seed: int
    candidate_count: int
    provider_retry_count: int
    syntax_repair_attempts: int
    temperature: float
    top_p: float
    do_sample: bool
    max_input_tokens: int
    max_output_tokens: int
    thinking_enabled: bool
    execution_timeout_seconds: float
    selection_policy_id: str
    selection_order: tuple[str, ...]
    config_sha256: str

    def __post_init__(self) -> None:
        if self.schema_version != 1:
            raise ValueError("baseline configuration schema_version must be 1")
        for field_name in (
            "policy_id",
            "response_schema_id",
            "selection_policy_id",
        ):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        if self.policy_version <= 0:
            raise ValueError("policy_version must be positive")
        if self.response_schema_id != "cvf-iotql-model-output-v1":
            raise ValueError(
                "pilot baseline suite supports only cvf-iotql-model-output-v1"
            )
        if self.generation_seed < 0:
            raise ValueError("generation_seed must be non-negative")
        if self.candidate_count <= 0:
            raise ValueError("candidate_count must be positive")
        if self.provider_retry_count < 0:
            raise ValueError("provider_retry_count must be non-negative")
        if self.syntax_repair_attempts != 0:
            raise ValueError("syntax repair is unsupported by the pilot baselines")
        if self.max_input_tokens <= 0:
            raise ValueError("max_input_tokens must be positive")
        DecodingConfig(
            temperature=self.temperature,
            top_p=self.top_p,
            do_sample=self.do_sample,
            max_output_tokens=self.max_output_tokens,
        )
        if not isfinite(self.execution_timeout_seconds) or (
            self.execution_timeout_seconds <= 0
        ):
            raise ValueError("execution_timeout_seconds must be finite and positive")
        if self.thinking_enabled:
            raise ValueError("thinking must remain disabled for the primary baseline")
        require_non_empty_items(self.selection_order, field_name="selection_order")
        if len(set(self.selection_order)) != len(self.selection_order):
            raise ValueError("selection_order must not contain duplicates")
        if self.candidate_count == 1 and (
            self.selection_policy_id != "single-candidate-no-rerank-v1"
            or self.selection_order != ("sole_candidate",)
        ):
            raise ValueError("single-candidate policy must not enable selection")
        if self.policy_id == "pilot-baseline-generation-v1":
            frozen_values = (
                self.policy_version,
                self.response_schema_id,
                self.generation_seed,
                self.candidate_count,
                self.provider_retry_count,
                self.syntax_repair_attempts,
                self.temperature,
                self.top_p,
                self.do_sample,
                self.max_input_tokens,
                self.max_output_tokens,
                self.thinking_enabled,
                self.execution_timeout_seconds,
                self.selection_policy_id,
                self.selection_order,
            )
            expected_values = (
                1,
                "cvf-iotql-model-output-v1",
                11001,
                1,
                0,
                0,
                0.0,
                1.0,
                False,
                4096,
                768,
                False,
                30.0,
                "single-candidate-no-rerank-v1",
                ("sole_candidate",),
            )
            if frozen_values != expected_values:
                raise ValueError(
                    "pilot-baseline-generation-v1 values are frozen by D-023"
                )
        if self.policy_id == "pilot-candidate-rerank-generation-v1":
            reranking_values = (
                self.policy_version,
                self.response_schema_id,
                self.generation_seed,
                self.candidate_count,
                self.provider_retry_count,
                self.syntax_repair_attempts,
                self.temperature,
                self.top_p,
                self.do_sample,
                self.max_input_tokens,
                self.max_output_tokens,
                self.thinking_enabled,
                self.execution_timeout_seconds,
                self.selection_policy_id,
                self.selection_order,
            )
            expected_reranking_values = (
                1,
                "cvf-iotql-model-output-v1",
                16001,
                4,
                0,
                0,
                0.2,
                0.95,
                True,
                4096,
                768,
                False,
                30.0,
                "validity-first-label-blind-v1",
                (
                    "parse_success",
                    "output_schema_success",
                    "safe_disposition",
                    "static_valid",
                    "execution_success",
                    "query_available",
                    "negative_pipe_operator_count",
                    "negative_non_empty_line_count",
                    "negative_character_count",
                    "negative_candidate_number",
                ),
            )
            if reranking_values != expected_reranking_values:
                raise ValueError(
                    "pilot-candidate-rerank-generation-v1 values are frozen by "
                    "Issue 016"
                )
        _require_digest(self.config_sha256, field_name="config_sha256")

    @property
    def decoding(self) -> DecodingConfig:
        """Return provider-neutral decoding settings."""
        return DecodingConfig(
            temperature=self.temperature,
            top_p=self.top_p,
            do_sample=self.do_sample,
            max_output_tokens=self.max_output_tokens,
        )

    @property
    def maximum_provider_attempts(self) -> int:
        """Return the fixed upper bound across all candidate invocations."""
        return self.candidate_count * (self.provider_retry_count + 1)


_EXPECTED_KEYS = {
    "schema_version",
    "policy_id",
    "policy_version",
    "response_schema_id",
    "generation_seed",
    "candidate_count",
    "provider_retry_count",
    "syntax_repair_attempts",
    "temperature",
    "top_p",
    "do_sample",
    "max_input_tokens",
    "max_output_tokens",
    "thinking_enabled",
    "execution_timeout_seconds",
    "selection_policy_id",
    "selection_order",
}


def load_baseline_config(
    path: Path = DEFAULT_BASELINE_CONFIG,
) -> BaselineGenerationConfig:
    """Load one strict local baseline policy without contacting a provider."""
    try:
        data = path.read_bytes()
    except FileNotFoundError as error:
        raise BaselineConfigurationError(
            f"baseline configuration does not exist: {path}"
        ) from error
    except OSError as error:
        raise BaselineConfigurationError(f"cannot read {path}: {error}") from error
    return parse_baseline_config(data)


def parse_baseline_config(data: bytes) -> BaselineGenerationConfig:
    """Parse, validate, resolve, and canonically hash baseline TOML bytes."""
    try:
        decoded = tomllib.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise BaselineConfigurationError(f"invalid baseline TOML: {error}") from error
    raw = cast(Mapping[str, object], decoded)
    observed = set(raw)
    if observed != _EXPECTED_KEYS:
        missing = sorted(_EXPECTED_KEYS - observed)
        extra = sorted(observed - _EXPECTED_KEYS)
        raise BaselineConfigurationError(
            f"baseline configuration keys differ: missing={missing}, extra={extra}"
        )
    resolved: dict[str, object] = {
        "schema_version": _integer(raw, "schema_version"),
        "policy_id": _string(raw, "policy_id"),
        "policy_version": _integer(raw, "policy_version"),
        "response_schema_id": _string(raw, "response_schema_id"),
        "generation_seed": _integer(raw, "generation_seed"),
        "candidate_count": _integer(raw, "candidate_count"),
        "provider_retry_count": _integer(raw, "provider_retry_count"),
        "syntax_repair_attempts": _integer(raw, "syntax_repair_attempts"),
        "temperature": _number(raw, "temperature"),
        "top_p": _number(raw, "top_p"),
        "do_sample": _boolean(raw, "do_sample"),
        "max_input_tokens": _integer(raw, "max_input_tokens"),
        "max_output_tokens": _integer(raw, "max_output_tokens"),
        "thinking_enabled": _boolean(raw, "thinking_enabled"),
        "execution_timeout_seconds": _number(raw, "execution_timeout_seconds"),
        "selection_policy_id": _string(raw, "selection_policy_id"),
        "selection_order": list(_strings(raw, "selection_order")),
    }
    config_hash = hashlib.sha256(
        json.dumps(
            resolved, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode("utf-8")
    ).hexdigest()
    try:
        return BaselineGenerationConfig(
            schema_version=cast(int, resolved["schema_version"]),
            policy_id=cast(str, resolved["policy_id"]),
            policy_version=cast(int, resolved["policy_version"]),
            response_schema_id=cast(str, resolved["response_schema_id"]),
            generation_seed=cast(int, resolved["generation_seed"]),
            candidate_count=cast(int, resolved["candidate_count"]),
            provider_retry_count=cast(int, resolved["provider_retry_count"]),
            syntax_repair_attempts=cast(int, resolved["syntax_repair_attempts"]),
            temperature=cast(float, resolved["temperature"]),
            top_p=cast(float, resolved["top_p"]),
            do_sample=cast(bool, resolved["do_sample"]),
            max_input_tokens=cast(int, resolved["max_input_tokens"]),
            max_output_tokens=cast(int, resolved["max_output_tokens"]),
            thinking_enabled=cast(bool, resolved["thinking_enabled"]),
            execution_timeout_seconds=cast(
                float, resolved["execution_timeout_seconds"]
            ),
            selection_policy_id=cast(str, resolved["selection_policy_id"]),
            selection_order=tuple(cast(list[str], resolved["selection_order"])),
            config_sha256=config_hash,
        )
    except ValueError as error:
        raise BaselineConfigurationError(
            f"invalid baseline configuration: {error}"
        ) from error


def baseline_config_sha256(config: BaselineGenerationConfig) -> str:
    """Return the immutable hash computed from resolved policy values."""
    return config.config_sha256


def _string(raw: Mapping[str, object], key: str) -> str:
    value = raw[key]
    if not isinstance(value, str) or not value.strip():
        raise BaselineConfigurationError(f"{key} must be a non-empty string")
    return value


def _integer(raw: Mapping[str, object], key: str) -> int:
    value = raw[key]
    if isinstance(value, bool) or not isinstance(value, int):
        raise BaselineConfigurationError(f"{key} must be an integer")
    return value


def _number(raw: Mapping[str, object], key: str) -> float:
    value = raw[key]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise BaselineConfigurationError(f"{key} must be numeric")
    return float(value)


def _boolean(raw: Mapping[str, object], key: str) -> bool:
    value = raw[key]
    if not isinstance(value, bool):
        raise BaselineConfigurationError(f"{key} must be a boolean")
    return value


def _strings(raw: Mapping[str, object], key: str) -> tuple[str, ...]:
    value = raw[key]
    if not isinstance(value, list) or not value:
        raise BaselineConfigurationError(f"{key} must be a non-empty list")
    if any(not isinstance(item, str) or not item.strip() for item in value):
        raise BaselineConfigurationError(f"{key} must contain non-empty strings")
    return tuple(cast(list[str], value))


def _require_digest(value: str, *, field_name: str) -> None:
    if len(value) != 64 or any(
        character not in "0123456789abcdef" for character in value
    ):
        raise ValueError(f"{field_name} must be a lowercase SHA-256 digest")
