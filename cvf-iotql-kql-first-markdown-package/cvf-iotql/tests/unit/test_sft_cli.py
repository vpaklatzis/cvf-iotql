"""CLI checks for offline SFT configuration and data validation."""

from pathlib import Path

import pytest

from cvf_iotql.cli import build_parser, main


def test_validate_sft_configs_contacts_no_model(
    capsys: pytest.CaptureFixture[str],
) -> None:
    exit_code = main(["validate-sft-configs"])

    captured = capsys.readouterr()
    assert exit_code == 0
    assert "gemma4-e4b-sft-smoke-v1" in captured.out
    assert "gemma4-12b-sft-v1" in captured.out
    assert "records=3,split=train,record_type=sft" in captured.out
    assert "model_contacted=false" in captured.out
    assert captured.err == ""


def test_validate_sft_configs_explains_missing_profile(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    exit_code = main(
        ["validate-sft-configs", "--config", str(tmp_path / "missing.toml")]
    )

    captured = capsys.readouterr()
    assert exit_code == 1
    assert captured.out == ""
    assert "SFT configuration does not exist" in captured.err


def test_adapter_verification_parser_accepts_complete_native_context() -> None:
    arguments = build_parser().parse_args(
        [
            "model",
            "verify-adapter",
            "--adapter",
            "adapter",
            "--run-id",
            "native-context",
            "--kusto-config",
            "configs/backends/kusto.toml",
            "--analysis-start",
            "2026-01-14T10:00:00Z",
            "--analysis-end",
            "2026-01-14T10:02:00Z",
        ]
    )

    assert arguments.analysis_start.isoformat() == "2026-01-14T10:00:00+00:00"
    assert arguments.analysis_end.isoformat() == "2026-01-14T10:02:00+00:00"
    assert arguments.execution_timeout_seconds == 30.0


def test_adapter_verification_rejects_partial_native_context(
    capsys: pytest.CaptureFixture[str],
) -> None:
    exit_code = main(
        [
            "model",
            "verify-adapter",
            "--adapter",
            "missing-adapter",
            "--run-id",
            "partial-native-context",
            "--analysis-start",
            "2026-01-14T10:00:00Z",
        ]
    )

    captured = capsys.readouterr()
    assert exit_code == 1
    assert captured.out == ""
    assert "must be supplied together" in captured.err
