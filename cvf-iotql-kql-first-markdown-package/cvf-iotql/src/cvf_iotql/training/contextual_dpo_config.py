"""Strict configuration for contextual and preservation-aware DPO."""

from __future__ import annotations

import hashlib
import json
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final, cast

from cvf_iotql.compiler import CompiledRecordType, DatasetSplit
from cvf_iotql.domain._validation import require_non_empty
from cvf_iotql.training.dpo_config import (
    DPOTrainingConfig,
    load_dpo_training_config,
)
from cvf_iotql.training.models import PreferencePairType

DEFAULT_12B_CONTEXTUAL_DPO_CONFIG: Final = Path(
    "configs/training/gemma4_12b_contextual_dpo_seed_14001.toml"
)


class ContextualDPOConfigurationError(ValueError):
    """Raised when a contextual-preference profile is incomplete or unsafe."""


@dataclass(frozen=True, slots=True)
class ContextualDPOTrainingConfig:
    """Contextual inclusion policy bound to one exact ordinary DPO profile."""

    schema_version: int
    training_id: str
    training_version: int
    method: str
    ordinary_dpo_config_path: Path
    ordinary_dpo_config: DPOTrainingConfig
    expected_ordinary_dpo_config_sha256: str
    train_artifact_path: Path | None
    expected_train_artifact_sha256: str | None
    expected_train_records_sha256: str | None
    expected_operational_projection_id: str | None
    expected_operational_projection_records_sha256: str | None
    expected_evaluator_contract_id: str | None
    expected_evaluator_contract_records_sha256: str | None
    contextual_enabled: bool
    allow_ordinary_baseline_mode: bool
    ordinary_baseline_mode_id: str
    allowed_split: DatasetSplit
    included_record_types: tuple[CompiledRecordType, ...]
    pair_types: tuple[PreferencePairType, ...]
    objective_id: str
    pair_type_weights: tuple[float, ...]
    expected_record_count: int
    expected_preference_count: int
    expected_preservation_count: int
    expected_transfer_count: int
    expected_contextual_dataset_sha256: str
    expected_framework_dataset_sha256: str
    expected_ordinary_dataset_sha256: str
    expected_code_sha256: str
    output_root: Path
    config_sha256: str

    def __post_init__(self) -> None:
        if self.schema_version not in {1, 2}:
            raise ValueError("contextual DPO schema_version must be 1 or 2")
        require_non_empty(self.training_id, field_name="training_id")
        if self.method != "contextual_preservation_dpo_qlora":
            raise ValueError("unsupported contextual DPO training identity")
        expected_training_id = (
            "gemma4-12b-contextual-preservation-dpo-"
            f"seed-{self.ordinary_dpo_config.seed}-v1"
            if self.schema_version == 1
            else "gemma4-12b-contextual-preservation-remediation-"
            f"seed-{self.ordinary_dpo_config.seed}-v2"
        )
        if self.training_id != expected_training_id:
            raise ValueError("contextual training ID differs from seed identity")
        if self.training_version != self.schema_version:
            raise ValueError("contextual training version differs from schema")
        for field_name in (
            "expected_ordinary_dpo_config_sha256",
            "expected_contextual_dataset_sha256",
            "expected_framework_dataset_sha256",
            "expected_ordinary_dataset_sha256",
            "expected_code_sha256",
            "config_sha256",
        ):
            _require_digest(getattr(self, field_name), field_name=field_name)
        isolated_values = (
            self.train_artifact_path,
            self.expected_train_artifact_sha256,
            self.expected_train_records_sha256,
            self.expected_operational_projection_id,
            self.expected_operational_projection_records_sha256,
            self.expected_evaluator_contract_id,
            self.expected_evaluator_contract_records_sha256,
        )
        if self.schema_version == 1:
            if any(item is not None for item in isolated_values):
                raise ValueError("legacy contextual profile cannot name split data")
        else:
            if any(item is None for item in isolated_values):
                raise ValueError(
                    "remediated contextual profile requires explicit train custody"
                )
            assert self.train_artifact_path is not None
            _require_relative(
                self.train_artifact_path, field_name="train_artifact_path"
            )
            for field_name in (
                "expected_train_artifact_sha256",
                "expected_train_records_sha256",
                "expected_operational_projection_records_sha256",
                "expected_evaluator_contract_records_sha256",
            ):
                value = getattr(self, field_name)
                assert isinstance(value, str)
                _require_digest(value, field_name=field_name)
            for field_name in (
                "expected_operational_projection_id",
                "expected_evaluator_contract_id",
            ):
                value = getattr(self, field_name)
                assert isinstance(value, str)
                require_non_empty(value, field_name=field_name)
        if (
            self.ordinary_dpo_config.config_sha256
            != self.expected_ordinary_dpo_config_sha256
        ):
            raise ValueError("ordinary DPO profile differs from contextual binding")
        if not self.allow_ordinary_baseline_mode:
            raise ValueError("contextual profile must permit exact ordinary reduction")
        expected_baseline_mode = (
            "exact-issue-014-ordinary-dpo-v1"
            if self.schema_version == 1
            else "isolated-operational-ordinary-dpo-v1"
        )
        if self.ordinary_baseline_mode_id != expected_baseline_mode:
            raise ValueError("ordinary baseline mode identity is unsupported")
        if self.allowed_split is not DatasetSplit.TRAIN:
            raise ValueError("contextual DPO can consume only the train split")
        if self.included_record_types != (
            CompiledRecordType.PREFERENCE,
            CompiledRecordType.TRANSFER,
            CompiledRecordType.PRESERVATION,
        ):
            raise ValueError("contextual record-type policy is unsupported")
        if self.pair_types != tuple(PreferencePairType):
            raise ValueError("contextual pair-type policy is unsupported")
        if self.objective_id != "equal-record-contextual-preservation-dpo-v1":
            raise ValueError("contextual objective identity is unsupported")
        if self.pair_type_weights != (1.0, 1.0, 1.0):
            raise ValueError("contextual pair-type weights must all equal 1.0")
        if (
            self.expected_record_count,
            self.expected_preference_count,
            self.expected_transfer_count,
            self.expected_preservation_count,
        ) != (9, 3, 3, 3):
            raise ValueError("contextual pilot requires three balanced pair triplets")
        if (
            self.expected_ordinary_dataset_sha256
            != self.ordinary_dpo_config.expected_preference_dataset_sha256
        ):
            raise ValueError("ordinary dataset hash differs from Issue 014 profile")
        _require_relative(
            self.ordinary_dpo_config_path,
            field_name="ordinary_dpo_config_path",
        )
        _require_relative(self.output_root, field_name="output_root")
        output_prefix = (
            "experiments/outputs/training/contextual/"
            if self.schema_version == 1
            else "experiments/outputs/training/remediation/contextual/"
        )
        expected_output_root = Path(
            f"{output_prefix}seed-{self.ordinary_dpo_config.seed}"
        )
        if self.output_root != expected_output_root:
            raise ValueError(
                "contextual output root must be separate by method and seed"
            )

    @property
    def seed(self) -> int:
        """Return the seed frozen by the referenced ordinary profile."""
        return self.ordinary_dpo_config.seed

    @property
    def max_steps(self) -> int:
        """Return the unchanged ordinary optimization ceiling."""
        return self.ordinary_dpo_config.max_steps


