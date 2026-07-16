"""Unit tests for the bootstrap command-line interface."""

from pathlib import Path

import pytest

from cvf_iotql import __version__
from cvf_iotql.cli import main


def test_version_flag_reports_package_version(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(["--version"])

    assert exit_info.value.code == 0
    assert capsys.readouterr().out == f"cvf_iotql {__version__}\n"


def test_validate_config_accepts_committed_configuration(
    capsys: pytest.CaptureFixture[str],
) -> None:
    exit_code = main(["validate-config", "configs/default.toml"])

    captured = capsys.readouterr()
    assert exit_code == 0
    assert "Configuration valid: configs/default.toml" in captured.out
    assert "backend=kql" in captured.out
    assert captured.err == ""


def test_validate_config_rejects_invalid_configuration(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    config_path = tmp_path / "invalid.toml"
    config_path.write_text("schema_version = 1\n", encoding="utf-8")

    exit_code = main(["validate-config", str(config_path)])

    captured = capsys.readouterr()
    assert exit_code == 2
    assert captured.out == ""
    assert captured.err.startswith("Configuration invalid:")
    assert "missing fields" in captured.err
