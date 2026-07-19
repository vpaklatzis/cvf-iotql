"""Fail-closed behavior-aware selector use and seed-reporting custody."""

from __future__ import annotations

import hashlib
import json
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import cast

from cvf_iotql.compiler import DatasetSplit
from cvf_iotql.domain._validation import require_non_empty

DEFAULT_BEHAVIOR_AWARE_SELECTOR_USE_POLICY = Path(
    "configs/evaluation/behavior-aware-selector-use-custody-v1.toml"
)


class SelectorCustodyError(ValueError):
    """Raised when selector use or seed reporting violates preregistration."""


class BehaviorAwareSelectorUse(StrEnum):
    """Every permitted or expressly prohibited behavior-aware-selector use."""

    ENGINEERING_TRAIN_VALIDATION_DIAGNOSTIC = "engineering_train_validation_diagnostic"
    FINAL_TEST_CANDIDATE_SELECTION = "final_test_candidate_selection"
    SCIENTIFIC_CHECKPOINT_SELECTION = "scientific_checkpoint_selection"
    EARLY_STOPPING = "early_stopping"
    HYPERPARAMETER_SELECTION = "hyperparameter_selection"
    REPORTED_SEED_SELECTION = "reported_seed_selection"
    PREREGISTERED_SEED_SUPPRESSION = "preregistered_seed_suppression"
    FINAL_TEST_RESPONSE_REPAIR = "final_test_response_repair"
    FINAL_TEST_RESPONSE_REPLACEMENT = "final_test_response_replacement"
    POST_HOC_FINAL_TEST_CANDIDATE_SUBSTITUTION = (
        "post_hoc_final_test_candidate_substitution"
    )


_EXPECTED_PROHIBITED_USES = (
    BehaviorAwareSelectorUse.FINAL_TEST_CANDIDATE_SELECTION,
    BehaviorAwareSelectorUse.SCIENTIFIC_CHECKPOINT_SELECTION,
    BehaviorAwareSelectorUse.EARLY_STOPPING,
    BehaviorAwareSelectorUse.HYPERPARAMETER_SELECTION,
    BehaviorAwareSelectorUse.REPORTED_SEED_SELECTION,
    BehaviorAwareSelectorUse.PREREGISTERED_SEED_SUPPRESSION,
    BehaviorAwareSelectorUse.FINAL_TEST_RESPONSE_REPAIR,
    BehaviorAwareSelectorUse.FINAL_TEST_RESPONSE_REPLACEMENT,
    BehaviorAwareSelectorUse.POST_HOC_FINAL_TEST_CANDIDATE_SUBSTITUTION,
)


@dataclass(frozen=True, slots=True)
class BehaviorAwareSelectorUsePolicy:
    """Machine-readable custody boundary for the development-only selector."""

    schema_version: int
    policy_id: str
    policy_version: int
    allowed_source_splits: tuple[DatasetSplit, ...]
    allowed_uses: tuple[BehaviorAwareSelectorUse, ...]
    prohibited_uses: tuple[BehaviorAwareSelectorUse, ...]
    all_preregistered_seeds_must_be_reported: bool
    future_use_requires_new_preregistration: bool
    config_sha256: str

    def __post_init__(self) -> None:
        if self.schema_version != 1 or self.policy_version != 1:
            raise ValueError("selector use policy schema and version must be 1")
        if self.policy_id != "behavior-aware-selector-use-custody-v1":
            raise ValueError("selector use policy identity differs")
        require_non_empty(self.policy_id, field_name="policy_id")
        if self.allowed_source_splits != (
            DatasetSplit.TRAIN,
            DatasetSplit.VALIDATION,
        ):
            raise ValueError(
                "behavior-aware selector must remain train/validation only"
            )
        if self.allowed_uses != (
            BehaviorAwareSelectorUse.ENGINEERING_TRAIN_VALIDATION_DIAGNOSTIC,
        ):
            raise ValueError("selector allowed uses differ")
        if self.prohibited_uses != _EXPECTED_PROHIBITED_USES:
            raise ValueError("selector prohibited uses differ")
        if (
            not self.all_preregistered_seeds_must_be_reported
            or not self.future_use_requires_new_preregistration
        ):
            raise ValueError("selector seed or future-use custody differs")
        _require_digest(self.config_sha256, field_name="config_sha256")