_ROOT_KEYS_V1 = {
    "schema_version",
    "training_id",
    "training_version",
    "method",
    "ordinary_dpo_config_path",
    "expected_ordinary_dpo_config_sha256",
    "contextual_enabled",
    "allow_ordinary_baseline_mode",
    "ordinary_baseline_mode_id",
    "allowed_split",
    "included_record_types",
    "pair_types",
    "objective_id",
    "pair_type_weights",
    "expected_record_count",
    "expected_preference_count",
    "expected_preservation_count",
    "expected_transfer_count",
    "expected_contextual_dataset_sha256",
    "expected_framework_dataset_sha256",
    "expected_ordinary_dataset_sha256",
    "expected_code_sha256",
    "output_root",
}
_ROOT_KEYS_V2 = _ROOT_KEYS_V1 | {
    "train_artifact_path",
    "expected_train_artifact_sha256",
    "expected_train_records_sha256",
    "expected_operational_projection_id",
    "expected_operational_projection_records_sha256",
    "expected_evaluator_contract_id",
    "expected_evaluator_contract_records_sha256",
}


def load_contextual_dpo_training_config(
    path: Path = DEFAULT_12B_CONTEXTUAL_DPO_CONFIG,
) -> ContextualDPOTrainingConfig:
    """Load one contextual profile and its exact ordinary-profile dependency."""
    try:
        data = path.read_bytes()
    except FileNotFoundError as error:
        raise ContextualDPOConfigurationError(
            f"contextual DPO configuration does not exist: {path}"
        ) from error
    except OSError as error:
        raise ContextualDPOConfigurationError(f"cannot read {path}: {error}") from error
    try:
        decoded = tomllib.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise ContextualDPOConfigurationError(
            f"invalid contextual DPO TOML: {error}"
        ) from error
    root = _mapping(decoded, location="root")
    ordinary_path = Path(_string(root, "ordinary_dpo_config_path", location="root"))
    try:
        ordinary = load_dpo_training_config(ordinary_path)
    except ValueError as error:
        raise ContextualDPOConfigurationError(
            f"invalid ordinary DPO dependency: {error}"
        ) from error
    return parse_contextual_dpo_training_config(data, ordinary=ordinary)


