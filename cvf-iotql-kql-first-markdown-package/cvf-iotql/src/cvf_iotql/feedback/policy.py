"""Strict loading and hashing for the pilot feedback annotation policy."""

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

DEFAULT_FEEDBACK_POLICY: Final = Path("configs/feedback/pilot.toml")


class FeedbackPolicyError(ValueError):
    """Raised when the feedback annotation policy is absent or malformed."""


@dataclass(frozen=True, slots=True)
class FeedbackPolicy:
    """Frozen behavior-affecting gates for annotation and release."""

    schema_version: int
    policy_id: str
    policy_version: int
    minimum_release_confidence: float
    required_independent_reviews: int
    require_human_authored_scope: bool
    require_malicious_preservation_case: bool
    allow_abstention_target: bool
    require_human_adjudicator: bool
    config_sha256: str

    def __post_init__(self) -> None:
        if self.schema_version != 1:
            raise ValueError("feedback policy schema_version must be 1")
        require_non_empty(self.policy_id, field_name="policy_id")
        if self.policy_version <= 0:
            raise ValueError("policy_version must be positive")
        if not isfinite(self.minimum_release_confidence) or not (
            0.0 <= self.minimum_release_confidence <= 1.0
        ):
            raise ValueError("minimum_release_confidence must be in [0, 1]")
        if self.required_independent_reviews < 2:
            raise ValueError("required_independent_reviews must be at least 2")
        if len(self.config_sha256) != 64 or any(
            character not in "0123456789abcdef" for character in self.config_sha256
        ):
            raise ValueError("config_sha256 must be a lowercase SHA-256 digest")


def load_feedback_policy(path: Path = DEFAULT_FEEDBACK_POLICY) -> FeedbackPolicy:
    """Load an exact TOML policy and hash canonical resolved values."""
    try:
        with path.open("rb") as stream:
            decoded = tomllib.load(stream)
    except FileNotFoundError as error:
        raise FeedbackPolicyError(f"feedback policy does not exist: {path}") from error
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise FeedbackPolicyError(
            f"cannot load feedback policy {path}: {error}"
        ) from error
    if not isinstance(decoded, dict) or not all(
        isinstance(key, str) for key in decoded
    ):
        raise FeedbackPolicyError("feedback policy must be a TOML table")
    raw = cast(Mapping[str, object], decoded)
    required = {
        "schema_version",
        "policy_id",
        "policy_version",
        "minimum_release_confidence",
        "required_independent_reviews",
        "require_human_authored_scope",
        "require_malicious_preservation_case",
        "allow_abstention_target",
        "require_human_adjudicator",
    }
    if set(raw) != required:
        raise FeedbackPolicyError(
            "feedback policy keys differ; "
            f"missing={sorted(required - set(raw))}, "
            f"extra={sorted(set(raw) - required)}"
        )
    resolved = {
        "schema_version": _integer(raw, "schema_version"),
        "policy_id": _string(raw, "policy_id"),
        "policy_version": _integer(raw, "policy_version"),
        "minimum_release_confidence": _number(raw, "minimum_release_confidence"),
        "required_independent_reviews": _integer(raw, "required_independent_reviews"),
        "require_human_authored_scope": _boolean(raw, "require_human_authored_scope"),
        "require_malicious_preservation_case": _boolean(
            raw, "require_malicious_preservation_case"
        ),
        "allow_abstention_target": _boolean(raw, "allow_abstention_target"),
        "require_human_adjudicator": _boolean(raw, "require_human_adjudicator"),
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
        return FeedbackPolicy(
            schema_version=cast(int, resolved["schema_version"]),
            policy_id=cast(str, resolved["policy_id"]),
            policy_version=cast(int, resolved["policy_version"]),
            minimum_release_confidence=cast(
                float, resolved["minimum_release_confidence"]
            ),
            required_independent_reviews=cast(
                int, resolved["required_independent_reviews"]
            ),
            require_human_authored_scope=cast(
                bool, resolved["require_human_authored_scope"]
            ),
            require_malicious_preservation_case=cast(
                bool, resolved["require_malicious_preservation_case"]
            ),
            allow_abstention_target=cast(bool, resolved["allow_abstention_target"]),
            require_human_adjudicator=cast(bool, resolved["require_human_adjudicator"]),
            config_sha256=digest,
        )
    except ValueError as error:
        raise FeedbackPolicyError(f"invalid feedback policy: {error}") from error


def _string(section: Mapping[str, object], key: str) -> str:
    value = section[key]
    if not isinstance(value, str) or not value.strip():
        raise FeedbackPolicyError(f"{key} must be a non-empty string")
    return value


def _integer(section: Mapping[str, object], key: str) -> int:
    value = section[key]
    if isinstance(value, bool) or not isinstance(value, int):
        raise FeedbackPolicyError(f"{key} must be an integer")
    return value


def _number(section: Mapping[str, object], key: str) -> float:
    value = section[key]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise FeedbackPolicyError(f"{key} must be numeric")
    return float(value)


def _boolean(section: Mapping[str, object], key: str) -> bool:
    value = section[key]
    if not isinstance(value, bool):
        raise FeedbackPolicyError(f"{key} must be a boolean")
    return value
