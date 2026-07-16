"""Strict loading and hashing for frozen evaluation policies."""

from __future__ import annotations

import hashlib
import json
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from math import isfinite
from pathlib import Path
from typing import Final, cast

from cvf_iotql.domain._validation import require_non_empty
from cvf_iotql.evaluation.models import TemporalMode

DEFAULT_EVALUATION_POLICY: Final = Path("configs/evaluation/pilot.toml")
PRIMARY_MATCHING_RULE: Final = "same-dimensions-iou-or-label-onset-v1"


class EvaluationPolicyError(ValueError):
    """Raised when a frozen policy is missing or malformed."""


@dataclass(frozen=True, slots=True)
class EvaluationPolicy:
    """All behavior-affecting settings for one evaluator version."""

    schema_version: int
    policy_id: str
    policy_version: int
    evaluator_version: str
    temporal_mode: TemporalMode
    matching_rule: str
    minimum_interval_iou: float
    point_bin_width_seconds: int
    execution_timeout_seconds: float
    require_post_cutoff_perturbation: bool
    config_sha256: str

    def __post_init__(self) -> None:
        if self.schema_version != 1:
            raise ValueError("evaluation schema_version must be 1")
        if self.policy_version <= 0:
            raise ValueError("policy_version must be positive")
        for field_name in ("policy_id", "evaluator_version", "matching_rule"):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        if self.matching_rule != PRIMARY_MATCHING_RULE:
            raise ValueError("matching_rule is not supported by this evaluator")
        if not isfinite(self.minimum_interval_iou) or not (
            0 < self.minimum_interval_iou <= 1
        ):
            raise ValueError("minimum_interval_iou must be in (0, 1]")
        if self.point_bin_width_seconds <= 0:
            raise ValueError("point_bin_width_seconds must be positive")
        if not isfinite(self.execution_timeout_seconds) or (
            self.execution_timeout_seconds <= 0
        ):
            raise ValueError("execution_timeout_seconds must be positive")
        if len(self.config_sha256) != 64 or any(
            character not in "0123456789abcdef" for character in self.config_sha256
        ):
            raise ValueError("config_sha256 must be a lowercase SHA-256 digest")


def load_evaluation_policy(path: Path = DEFAULT_EVALUATION_POLICY) -> EvaluationPolicy:
    """Load a strict committed policy and hash its canonical resolved values."""
    try:
        with path.open("rb") as stream:
            decoded = tomllib.load(stream)
    except FileNotFoundError as error:
        raise EvaluationPolicyError(
            f"evaluation policy does not exist: {path}"
        ) from error
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise EvaluationPolicyError(
            f"cannot load evaluation policy {path}: {error}"
        ) from error
    if not isinstance(decoded, dict) or not all(
        isinstance(key, str) for key in decoded
    ):
        raise EvaluationPolicyError("evaluation policy must be a TOML table")
    raw = cast(Mapping[str, object], decoded)
    required = {
        "schema_version",
        "policy_id",
        "policy_version",
        "evaluator_version",
        "temporal_mode",
        "matching_rule",
        "minimum_interval_iou",
        "point_bin_width_seconds",
        "execution_timeout_seconds",
        "require_post_cutoff_perturbation",
    }
    if set(raw) != required:
        raise EvaluationPolicyError(
            "evaluation policy keys differ; "
            f"missing={sorted(required - set(raw))}, "
            f"extra={sorted(set(raw) - required)}"
        )
    resolved = {
        "schema_version": _integer(raw, "schema_version"),
        "policy_id": _string(raw, "policy_id"),
        "policy_version": _integer(raw, "policy_version"),
        "evaluator_version": _string(raw, "evaluator_version"),
        "temporal_mode": _string(raw, "temporal_mode"),
        "matching_rule": _string(raw, "matching_rule"),
        "minimum_interval_iou": _number(raw, "minimum_interval_iou"),
        "point_bin_width_seconds": _integer(raw, "point_bin_width_seconds"),
        "execution_timeout_seconds": _number(raw, "execution_timeout_seconds"),
        "require_post_cutoff_perturbation": _boolean(
            raw, "require_post_cutoff_perturbation"
        ),
    }
    digest = hashlib.sha256(
        json.dumps(
            resolved,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")
    ).hexdigest()
    try:
        return EvaluationPolicy(
            schema_version=cast(int, resolved["schema_version"]),
            policy_id=cast(str, resolved["policy_id"]),
            policy_version=cast(int, resolved["policy_version"]),
            evaluator_version=cast(str, resolved["evaluator_version"]),
            temporal_mode=TemporalMode(cast(str, resolved["temporal_mode"])),
            matching_rule=cast(str, resolved["matching_rule"]),
            minimum_interval_iou=cast(float, resolved["minimum_interval_iou"]),
            point_bin_width_seconds=cast(int, resolved["point_bin_width_seconds"]),
            execution_timeout_seconds=cast(
                float, resolved["execution_timeout_seconds"]
            ),
            require_post_cutoff_perturbation=cast(
                bool, resolved["require_post_cutoff_perturbation"]
            ),
            config_sha256=digest,
        )
    except ValueError as error:
        raise EvaluationPolicyError(f"invalid evaluation policy: {error}") from error


def _string(section: Mapping[str, object], key: str) -> str:
    value = section[key]
    if not isinstance(value, str) or not value.strip():
        raise EvaluationPolicyError(f"{key} must be a non-empty string")
    return value


def _integer(section: Mapping[str, object], key: str) -> int:
    value = section[key]
    if isinstance(value, bool) or not isinstance(value, int):
        raise EvaluationPolicyError(f"{key} must be an integer")
    return value


def _number(section: Mapping[str, object], key: str) -> float:
    value = section[key]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise EvaluationPolicyError(f"{key} must be numeric")
    return float(value)


def _boolean(section: Mapping[str, object], key: str) -> bool:
    value = section[key]
    if not isinstance(value, bool):
        raise EvaluationPolicyError(f"{key} must be a boolean")
    return value
