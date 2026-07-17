"""Strict configuration for deterministic feedback compilation."""

from __future__ import annotations

import hashlib
import json
import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final, cast

from cvf_iotql.compiler.models import CompiledRecordType, DatasetSplit
from cvf_iotql.generation import ScenarioFamily

DEFAULT_COMPILER_CONFIG: Final = Path("configs/feedback/compiler-pilot.toml")
DEFAULT_COMPILED_ROOT: Final = Path("data/compiled")


class CompilerConfigurationError(ValueError):
    """Raised when compiler configuration is missing, malformed, or ambiguous."""


@dataclass(frozen=True, slots=True)
class CompilerConfig:
    """Frozen compiler identity, inputs, coverage, and split policy."""

    schema_version: int
    compiler_id: str
    compiler_version: int
    dataset_id: str
    dataset_version: int
    feedback_catalog_path: Path
    feedback_catalog_id: str
    feedback_catalog_sha256: str
    feedback_policy_path: Path
    feedback_policy_id: str
    feedback_policy_sha256: str
    split_policy_id: str
    split_policy_version: int
    requested_mutation_codes: tuple[str, ...]
    record_types: tuple[CompiledRecordType, ...]
    scenario_splits: tuple[tuple[ScenarioFamily, DatasetSplit], ...]
    cross_split_similarity_threshold: float
    syntax_repair_study: bool

    def __post_init__(self) -> None:
        if self.schema_version != 1:
            raise ValueError("compiler config schema_version must be 1")
        for field_name in (
            "compiler_id",
            "dataset_id",
            "feedback_catalog_id",
            "feedback_policy_id",
            "split_policy_id",
        ):
            value = getattr(self, field_name)
            if not value.strip():
                raise ValueError(f"{field_name} must be non-empty")
        if re.fullmatch(r"[a-z0-9][a-z0-9._-]*", self.dataset_id) is None:
            raise ValueError("dataset_id must be a path-safe lowercase identifier")
        if (
            min(
                self.compiler_version,
                self.dataset_version,
                self.split_policy_version,
            )
            <= 0
        ):
            raise ValueError("compiler, dataset, and split versions must be positive")
        for field_name in ("feedback_catalog_sha256", "feedback_policy_sha256"):
            _require_digest(getattr(self, field_name), field_name=field_name)
        if not self.requested_mutation_codes:
            raise ValueError("requested_mutation_codes must be non-empty")
        if len(set(self.requested_mutation_codes)) != len(
            self.requested_mutation_codes
        ):
            raise ValueError("requested mutation codes must be unique")
        if any(
            re.fullmatch(r"QD-[0-9]{2}", code) is None
            for code in self.requested_mutation_codes
        ):
            raise ValueError("requested mutation codes must use QD-NN format")
        if set(self.record_types) != set(CompiledRecordType) or len(
            self.record_types
        ) != len(CompiledRecordType):
            raise ValueError("record_types must contain every supported type once")
        families = tuple(family for family, _ in self.scenario_splits)
        if set(families) != set(ScenarioFamily) or len(families) != len(ScenarioFamily):
            raise ValueError("scenario_splits must map every pilot family once")
        if not 0.0 < self.cross_split_similarity_threshold <= 1.0:
            raise ValueError("cross_split_similarity_threshold must be in (0, 1]")
        if self.syntax_repair_study:
            raise ValueError("Issue 010 does not permit syntax-repair records")

    def split_for(self, family: ScenarioFamily) -> DatasetSplit:
        """Return the frozen split for a source scenario family."""
        return dict(self.scenario_splits)[family]


def load_compiler_config(path: str | Path = DEFAULT_COMPILER_CONFIG) -> CompilerConfig:
    """Load one strict local TOML compiler configuration."""
    config_path = Path(path)
    try:
        with config_path.open("rb") as stream:
            decoded = tomllib.load(stream)
    except FileNotFoundError as error:
        raise CompilerConfigurationError(
            f"compiler configuration does not exist: {config_path}"
        ) from error
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise CompilerConfigurationError(
            f"cannot load compiler configuration {config_path}: {error}"
        ) from error
    return parse_compiler_config(decoded)


