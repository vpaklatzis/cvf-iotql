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


def test_generate_pilot_writes_separate_artifact_roots(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    generated_root = tmp_path / "generated"
    labels_root = tmp_path / "labels"

    exit_code = main(
        [
            "generate-pilot",
            "--config",
            "configs/scenarios/pilot.toml",
            "--generated-root",
            str(generated_root),
            "--hidden-label-root",
            str(labels_root),
        ]
    )

    captured = capsys.readouterr()
    assert exit_code == 0
    assert "telemetry_rows=368" in captured.out
    assert "hidden_labels=3" in captured.out
    assert captured.err == ""
    assert len(list(generated_root.glob("*/iot_telemetry.csv"))) == 1
    assert len(list(labels_root.glob("*/hidden_labels.jsonl"))) == 1


def test_validate_data_checks_reproducibility_without_kusto(
    capsys: pytest.CaptureFixture[str],
) -> None:
    exit_code = main(["validate-data", "--config", "configs/scenarios/pilot.toml"])

    captured = capsys.readouterr()
    assert exit_code == 0
    assert "Synthetic pilot data valid" in captured.out
    assert "telemetry_sha256=" in captured.out
    assert "labels_sha256=" in captured.out
    assert captured.err == ""


def test_generate_pilot_rejects_overlapping_roots(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = tmp_path / "data"

    exit_code = main(
        [
            "generate-pilot",
            "--config",
            "configs/scenarios/pilot.toml",
            "--generated-root",
            str(root),
            "--hidden-label-root",
            str(root / "labels"),
        ]
    )

    captured = capsys.readouterr()
    assert exit_code == 1
    assert captured.out == ""
    assert "physically disjoint" in captured.err
