"""Typed loading and validation for the bootstrap's local TOML configuration."""

from __future__ import annotations

import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath
from typing import Final, Literal, cast

Backend = Literal["kql"]

DEFAULT_CONFIG_PATH: Final = Path("configs/default.toml")
_SCHEMA_VERSION: Final = 1
_PROJECT_NAME: Final = "CVF-IoTQL"


class ConfigurationError(ValueError):
    """Raised when a local project configuration is missing or unsafe."""


@dataclass(frozen=True, slots=True)
class LocalConfig:
    """Validated settings available during the repository bootstrap."""

    schema_version: int
    project_name: str
    backend: Backend
    synthetic_data_only: bool
    generated_data_root: Path


def load_config(path: str | Path = DEFAULT_CONFIG_PATH) -> LocalConfig:
    """Load and validate a TOML configuration without changing local state."""
    config_path = Path(path)
    try:
        with config_path.open("rb") as stream:
            raw_config = tomllib.load(stream)
    except FileNotFoundError as error:
        raise ConfigurationError(f"file does not exist: {config_path}") from error
    except OSError as error:
        detail = error.strerror or type(error).__name__
        raise ConfigurationError(f"cannot read {config_path}: {detail}") from error
    except tomllib.TOMLDecodeError as error:
        raise ConfigurationError(f"invalid TOML in {config_path}: {error}") from error

    return parse_config(raw_config)


def parse_config(raw_config: Mapping[str, object]) -> LocalConfig:
    """Validate an already parsed bootstrap configuration."""
    _check_keys(
        raw_config,
        location="root",
        required={"schema_version", "project", "research", "data"},
    )
    schema_version = _required_int(raw_config, "schema_version", location="root")
    if schema_version != _SCHEMA_VERSION:
        raise ConfigurationError(
            f"root.schema_version must be {_SCHEMA_VERSION}, got {schema_version}"
        )

    project = _required_section(raw_config, "project", location="root")
    _check_keys(project, location="project", required={"name"})
    project_name = _required_string(project, "name", location="project")
    if project_name != _PROJECT_NAME:
        raise ConfigurationError(
            f"project.name must be {_PROJECT_NAME!r}, got {project_name!r}"
        )

    research = _required_section(raw_config, "research", location="root")
    _check_keys(
        research,
        location="research",
        required={"backend", "synthetic_data_only"},
    )
    backend_value = _required_string(research, "backend", location="research")
    if backend_value != "kql":
        raise ConfigurationError(
            "research.backend must be 'kql' during the KQL-first study"
        )
    backend = cast(Backend, backend_value)

    synthetic_data_only = _required_bool(
        research, "synthetic_data_only", location="research"
    )
    if not synthetic_data_only:
        raise ConfigurationError(
            "research.synthetic_data_only must be true during repository bootstrap"
        )

    data = _required_section(raw_config, "data", location="root")
    _check_keys(data, location="data", required={"generated_root"})
    generated_root_value = _required_string(data, "generated_root", location="data")
    generated_data_root = _local_relative_path(
        generated_root_value, location="data.generated_root"
    )

    return LocalConfig(
        schema_version=schema_version,
        project_name=project_name,
        backend=backend,
        synthetic_data_only=synthetic_data_only,
        generated_data_root=generated_data_root,
    )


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
        raise ConfigurationError(f"{location} is missing fields: {', '.join(missing)}")
    if unknown:
        raise ConfigurationError(f"{location} has unknown fields: {', '.join(unknown)}")


def _required_section(
    section: Mapping[str, object], key: str, *, location: str
) -> Mapping[str, object]:
    value = section[key]
    if not isinstance(value, Mapping):
        raise ConfigurationError(f"{location}.{key} must be a TOML table")
    return cast(Mapping[str, object], value)


def _required_string(section: Mapping[str, object], key: str, *, location: str) -> str:
    value = section[key]
    if not isinstance(value, str) or not value.strip():
        raise ConfigurationError(f"{location}.{key} must be a non-empty string")
    return value


def _required_bool(section: Mapping[str, object], key: str, *, location: str) -> bool:
    value = section[key]
    if not isinstance(value, bool):
        raise ConfigurationError(f"{location}.{key} must be a boolean")
    return value


def _required_int(section: Mapping[str, object], key: str, *, location: str) -> int:
    value = section[key]
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigurationError(f"{location}.{key} must be an integer")
    return value


def _local_relative_path(value: str, *, location: str) -> Path:
    path = Path(value)
    windows_path = PureWindowsPath(value)
    is_parent_traversal = ".." in path.parts or ".." in windows_path.parts
    if (
        path.is_absolute()
        or windows_path.is_absolute()
        or path == Path(".")
        or value.startswith("~")
        or "://" in value
        or is_parent_traversal
    ):
        raise ConfigurationError(f"{location} must be a repository-relative local path")
    return path
