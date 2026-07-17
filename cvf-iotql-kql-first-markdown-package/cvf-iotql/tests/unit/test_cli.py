"""Unit tests for the bootstrap command-line interface."""

import json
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


def test_validate_feedback_accepts_machine_valid_drafts(
    capsys: pytest.CaptureFixture[str],
) -> None:
    exit_code = main(["validate-feedback"])

    captured = capsys.readouterr()
    assert exit_code == 0
    assert "Feedback catalog pilot-feedback-drafts-v1 evaluated" in captured.out
    assert "episodes=7" in captured.out
    assert "mutation_families=6" in captured.out
    assert "abstentions=1" in captured.out
    assert "implemented_mutations=[QD-01,QD-02,QD-05,QD-07,QD-09,QD-10]" in (
        captured.out
    )
    assert "deferred_mutations=[QD-08]" in captured.out
    assert "machine_passed=7" in captured.out
    assert "release_ready=0" in captured.out
    assert captured.err == ""


def test_validate_feedback_release_mode_exposes_human_review_gap(
    capsys: pytest.CaptureFixture[str],
) -> None:
    exit_code = main(["validate-feedback", "--require-release-ready"])

    captured = capsys.readouterr()
    assert exit_code == 1
    assert "machine_passed=7" in captured.out
    assert "release_ready=0" in captured.out
    assert "human release gates remain open" in captured.err
    assert "human_authorship_required=7" in captured.err
    assert "independent_reviews_missing=7" in captured.err


def test_validate_feedback_rejects_missing_catalog(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    exit_code = main(["validate-feedback", "--catalog", str(tmp_path / "missing.json")])

    captured = capsys.readouterr()
    assert exit_code == 1
    assert captured.out == ""
    assert "feedback catalog does not exist" in captured.err


def test_validate_feedback_explains_machine_invalid_catalog(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    decoded = json.loads(
        Path("data/annotations/pilot-feedback-drafts-v1.json").read_text(
            encoding="utf-8"
        )
    )
    decoded["episodes"][0]["critique"] = "Consult label-private."
    catalog = tmp_path / "private.json"
    catalog.write_text(json.dumps(decoded), encoding="utf-8")

    exit_code = main(["validate-feedback", "--catalog", str(catalog)])

    captured = capsys.readouterr()
    assert exit_code == 1
    assert "machine_passed=6" in captured.out
    assert "private_content=1" in captured.err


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
