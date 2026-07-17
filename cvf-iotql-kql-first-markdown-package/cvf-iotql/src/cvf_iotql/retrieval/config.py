"""Strict configuration for the leakage-safe pilot feedback index."""

from __future__ import annotations

import hashlib
import json
import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from cvf_iotql.compiler import CompiledRecordType, DatasetSplit
from cvf_iotql.domain._validation import require_non_empty, require_non_empty_items

DEFAULT_RETRIEVAL_CONFIG = Path("configs/baselines/rag-pilot.toml")


class RetrievalConfigurationError(ValueError):
    """Raised when a retrieval policy is missing, ambiguous, or unsafe."""


@dataclass(frozen=True, slots=True)
class RetrievalPolicy:
    """Complete deterministic policy for one feedback index and query."""

    schema_version: int
    policy_id: str
    policy_version: int
    index_id: str
    index_version: int
    corpus_record_type: CompiledRecordType
    corpus_split: DatasetSplit
    scorer_id: str
    token_pattern: str
    top_k: int
    minimum_score: float
    score_decimal_places: int
    exclude_current_episode: bool
    tie_break_order: tuple[str, ...]
    config_sha256: str

    def __post_init__(self) -> None:
        if self.schema_version != 1:
            raise ValueError("retrieval configuration schema_version must be 1")
        for field_name in ("policy_id", "index_id", "scorer_id", "token_pattern"):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        if min(self.policy_version, self.index_version, self.top_k) <= 0:
            raise ValueError("retrieval policy, index, and top_k must be positive")
        if not 0.0 <= self.minimum_score < 1.0:
            raise ValueError("minimum_score must be in [0, 1)")
        if not 0 <= self.score_decimal_places <= 15:
            raise ValueError("score_decimal_places must be between 0 and 15")
        try:
            re.compile(self.token_pattern)
        except re.error as error:
            raise ValueError(f"token_pattern is invalid: {error}") from error
        require_non_empty_items(self.tie_break_order, field_name="tie_break_order")
        if len(set(self.tie_break_order)) != len(self.tie_break_order):
            raise ValueError("tie_break_order must be unique")
        if self.policy_id == "pilot-feedback-retrieval-v1":
            frozen_values = (
                self.policy_version,
                self.index_id,
                self.index_version,
                self.corpus_record_type,
                self.corpus_split,
                self.scorer_id,
                self.token_pattern,
                self.top_k,
                self.minimum_score,
                self.score_decimal_places,
                self.exclude_current_episode,
                self.tie_break_order,
            )
            expected_values = (
                1,
                "pilot-reviewed-feedback-train-v1",
                1,
                CompiledRecordType.SFT,
                DatasetSplit.TRAIN,
                "lowercase-token-set-jaccard-v1",
                r"[A-Za-z][A-Za-z0-9_]*",
                2,
                0.0,
                12,
                True,
                ("score_desc", "episode_id_asc"),
            )
            if frozen_values != expected_values:
                raise ValueError(
                    "pilot-feedback-retrieval-v1 values are frozen by D-024"
                )
        _require_digest(self.config_sha256, field_name="config_sha256")


_EXPECTED_KEYS = {
    "schema_version",
    "policy_id",
    "policy_version",
    "index_id",
    "index_version",
    "corpus_record_type",
    "corpus_split",
    "scorer_id",
    "token_pattern",
    "top_k",
    "minimum_score",
    "score_decimal_places",
    "exclude_current_episode",
    "tie_break_order",
}


def load_retrieval_policy(
    path: Path = DEFAULT_RETRIEVAL_CONFIG,
) -> RetrievalPolicy:
    """Load one local policy without contacting a model or retrieval service."""
    try:
        data = path.read_bytes()
    except FileNotFoundError as error:
        raise RetrievalConfigurationError(
            f"retrieval configuration does not exist: {path}"
        ) from error
    except OSError as error:
        raise RetrievalConfigurationError(f"cannot read {path}: {error}") from error
    return parse_retrieval_policy(data)