def parse_contextual_dpo_training_config(
    data: bytes,
    *,
    ordinary: DPOTrainingConfig,
) -> ContextualDPOTrainingConfig:
    """Parse and hash one contextual profile against an ordinary baseline."""
    try:
        decoded = tomllib.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise ContextualDPOConfigurationError(
            f"invalid contextual DPO TOML: {error}"
        ) from error
    root = _mapping(decoded, location="root")
    schema_version = _integer(root, "schema_version", location="root")
    root_keys = _ROOT_KEYS_V2 if schema_version == 2 else _ROOT_KEYS_V1
    _keys(root, root_keys, location="root")
    resolved = {key: root[key] for key in sorted(root_keys)}
    resolved["ordinary_dpo_config_sha256"] = ordinary.config_sha256
    config_hash = hashlib.sha256(_canonical_json_bytes(resolved)).hexdigest()
    try:
        return ContextualDPOTrainingConfig(
            schema_version=schema_version,
            training_id=_string(root, "training_id", location="root"),
            training_version=_integer(root, "training_version", location="root"),
            method=_string(root, "method", location="root"),
            ordinary_dpo_config_path=Path(
                _string(root, "ordinary_dpo_config_path", location="root")
            ),
            ordinary_dpo_config=ordinary,
            expected_ordinary_dpo_config_sha256=_string(
                root, "expected_ordinary_dpo_config_sha256", location="root"
            ),
            train_artifact_path=(
                None
                if schema_version == 1
                else Path(_string(root, "train_artifact_path", location="root"))
            ),
            expected_train_artifact_sha256=(
                None
                if schema_version == 1
                else _string(root, "expected_train_artifact_sha256", location="root")
            ),
            expected_train_records_sha256=(
                None
                if schema_version == 1
                else _string(root, "expected_train_records_sha256", location="root")
            ),
            expected_operational_projection_id=(
                None
                if schema_version == 1
                else _string(
                    root, "expected_operational_projection_id", location="root"
                )
            ),
            expected_operational_projection_records_sha256=(
                None
                if schema_version == 1
                else _string(
                    root,
                    "expected_operational_projection_records_sha256",
                    location="root",
                )
            ),
            expected_evaluator_contract_id=(
                None
                if schema_version == 1
                else _string(root, "expected_evaluator_contract_id", location="root")
            ),
            expected_evaluator_contract_records_sha256=(
                None
                if schema_version == 1
                else _string(
                    root,
                    "expected_evaluator_contract_records_sha256",
                    location="root",
                )
            ),
            contextual_enabled=_boolean(root, "contextual_enabled", location="root"),
            allow_ordinary_baseline_mode=_boolean(
                root, "allow_ordinary_baseline_mode", location="root"
            ),
            ordinary_baseline_mode_id=_string(
                root, "ordinary_baseline_mode_id", location="root"
            ),
            allowed_split=DatasetSplit(_string(root, "allowed_split", location="root")),
            included_record_types=tuple(
                CompiledRecordType(item)
                for item in _strings(root, "included_record_types", location="root")
            ),
            pair_types=tuple(
                PreferencePairType(item)
                for item in _strings(root, "pair_types", location="root")
            ),
            objective_id=_string(root, "objective_id", location="root"),
            pair_type_weights=_numbers(root, "pair_type_weights", location="root"),
            expected_record_count=_integer(
                root, "expected_record_count", location="root"
            ),
            expected_preference_count=_integer(
                root, "expected_preference_count", location="root"
            ),
            expected_preservation_count=_integer(
                root, "expected_preservation_count", location="root"
            ),
            expected_transfer_count=_integer(
                root, "expected_transfer_count", location="root"
            ),
            expected_contextual_dataset_sha256=_string(
                root, "expected_contextual_dataset_sha256", location="root"
            ),
            expected_framework_dataset_sha256=_string(
                root, "expected_framework_dataset_sha256", location="root"
            ),
            expected_ordinary_dataset_sha256=_string(
                root, "expected_ordinary_dataset_sha256", location="root"
            ),
            expected_code_sha256=_string(root, "expected_code_sha256", location="root"),
            output_root=Path(_string(root, "output_root", location="root")),
            config_sha256=config_hash,
        )
    except (ValueError, KeyError) as error:
        raise ContextualDPOConfigurationError(
            f"invalid contextual DPO configuration: {error}"
        ) from error


