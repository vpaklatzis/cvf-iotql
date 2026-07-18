"""CLI tests for offline contextual validation and bounded dispatch."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from cvf_iotql.cli import build_parser, main
from cvf_iotql.training import RunStatus, load_contextual_dpo_training_config


def test_validate_contextual_configs_contacts_neither_model_nor_kusto(
    capsys: pytest.CaptureFixture[str],
) -> None:
    exit_code = main(["validate-contextual-dpo-configs"])

    captured = capsys.readouterr()
    assert exit_code == 0
    assert "contextual-preservation-dpo-seed-14001-v1" in captured.out
    assert "contextual-preservation-dpo-seed-14002-v1" in captured.out
    assert "contextual-preservation-dpo-seed-14003-v1" in captured.out
    assert "records=9,split=train,preference=3,preservation=3,transfer=3" in (
        captured.out
    )
    assert "ordinary_disabled_exact=true" in captured.out
    assert "model_contacted=false, kusto_contacted=false" in captured.out
    assert "final_test_records_used=false" in captured.out
    assert "hidden_labels_available_to_model=false" in captured.out
    assert captured.err == ""


def test_contextual_train_and_verification_parsers_use_frozen_defaults() -> None:
    train = build_parser().parse_args(
        [
            "train",
            "contextual-dpo",
            "--run-id",
            "contextual-unit",
            "--max-steps",
            "1",
        ]
    )
    verify = build_parser().parse_args(
        [
            "model",
            "verify-contextual-dpo-adapter",
            "--adapter",
            "experiments/outputs/training/contextual-unit/adapter",
            "--run-id",
            "contextual-unit-raw",
        ]
    )

    expected = Path("configs/training/gemma4_12b_contextual_dpo_seed_14001.toml")
    assert train.config == expected
    assert train.max_steps == 1
    assert verify.config == expected
    assert verify.output_root == Path("experiments/outputs/verification")


def test_contextual_train_dispatch_reports_persisted_failure(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    config = load_contextual_dpo_training_config()
    manifest = SimpleNamespace(
        status=RunStatus.FAILED,
        model=config.ordinary_dpo_config.model.descriptor,
        completed_optimizer_steps=0,
        fixed_reference_unchanged=False,
        reference_logps_reloaded=False,
        selected_preference_count=3,
        selected_preservation_count=3,
        selected_transfer_count=3,
        adapter_sha256=None,
        memory=SimpleNamespace(
            peak_allocated_bytes=None,
            peak_reserved_bytes=None,
        ),
        failure=SimpleNamespace(
            stage="optimization",
            error_type="RuntimeError",
            message="synthetic contextual failure",
        ),
    )
    written = SimpleNamespace(
        path=Path("experiments/outputs/training/contextual/unit/manifest.json")
    )
    monkeypatch.setattr(
        "cvf_iotql.cli.load_contextual_dpo_training_config",
        lambda unused: config,
    )
    monkeypatch.setattr(
        "cvf_iotql.cli.run_contextual_dpo_smoke",
        lambda unused, **kwargs: (manifest, written),
    )

    exit_code = main(
        [
            "train",
            "contextual-dpo",
            "--config",
            "unit.toml",
            "--run-id",
            "contextual-unit",
            "--max-steps",
            "1",
        ]
    )

    captured = capsys.readouterr()
    assert exit_code == 1
    assert "Contextual DPO smoke failed" in captured.out
    assert "preference_records=3" in captured.out
    assert "preservation_records=3" in captured.out
    assert "transfer_records=3" in captured.out
    assert "Contextual DPO smoke failure: stage=optimization" in captured.err
