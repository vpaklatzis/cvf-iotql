"""Unit tests for strict loopback-only Kusto configuration."""

from collections.abc import Mapping
from pathlib import Path

import pytest

from cvf_iotql.backends.kql.config import (
    KustoConfigurationError,
    load_kusto_settings,
    parse_kusto_settings,
)


def valid_settings() -> dict[str, object]:
    return {
        "schema_version": 1,
        "endpoint": "http://127.0.0.1:8080",
        "database": "cvf_iotql_dev",
        "request_timeout_seconds": 15,
        "startup_timeout_seconds": 240,
        "health_poll_seconds": 2,
        "compose_file": "docker-compose.yml",
        "schema_scripts_dir": "scripts/kusto",
        "fixture_manifest": "tests/fixtures/kusto/manifest.json",
    }


def with_setting(name: str, value: object) -> Mapping[str, object]:
    settings = valid_settings()
    settings[name] = value
    return settings


def test_committed_kusto_configuration_is_valid() -> None:
    settings = load_kusto_settings(Path("configs/backends/kusto.toml"))

    assert settings.endpoint == "http://127.0.0.1:8080"
    assert settings.database == "cvf_iotql_dev"
    assert settings.compose_file == Path("docker-compose.yml")


@pytest.mark.parametrize(
    "endpoint, message",
    [
        ("https://127.0.0.1:8080", "plain HTTP"),
        ("http://kusto.example.invalid:8080", "loopback-only"),
        ("http://user:secret@127.0.0.1:8080", "must not contain credentials"),
        ("http://127.0.0.1:8080/path", "must not contain a path"),
    ],
)
def test_kusto_configuration_rejects_unsafe_endpoint(
    endpoint: str, message: str
) -> None:
    with pytest.raises(KustoConfigurationError, match=message):
        parse_kusto_settings(with_setting("endpoint", endpoint))


def test_kusto_configuration_rejects_invalid_database_identifier() -> None:
    with pytest.raises(KustoConfigurationError, match="database must match"):
        parse_kusto_settings(with_setting("database", "db; .drop database other"))


def test_kusto_configuration_rejects_parent_path() -> None:
    with pytest.raises(KustoConfigurationError, match="repository-relative"):
        parse_kusto_settings(with_setting("compose_file", "../compose.yml"))


def test_kusto_configuration_rejects_nonpositive_timeout() -> None:
    with pytest.raises(KustoConfigurationError, match="must be positive"):
        parse_kusto_settings(with_setting("request_timeout_seconds", 0))
