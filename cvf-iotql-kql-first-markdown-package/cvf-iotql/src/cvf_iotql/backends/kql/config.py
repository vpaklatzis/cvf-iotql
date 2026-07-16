"""Strict local-only configuration for the Kusto emulator harness."""

from __future__ import annotations

import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath
from typing import Final
from urllib.parse import SplitResult, urlsplit

DEFAULT_KUSTO_CONFIG: Final = Path("configs/backends/kusto.toml")
IDENTIFIER_PATTERN: Final = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,62}\Z")
_SCHEMA_VERSION: Final = 1
_LOOPBACK_HOSTS: Final = frozenset({"127.0.0.1", "localhost", "::1"})


class KustoConfigurationError(ValueError):
    """Raised when emulator configuration is malformed or unsafe."""


@dataclass(frozen=True, slots=True)
class KustoSettings:
    """Resolved settings for one local emulator endpoint."""

    schema_version: int
    endpoint: str
    database: str
    request_timeout_seconds: float
    startup_timeout_seconds: float
    health_poll_seconds: float
    compose_file: Path
    schema_scripts_dir: Path
    fixture_manifest: Path


def load_kusto_settings(path: str | Path = DEFAULT_KUSTO_CONFIG) -> KustoSettings:
    """Load strict emulator settings without contacting Docker or Kusto."""
    config_path = Path(path)
    try:
        with config_path.open("rb") as stream:
            raw_config = tomllib.load(stream)
    except FileNotFoundError as error:
        raise KustoConfigurationError(f"file does not exist: {config_path}") from error
    except OSError as error:
        detail = error.strerror or type(error).__name__
        raise KustoConfigurationError(
            f"cannot read Kusto configuration {config_path}: {detail}"
        ) from error
    except tomllib.TOMLDecodeError as error:
        raise KustoConfigurationError(
            f"invalid TOML in Kusto configuration {config_path}: {error}"
        ) from error

    return parse_kusto_settings(raw_config)


def parse_kusto_settings(raw_config: Mapping[str, object]) -> KustoSettings:
    """Validate an already parsed emulator configuration."""
    required = {
        "schema_version",
        "endpoint",
        "database",
        "request_timeout_seconds",
        "startup_timeout_seconds",
        "health_poll_seconds",
        "compose_file",
        "schema_scripts_dir",
        "fixture_manifest",
    }
    _check_keys(raw_config, required)

    schema_version = _required_int(raw_config, "schema_version")
    if schema_version != _SCHEMA_VERSION:
        raise KustoConfigurationError(
            f"schema_version must be {_SCHEMA_VERSION}, got {schema_version}"
        )

    endpoint = _validate_endpoint(_required_string(raw_config, "endpoint"))
    database = _required_string(raw_config, "database")
    require_identifier(database, field_name="database")

    request_timeout = _required_number(raw_config, "request_timeout_seconds")
    startup_timeout = _required_number(raw_config, "startup_timeout_seconds")
    health_poll = _required_number(raw_config, "health_poll_seconds")
    for field_name, value in (
        ("request_timeout_seconds", request_timeout),
        ("startup_timeout_seconds", startup_timeout),
        ("health_poll_seconds", health_poll),
    ):
        if value <= 0:
            raise KustoConfigurationError(f"{field_name} must be positive")
    if health_poll > startup_timeout:
        raise KustoConfigurationError(
            "health_poll_seconds cannot exceed startup_timeout_seconds"
        )

    return KustoSettings(
        schema_version=schema_version,
        endpoint=endpoint,
        database=database,
        request_timeout_seconds=request_timeout,
        startup_timeout_seconds=startup_timeout,
        health_poll_seconds=health_poll,
        compose_file=_local_relative_path(
            _required_string(raw_config, "compose_file"),
            field_name="compose_file",
        ),
        schema_scripts_dir=_local_relative_path(
            _required_string(raw_config, "schema_scripts_dir"),
            field_name="schema_scripts_dir",
        ),
        fixture_manifest=_local_relative_path(
            _required_string(raw_config, "fixture_manifest"),
            field_name="fixture_manifest",
        ),
    )


def require_identifier(value: str, *, field_name: str) -> None:
    """Reject KQL identifiers that could alter a management command."""
    if IDENTIFIER_PATTERN.fullmatch(value) is None:
        raise KustoConfigurationError(
            f"{field_name} must match {IDENTIFIER_PATTERN.pattern!r}"
        )


def _validate_endpoint(value: str) -> str:
    try:
        parsed = urlsplit(value)
        _ = parsed.port
    except ValueError as error:
        raise KustoConfigurationError(f"endpoint is invalid: {error}") from error

    _require_loopback_http(parsed)
    return value.rstrip("/")


def _require_loopback_http(parsed: SplitResult) -> None:
    if parsed.scheme != "http":
        raise KustoConfigurationError("endpoint must use plain HTTP for the emulator")
    if parsed.username is not None or parsed.password is not None:
        raise KustoConfigurationError("endpoint must not contain credentials")
    if parsed.hostname is None or parsed.hostname.lower() not in _LOOPBACK_HOSTS:
        raise KustoConfigurationError("endpoint host must be loopback-only")
    if parsed.path not in ("", "/") or parsed.query or parsed.fragment:
        raise KustoConfigurationError(
            "endpoint must not contain a path, query, or fragment"
        )


def _check_keys(section: Mapping[str, object], required: set[str]) -> None:
    actual = set(section)
    missing = sorted(required - actual)
    unknown = sorted(actual - required)
    if missing:
        raise KustoConfigurationError(f"missing fields: {', '.join(missing)}")
    if unknown:
        raise KustoConfigurationError(f"unknown fields: {', '.join(unknown)}")


def _required_string(section: Mapping[str, object], key: str) -> str:
    value = section[key]
    if not isinstance(value, str) or not value.strip():
        raise KustoConfigurationError(f"{key} must be a non-empty string")
    return value


def _required_int(section: Mapping[str, object], key: str) -> int:
    value = section[key]
    if isinstance(value, bool) or not isinstance(value, int):
        raise KustoConfigurationError(f"{key} must be an integer")
    return value


def _required_number(section: Mapping[str, object], key: str) -> float:
    value = section[key]
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise KustoConfigurationError(f"{key} must be numeric")
    return float(value)


def _local_relative_path(value: str, *, field_name: str) -> Path:
    path = Path(value)
    windows_path = PureWindowsPath(value)
    if (
        path.is_absolute()
        or windows_path.is_absolute()
        or path == Path(".")
        or value.startswith("~")
        or "://" in value
        or ".." in path.parts
        or ".." in windows_path.parts
    ):
        raise KustoConfigurationError(
            f"{field_name} must be a repository-relative local path"
        )
    return path