def parse_retrieval_policy(data: bytes) -> RetrievalPolicy:
    """Strictly parse and canonically hash one retrieval policy."""
    try:
        decoded = tomllib.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise RetrievalConfigurationError(f"invalid retrieval TOML: {error}") from error
    raw = cast(Mapping[str, object], decoded)
    observed = set(raw)
    if observed != _EXPECTED_KEYS:
        missing = sorted(_EXPECTED_KEYS - observed)
        extra = sorted(observed - _EXPECTED_KEYS)
        raise RetrievalConfigurationError(
            f"retrieval configuration keys differ: missing={missing}, extra={extra}"
        )
    resolved: dict[str, object] = {
        "schema_version": _integer(raw, "schema_version"),
        "policy_id": _string(raw, "policy_id"),
        "policy_version": _integer(raw, "policy_version"),
        "index_id": _string(raw, "index_id"),
        "index_version": _integer(raw, "index_version"),
        "corpus_record_type": _string(raw, "corpus_record_type"),
        "corpus_split": _string(raw, "corpus_split"),
        "scorer_id": _string(raw, "scorer_id"),
        "token_pattern": _string(raw, "token_pattern"),
        "top_k": _integer(raw, "top_k"),
        "minimum_score": _number(raw, "minimum_score"),
        "score_decimal_places": _integer(raw, "score_decimal_places"),
        "exclude_current_episode": _boolean(raw, "exclude_current_episode"),
        "tie_break_order": list(_strings(raw, "tie_break_order")),
    }
    config_hash = hashlib.sha256(
        json.dumps(
            resolved, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode("utf-8")
    ).hexdigest()
    try:
        return RetrievalPolicy(
            schema_version=cast(int, resolved["schema_version"]),
            policy_id=cast(str, resolved["policy_id"]),
            policy_version=cast(int, resolved["policy_version"]),
            index_id=cast(str, resolved["index_id"]),
            index_version=cast(int, resolved["index_version"]),
            corpus_record_type=CompiledRecordType(
                cast(str, resolved["corpus_record_type"])
            ),
            corpus_split=DatasetSplit(cast(str, resolved["corpus_split"])),
            scorer_id=cast(str, resolved["scorer_id"]),
            token_pattern=cast(str, resolved["token_pattern"]),
            top_k=cast(int, resolved["top_k"]),
            minimum_score=cast(float, resolved["minimum_score"]),
            score_decimal_places=cast(int, resolved["score_decimal_places"]),
            exclude_current_episode=cast(bool, resolved["exclude_current_episode"]),
            tie_break_order=tuple(cast(list[str], resolved["tie_break_order"])),
            config_sha256=config_hash,
        )
    except ValueError as error:
        raise RetrievalConfigurationError(
            f"invalid retrieval configuration: {error}"
        ) from error


def _string(raw: Mapping[str, object], key: str) -> str:
    value = raw[key]
    if not isinstance(value, str) or not value.strip():
        raise RetrievalConfigurationError(f"{key} must be a non-empty string")
    return value


def _integer(raw: Mapping[str, object], key: str) -> int:
    value = raw[key]
    if isinstance(value, bool) or not isinstance(value, int):
        raise RetrievalConfigurationError(f"{key} must be an integer")
    return value


def _number(raw: Mapping[str, object], key: str) -> float:
    value = raw[key]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise RetrievalConfigurationError(f"{key} must be numeric")
    return float(value)


def _boolean(raw: Mapping[str, object], key: str) -> bool:
    value = raw[key]
    if not isinstance(value, bool):
        raise RetrievalConfigurationError(f"{key} must be a boolean")
    return value


def _strings(raw: Mapping[str, object], key: str) -> tuple[str, ...]:
    value = raw[key]
    if not isinstance(value, list) or not value:
        raise RetrievalConfigurationError(f"{key} must be a non-empty list")
    if any(not isinstance(item, str) or not item.strip() for item in value):
        raise RetrievalConfigurationError(f"{key} must contain non-empty strings")
    return tuple(cast(list[str], value))


def _require_digest(value: str, *, field_name: str) -> None:
    if len(value) != 64 or any(
        character not in "0123456789abcdef" for character in value
    ):
        raise ValueError(f"{field_name} must be a lowercase SHA-256 digest")
