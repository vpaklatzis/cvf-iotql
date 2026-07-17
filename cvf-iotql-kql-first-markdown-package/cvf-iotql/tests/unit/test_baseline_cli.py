"""CLI checks for local baseline policy and paired-case validation."""

from pathlib import Path

import pytest

from cvf_iotql.cli import main


def test_validate_baselines_reports_fixed_budgets_without_model_contact(
    capsys: pytest.CaptureFixture[str],
) -> None:
    exit_code = main(["validate-baselines"])

    captured = capsys.readouterr()
    assert exit_code == 0
    assert "Baseline policy pilot-baseline-generation-v1 valid" in captured.out
    assert "cases=7" in captured.out
    assert "candidate_count=1" in captured.out
    assert "provider_retry_count=0" in captured.out
    assert "syntax_repair_attempts=0" in captured.out
    assert "methods=[frozen,prompt_only,rag]" in captured.out
    assert "retrieval_policy=pilot-feedback-retrieval-v1" in captured.out
    assert "index_documents=3" in captured.out
    assert "model_contacted=false" in captured.out
    assert captured.err == ""


def test_validate_baselines_explains_missing_policy(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    exit_code = main(["validate-baselines", "--config", str(tmp_path / "missing.toml")])

    captured = capsys.readouterr()
    assert exit_code == 1
    assert captured.out == ""
    assert "baseline configuration does not exist" in captured.err