def load_behavior_aware_selector_use_policy(
    path: Path = DEFAULT_BEHAVIOR_AWARE_SELECTOR_USE_POLICY,
) -> BehaviorAwareSelectorUsePolicy:
    """Load the strict selector-use policy and hash resolved semantics."""
    try:
        data = path.read_bytes()
    except OSError as error:
        raise SelectorCustodyError(
            f"cannot read selector use policy: {error}"
        ) from error
    try:
        raw = cast(Mapping[str, object], tomllib.loads(data.decode("utf-8")))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise SelectorCustodyError(f"invalid selector use policy: {error}") from error
    expected_keys = {
        "schema_version",
        "policy_id",
        "policy_version",
        "allowed_source_splits",
        "allowed_uses",
        "prohibited_uses",
        "all_preregistered_seeds_must_be_reported",
        "future_use_requires_new_preregistration",
    }
    if set(raw) != expected_keys:
        raise SelectorCustodyError("selector use policy keys differ")
    resolved: dict[str, object] = {
        "schema_version": _integer(raw, "schema_version"),
        "policy_id": _text(raw, "policy_id"),
        "policy_version": _integer(raw, "policy_version"),
        "allowed_source_splits": list(_texts(raw, "allowed_source_splits")),
        "allowed_uses": list(_texts(raw, "allowed_uses")),
        "prohibited_uses": list(_texts(raw, "prohibited_uses")),
        "all_preregistered_seeds_must_be_reported": _boolean(
            raw, "all_preregistered_seeds_must_be_reported"
        ),
        "future_use_requires_new_preregistration": _boolean(
            raw, "future_use_requires_new_preregistration"
        ),
    }
    config_sha256 = hashlib.sha256(_canonical_json_bytes(resolved)).hexdigest()
    try:
        return BehaviorAwareSelectorUsePolicy(
            schema_version=cast(int, resolved["schema_version"]),
            policy_id=cast(str, resolved["policy_id"]),
            policy_version=cast(int, resolved["policy_version"]),
            allowed_source_splits=tuple(
                DatasetSplit(value)
                for value in cast(list[str], resolved["allowed_source_splits"])
            ),
            allowed_uses=tuple(
                BehaviorAwareSelectorUse(value)
                for value in cast(list[str], resolved["allowed_uses"])
            ),
            prohibited_uses=tuple(
                BehaviorAwareSelectorUse(value)
                for value in cast(list[str], resolved["prohibited_uses"])
            ),
            all_preregistered_seeds_must_be_reported=cast(
                bool, resolved["all_preregistered_seeds_must_be_reported"]
            ),
            future_use_requires_new_preregistration=cast(
                bool, resolved["future_use_requires_new_preregistration"]
            ),
            config_sha256=config_sha256,
        )
    except ValueError as error:
        raise SelectorCustodyError(f"invalid selector use policy: {error}") from error


def require_behavior_aware_selector_use(
    policy: BehaviorAwareSelectorUsePolicy,
    *,
    requested_use: BehaviorAwareSelectorUse,
    source_split: DatasetSplit,
) -> None:
    """Authorize only the declared train/validation engineering diagnostic."""
    if requested_use in policy.prohibited_uses:
        raise SelectorCustodyError(
            f"behavior-aware selector use is prohibited: {requested_use.value}"
        )
    if requested_use not in policy.allowed_uses:
        raise SelectorCustodyError(
            f"behavior-aware selector use is not declared: {requested_use.value}"
        )
    if source_split not in policy.allowed_source_splits:
        raise SelectorCustodyError(
            "behavior-aware selector source split must be train or validation"
        )


def require_complete_seed_reporting(
    policy: BehaviorAwareSelectorUsePolicy,
    *,
    preregistered_seeds: Sequence[int],
    reported_seeds: Sequence[int],
) -> None:
    """Reject selection, suppression, duplication, or omission of frozen seeds."""
    expected = tuple(preregistered_seeds)
    observed = tuple(reported_seeds)
    if any(seed < 0 for seed in (*expected, *observed)):
        raise SelectorCustodyError("reported seeds must be non-negative")
    if len(set(expected)) != len(expected) or len(set(observed)) != len(observed):
        raise SelectorCustodyError("reported seeds must be unique")
    if policy.all_preregistered_seeds_must_be_reported and observed != expected:
        raise SelectorCustodyError(
            "all preregistered seeds must be reported in frozen order"
        )


def _canonical_json_bytes(value: Mapping[str, object]) -> bytes:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")


def _text(raw: Mapping[str, object], key: str) -> str:
    value = raw.get(key)
    if not isinstance(value, str) or not value:
        raise SelectorCustodyError(f"{key} must be non-empty text")
    return value


def _texts(raw: Mapping[str, object], key: str) -> tuple[str, ...]:
    value = raw.get(key)
    if not isinstance(value, list) or any(
        not isinstance(item, str) or not item for item in value
    ):
        raise SelectorCustodyError(f"{key} must be a text list")
    return tuple(cast(list[str], value))


def _integer(raw: Mapping[str, object], key: str) -> int:
    value = raw.get(key)
    if isinstance(value, bool) or not isinstance(value, int):
        raise SelectorCustodyError(f"{key} must be an integer")
    return value


def _boolean(raw: Mapping[str, object], key: str) -> bool:
    value = raw.get(key)
    if not isinstance(value, bool):
        raise SelectorCustodyError(f"{key} must be a boolean")
    return value


def _require_digest(value: str, *, field_name: str) -> None:
    if len(value) != 64 or any(
        character not in "0123456789abcdef" for character in value
    ):
        raise ValueError(f"{field_name} must be a lowercase SHA-256 digest")
