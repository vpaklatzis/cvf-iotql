"""Unit tests for local configuration loading and safety policy."""

from pathlib import Path

import pytest

from cvf_iotql.config import ConfigurationError, load_config

VALID_CONFIG = """\
schema_version = 1

[project]
name = "CVF-IoTQL"

[research]
backend = "kql"
synthetic_data_only = true

[data]
generated_root = "data/generated"
"""


def test_committed_default_configuration_is_valid() -> None:
    config = load_config(Path("configs/default.toml"))

    assert config.schema_version == 1
    assert config.project_name == "CVF-IoTQL"
    assert config.backend == "kql"
    assert config.synthetic_data_only is True
    assert config.generated_data_root == Path("data/generated")


def test_configuration_rejects_non_synthetic_data(tmp_path: Path) -> None:
    config_path = tmp_path / "unsafe.toml"
    config_path.write_text(
        VALID_CONFIG.replace(
            "synthetic_data_only = true", "synthetic_data_only = false"
        ),
        encoding="utf-8",
    )

    with pytest.raises(ConfigurationError, match="synthetic_data_only must be true"):
        load_config(config_path)


def test_configuration_rejects_unapproved_backend(tmp_path: Path) -> None:
    config_path = tmp_path / "spl.toml"
    config_path.write_text(
        VALID_CONFIG.replace('backend = "kql"', 'backend = "spl"'),
        encoding="utf-8",
    )

    with pytest.raises(ConfigurationError, match="backend must be 'kql'"):
        load_config(config_path)


@pytest.mark.parametrize(
    "generated_root",
    ["/tmp/generated", "../generated", "https://example.invalid/data", "C:/data"],
)
def test_configuration_rejects_non_local_or_escaping_paths(
    tmp_path: Path, generated_root: str
) -> None:
    config_path = tmp_path / "path.toml"
    config_path.write_text(
        VALID_CONFIG.replace("data/generated", generated_root),
        encoding="utf-8",
    )

    with pytest.raises(ConfigurationError, match="repository-relative local path"):
        load_config(config_path)


def test_configuration_reports_missing_file(tmp_path: Path) -> None:
    missing_path = tmp_path / "missing.toml"

    with pytest.raises(ConfigurationError, match="file does not exist"):
        load_config(missing_path)
