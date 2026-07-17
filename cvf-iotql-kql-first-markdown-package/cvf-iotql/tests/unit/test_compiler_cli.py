"""CLI acceptance tests for local feedback compilation."""

from pathlib import Path

import pytest

from cvf_iotql.cli import main


def test_compile_feedback_cli_writes_audited_dataset(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    exit_code = main(["compile-feedback", "--output-root", str(tmp_path)])

    captured = capsys.readouterr()
    assert exit_code == 0
    assert "Compiled feedback dataset pilot-feedback-compiled-v1" in captured.out
    assert "records=27" in captured.out
    assert "source_episodes=7" in captured.out
    assert "deferred_mutations=[QD-08]" in captured.out
    assert captured.err == ""
    assert len(list(tmp_path.glob("*/records.jsonl"))) == 1
    assert len(list(tmp_path.glob("*/manifest.json"))) == 1


def test_compile_feedback_cli_explains_missing_config(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    exit_code = main(
        [
            "compile-feedback",
            "--config",
            str(tmp_path / "missing.toml"),
            "--output-root",
            str(tmp_path),
        ]
    )

    captured = capsys.readouterr()
    assert exit_code == 1
    assert captured.out == ""
    assert "compiler configuration does not exist" in captured.err
