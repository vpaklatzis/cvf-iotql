"""CLI tests for offline DPO validation and bounded command dispatch."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from cvf_iotql.cli import build_parser, main
from cvf_iotql.training import RunStatus, load_dpo_training_config


def test_validate_dpo_configs_contacts_neither_model_nor_kusto(
    capsys: pytest.CaptureFixture[str],
) -> None:
    exit_code = main(["validate-dpo-configs"])

    captured = capsys.readouterr()
    assert exit_code == 0
    assert "gemma4-12b-standard-dpo-seed-14001-v2" in captured.out
    assert "gemma4-12b-standard-dpo-seed-14002-v2" in captured.out
    assert "gemma4-12b-standard-dpo-seed-14003-v2" in captured.out
    assert "records=3,split=train,record_type=preference" in captured.out
    assert "preservation=0,transfer=0" in captured.out
    assert "model_contacted=false, kusto_contacted=false" in captured.out
    assert "hidden_labels_available_to_model=false" in captured.out
    assert captured.err == ""


def test_dpo_train_and_verification_parsers_use_frozen_defaults() -> None:
    train = build_parser().parse_args(
        ["train", "dpo", "--run-id", "dpo-unit", "--max-steps", "1"]
    )
    verify = build_parser().parse_args(
        [
            "model",
            "verify-dpo-adapter",
            "--adapter",
            "experiments/outputs/training/dpo-unit/adapter",
            "--run-id",
            "dpo-unit-raw",
        ]
    )

    expected = Path("configs/training/gemma4_12b_dpo_seed_14001.toml")
    assert train.config == expected
    assert train.max_steps == 1
    assert verify.config == expected
    assert verify.output_root == Path("experiments/outputs/verification")


def test_dpo_train_dispatch_reports_manifest_failure(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    config = load_dpo_training_config()
    manifest = SimpleNamespace(
        status=RunStatus.FAILED,
        model=config.model.descriptor,
        completed_optimizer_steps=0,
        fixed_reference_unchanged=False,
        reference_logps_reloaded=False,
        selected_preservation_count=0,
        adapter_sha256=None,
        memory=SimpleNamespace(
            peak_allocated_bytes=None,
            peak_reserved_bytes=None,
        ),
        failure=SimpleNamespace(
            stage="optimization",
            error_type="RuntimeError",
            message="synthetic failure",
        ),
    )
    written = SimpleNamespace(
        path=Path("experiments/outputs/training/unit/manifest.json")
    )
    monkeypatch.setattr("cvf_iotql.cli.load_dpo_training_config", lambda unused: config)
    monkeypatch.setattr(
        "cvf_iotql.cli.run_dpo_smoke",
        lambda unused, **kwargs: (manifest, written),
    )

    exit_code = main(
        [
            "train",
            "dpo",
            "--config",
            "unit.toml",
            "--run-id",
            "dpo-unit",
            "--max-steps",
            "1",
        ]
    )

    captured = capsys.readouterr()
    assert exit_code == 1
    assert "DPO smoke failed" in captured.out
    assert "reference_unchanged=False" in captured.out
    assert "DPO smoke failure: stage=optimization" in captured.err
