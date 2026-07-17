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


def test_validate_sft_gate_contacts_neither_model_nor_kusto(
    capsys: pytest.CaptureFixture[str],
) -> None:
    exit_code = main(["validate-sft-gate"])

    captured = capsys.readouterr()
    assert exit_code == 0
    assert "gemma4-12b-sft-development-gate-v1" in captured.out
    assert "cases=3, candidate_count=1, retries=0, repairs=0" in captured.out
    assert "model_contacted=false, kusto_contacted=false" in captured.out
    assert captured.err == ""


def test_validate_frozen_sft_metadata_requires_no_local_model_artifacts(
    capsys: pytest.CaptureFixture[str],
) -> None:
    exit_code = main(["validate-frozen-sft", "--metadata-only"])

    captured = capsys.readouterr()
    assert exit_code == 0
    assert "gemma4-12b-sft-engineering-start-v1" in captured.out
    assert "local_evidence=not_required" in captured.out
    assert "model_contacted=false, kusto_contacted=false" in captured.out
    assert "research_result=false" in captured.out
    assert captured.err == ""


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


def test_sft_gate_parser_requires_preexisting_raw_output_binding() -> None:
    arguments = build_parser().parse_args(
        [
            "model",
            "evaluate-sft-gate",
            "--raw-output",
            "experiments/outputs/verification/run/raw-output.json",
            "--run-id",
            "native-gate",
        ]
    )

    assert arguments.gate_config == Path("configs/evaluation/gemma4_12b_sft_gate.toml")
    assert arguments.raw_output.name == "raw-output.json"
    assert arguments.kusto_config == Path("configs/backends/kusto.toml")


def test_sft_gate_missing_raw_fails_before_kusto(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    exit_code = main(
        [
            "model",
            "evaluate-sft-gate",
            "--raw-output",
            str(tmp_path / "missing.json"),
            "--run-id",
            "missing-raw",
        ]
    )

    captured = capsys.readouterr()
    assert exit_code == 1
    assert captured.out == ""
    assert "failed before native execution" in captured.err
    assert "raw output does not exist" in captured.err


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