def resolved_contextual_dpo_run_sha256(
    config: ContextualDPOTrainingConfig,
    *,
    max_steps: int | None = None,
) -> str:
    """Hash the contextual profile plus one bounded smoke override."""
    effective_steps = config.max_steps if max_steps is None else max_steps
    if effective_steps <= 0 or effective_steps > config.max_steps:
        raise ContextualDPOConfigurationError(
            "max_steps override must be positive and no larger than the profile"
        )
    return hashlib.sha256(
        _canonical_json_bytes(
            {
                "source_config_sha256": config.config_sha256,
                "effective_max_steps": effective_steps,
                "contextual_enabled": config.contextual_enabled,
                "objective_id": config.objective_id,
            }
        )
    ).hexdigest()


def _canonical_json_bytes(value: object) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


def _mapping(value: object, *, location: str) -> Mapping[str, object]:
    if not isinstance(value, dict) or any(not isinstance(key, str) for key in value):
        raise ContextualDPOConfigurationError(f"{location} must be a TOML table")
    return cast(Mapping[str, object], value)


def _keys(raw: Mapping[str, object], expected: set[str], *, location: str) -> None:
    if set(raw) != expected:
        raise ContextualDPOConfigurationError(
            f"{location} keys differ: missing={sorted(expected - set(raw))}, "
            f"extra={sorted(set(raw) - expected)}"
        )


def _string(raw: Mapping[str, object], key: str, *, location: str) -> str:
    value = raw[key]
    if not isinstance(value, str) or not value.strip():
        raise ContextualDPOConfigurationError(
            f"{location}.{key} must be non-empty text"
        )
    return value


def _strings(raw: Mapping[str, object], key: str, *, location: str) -> tuple[str, ...]:
    value = raw[key]
    if not isinstance(value, list) or any(
        not isinstance(item, str) or not item.strip() for item in value
    ):
        raise ContextualDPOConfigurationError(
            f"{location}.{key} must be a list of non-empty text"
        )
    return tuple(cast(list[str], value))


def _numbers(
    raw: Mapping[str, object], key: str, *, location: str
) -> tuple[float, ...]:
    value = raw[key]
    if not isinstance(value, list) or any(
        isinstance(item, bool) or not isinstance(item, (int, float)) for item in value
    ):
        raise ContextualDPOConfigurationError(
            f"{location}.{key} must be a list of numbers"
        )
    return tuple(float(item) for item in cast(list[int | float], value))


def _integer(raw: Mapping[str, object], key: str, *, location: str) -> int:
    value = raw[key]
    if isinstance(value, bool) or not isinstance(value, int):
        raise ContextualDPOConfigurationError(f"{location}.{key} must be an integer")
    return value


def _boolean(raw: Mapping[str, object], key: str, *, location: str) -> bool:
    value = raw[key]
    if not isinstance(value, bool):
        raise ContextualDPOConfigurationError(f"{location}.{key} must be a boolean")
    return value


def _require_digest(value: str, *, field_name: str) -> None:
    if len(value) != 64 or any(
        character not in "0123456789abcdef" for character in value
    ):
        raise ValueError(f"{field_name} must be a lowercase SHA-256 digest")


def _require_relative(path: Path, *, field_name: str) -> None:
    if path.is_absolute() or ".." in path.parts:
        raise ValueError(f"{field_name} must be repository-relative")