def parse_compiler_config(raw: Mapping[str, object]) -> CompilerConfig:
    """Validate an already-decoded compiler configuration."""
    _keys(
        raw,
        {
            "schema_version",
            "compiler_id",
            "compiler_version",
            "dataset_id",
            "dataset_version",
            "feedback_catalog_path",
            "feedback_catalog_id",
            "feedback_catalog_sha256",
            "feedback_policy_path",
            "feedback_policy_id",
            "feedback_policy_sha256",
            "split_policy_id",
            "split_policy_version",
            "requested_mutation_codes",
            "record_types",
            "cross_split_similarity_threshold",
            "syntax_repair_study",
            "scenario_splits",
        },
        location="root",
    )
    splits = _mapping(raw["scenario_splits"], location="scenario_splits")
    expected_families = {family.value for family in ScenarioFamily}
    _keys(splits, expected_families, location="scenario_splits")
    try:
        return CompilerConfig(
            schema_version=_integer(raw, "schema_version", location="root"),
            compiler_id=_string(raw, "compiler_id", location="root"),
            compiler_version=_integer(raw, "compiler_version", location="root"),
            dataset_id=_string(raw, "dataset_id", location="root"),
            dataset_version=_integer(raw, "dataset_version", location="root"),
            feedback_catalog_path=Path(
                _string(raw, "feedback_catalog_path", location="root")
            ),
            feedback_catalog_id=_string(raw, "feedback_catalog_id", location="root"),
            feedback_catalog_sha256=_string(
                raw, "feedback_catalog_sha256", location="root"
            ),
            feedback_policy_path=Path(
                _string(raw, "feedback_policy_path", location="root")
            ),
            feedback_policy_id=_string(raw, "feedback_policy_id", location="root"),
            feedback_policy_sha256=_string(
                raw, "feedback_policy_sha256", location="root"
            ),
            split_policy_id=_string(raw, "split_policy_id", location="root"),
            split_policy_version=_integer(raw, "split_policy_version", location="root"),
            requested_mutation_codes=_strings(
                raw["requested_mutation_codes"],
                location="requested_mutation_codes",
            ),
            record_types=tuple(
                CompiledRecordType(value)
                for value in _strings(raw["record_types"], location="record_types")
            ),
            scenario_splits=tuple(
                (
                    family,
                    DatasetSplit(
                        _string(splits, family.value, location="scenario_splits")
                    ),
                )
                for family in ScenarioFamily
            ),
            cross_split_similarity_threshold=_number(
                raw, "cross_split_similarity_threshold", location="root"
            ),
            syntax_repair_study=_boolean(raw, "syntax_repair_study", location="root"),
        )
    except ValueError as error:
        raise CompilerConfigurationError(str(error)) from error


def compiler_config_sha256(config: CompilerConfig) -> str:
    """Hash the semantic compiler configuration independent of TOML formatting."""
    payload = {
        "schema_version": config.schema_version,
        "compiler_id": config.compiler_id,
        "compiler_version": config.compiler_version,
        "dataset_id": config.dataset_id,
        "dataset_version": config.dataset_version,
        "feedback_catalog_path": config.feedback_catalog_path.as_posix(),
        "feedback_catalog_id": config.feedback_catalog_id,
        "feedback_catalog_sha256": config.feedback_catalog_sha256,
        "feedback_policy_path": config.feedback_policy_path.as_posix(),
        "feedback_policy_id": config.feedback_policy_id,
        "feedback_policy_sha256": config.feedback_policy_sha256,
        "split_policy_id": config.split_policy_id,
        "split_policy_version": config.split_policy_version,
        "requested_mutation_codes": list(config.requested_mutation_codes),
        "record_types": [item.value for item in config.record_types],
        "scenario_splits": {
            family.value: split.value for family, split in config.scenario_splits
        },
        "cross_split_similarity_threshold": config.cross_split_similarity_threshold,
        "syntax_repair_study": config.syntax_repair_study,
    }
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _keys(value: Mapping[str, object], expected: set[str], *, location: str) -> None:
    missing = sorted(expected - set(value))
    extra = sorted(set(value) - expected)
    if missing or extra:
        raise CompilerConfigurationError(
            f"{location} keys differ; missing={missing}, extra={extra}"
        )


def _mapping(value: object, *, location: str) -> Mapping[str, object]:
    if not isinstance(value, Mapping) or not all(isinstance(key, str) for key in value):
        raise CompilerConfigurationError(f"{location} must be a table")
    return cast(Mapping[str, object], value)


def _string(value: Mapping[str, object], key: str, *, location: str) -> str:
    item = value[key]
    if not isinstance(item, str) or not item.strip():
        raise CompilerConfigurationError(f"{location}.{key} must be non-empty")
    return item


def _integer(value: Mapping[str, object], key: str, *, location: str) -> int:
    item = value[key]
    if isinstance(item, bool) or not isinstance(item, int):
        raise CompilerConfigurationError(f"{location}.{key} must be an integer")
    return item


def _number(value: Mapping[str, object], key: str, *, location: str) -> float:
    item = value[key]
    if isinstance(item, bool) or not isinstance(item, int | float):
        raise CompilerConfigurationError(f"{location}.{key} must be numeric")
    return float(item)


def _boolean(value: Mapping[str, object], key: str, *, location: str) -> bool:
    item = value[key]
    if not isinstance(item, bool):
        raise CompilerConfigurationError(f"{location}.{key} must be boolean")
    return item


def _strings(value: object, *, location: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not value:
        raise CompilerConfigurationError(f"{location} must be a non-empty list")
    if any(not isinstance(item, str) or not item.strip() for item in value):
        raise CompilerConfigurationError(f"{location} must contain non-empty strings")
    return tuple(cast(list[str], value))


def _require_digest(value: str, *, field_name: str) -> None:
    if len(value) != 64 or any(
        character not in "0123456789abcdef" for character in value
    ):
        raise ValueError(f"{field_name} must be a lowercase SHA-256 digest")
