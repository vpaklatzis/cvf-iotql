from __future__ import annotations

import hashlib
from dataclasses import replace
from pathlib import Path

from cvf_iotql.training import (
    ContextualDPOTrainingConfig,
    DPOTrainingConfig,
    build_contextual_preference_dataset,
    build_preference_dataset,
    build_sft_dataset,
    load_contextual_dpo_training_config,
    load_dpo_training_config,
    load_sft_training_config,
)
from cvf_iotql.training.isolated_datasets import (
    build_isolated_contextual_dataset,
)
from cvf_iotql.training.split_artifacts import load_split_training_artifact

TRAIN_PATH = Path("data/model_inputs/pilot-operational-v1/train/artifact.json")
TRAIN_FILE_SHA256 = "cd65a26e24a2908f334cf06a891867bebdf76da49027bbb98d51f79d8974e30c"
TRAIN_RECORDS_SHA256 = (
    "52aed6785b512e3b67033726e7b7d809d5d3abde97504506a08253e72cc6095f"
)
PROJECTION_SHA256 = "d091d07febc775b554144a2df7d3c095912cde40d517a92fb5c30bc38089090c"
CONTRACT_SHA256 = "3f0660734884065629fd89441958bd72264843180a3b34dc0af4fde84d77e2e6"
ORDINARY_SHA256 = "ca6d37968901116b17a46d77056ccd0e66984642b0b887bdad41ed61c3bb793f"
CONTEXTUAL_SHA256 = "d0c34ca36f631b750d7f49167c49a078e05cdeb3cbbde26adcefceeb6b407462"


def _remediated_dpo_config() -> DPOTrainingConfig:
    base = load_dpo_training_config()
    return replace(
        base,
        schema_version=2,
        training_id="gemma4-12b-standard-dpo-operational-remediation-seed-14001-v3",
        training_version=3,
        train_artifact_path=TRAIN_PATH,
        expected_train_artifact_sha256=TRAIN_FILE_SHA256,
        expected_operational_projection_id="pilot-operational-feedback-v1",
        expected_operational_projection_records_sha256=PROJECTION_SHA256,
        expected_evaluator_contract_id="pilot-feedback-evaluator-contract-v1",
        expected_evaluator_contract_records_sha256=CONTRACT_SHA256,
        expected_dataset_id="pilot-operational-train-v1",
        expected_records_sha256=TRAIN_RECORDS_SHA256,
        expected_preference_dataset_sha256=ORDINARY_SHA256,
        output_root=Path("experiments/outputs/training/remediation/ordinary"),
    )


def _remediated_contextual_config() -> ContextualDPOTrainingConfig:
    base = load_contextual_dpo_training_config()
    ordinary = _remediated_dpo_config()
    return replace(
        base,
        schema_version=2,
        training_id=("gemma4-12b-contextual-preservation-remediation-seed-14001-v2"),
        training_version=2,
        ordinary_dpo_config=ordinary,
        expected_ordinary_dpo_config_sha256=ordinary.config_sha256,
        ordinary_baseline_mode_id="isolated-operational-ordinary-dpo-v1",
        train_artifact_path=TRAIN_PATH,
        expected_train_artifact_sha256=TRAIN_FILE_SHA256,
        expected_train_records_sha256=TRAIN_RECORDS_SHA256,
        expected_operational_projection_id="pilot-operational-feedback-v1",
        expected_operational_projection_records_sha256=PROJECTION_SHA256,
        expected_evaluator_contract_id="pilot-feedback-evaluator-contract-v1",
        expected_evaluator_contract_records_sha256=CONTRACT_SHA256,
        expected_contextual_dataset_sha256=CONTEXTUAL_SHA256,
        expected_ordinary_dataset_sha256=ORDINARY_SHA256,
        output_root=Path(
            "experiments/outputs/training/remediation/contextual/seed-14001"
        ),
    )


def test_contextual_builder_opens_only_explicit_train_artifact(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    train_path = TRAIN_PATH
    artifact = load_split_training_artifact(train_path)
    expected_file_hash = hashlib.sha256(train_path.read_bytes()).hexdigest()
    opened: list[Path] = []
    original = Path.read_bytes

    def recording_read_bytes(path: Path) -> bytes:
        opened.append(path.resolve())
        return original(path)

    monkeypatch.setattr(Path, "read_bytes", recording_read_bytes)
    dataset = build_isolated_contextual_dataset(
        train_path,
        expected_file_sha256=expected_file_hash,
        expected_records_sha256=artifact.records_sha256,
        expected_contextual_dataset_sha256=(
            "d0c34ca36f631b750d7f49167c49a078e05cdeb3cbbde26adcefceeb6b407462"
        ),
        expected_ordinary_dataset_sha256=(
            "ca6d37968901116b17a46d77056ccd0e66984642b0b887bdad41ed61c3bb793f"
        ),
        objective_id="equal-record-contextual-preservation-dpo-v1",
    )

    assert len(dataset.pairs) == 9
    assert opened
    assert set(opened) == {train_path.resolve()}
    assert all("/test/" not in path.as_posix() for path in opened)
    assert all("native-evidence" not in path.name for path in opened)
    assert all("pilot-feedback-review-state" not in path.name for path in opened)


def test_all_remediated_training_builders_open_no_protected_data(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    sft_config = load_sft_training_config(
        Path("configs/training/gemma4_12b_sft_remediation.toml")
    )
    dpo_config = _remediated_dpo_config()
    contextual_config = _remediated_contextual_config()
    opened: list[Path] = []
    original = Path.read_bytes

    def recording_read_bytes(path: Path) -> bytes:
        opened.append(path.resolve())
        return original(path)

    monkeypatch.setattr(Path, "read_bytes", recording_read_bytes)

    sft = build_sft_dataset(sft_config)
    ordinary = build_preference_dataset(dpo_config)
    contextual = build_contextual_preference_dataset(contextual_config)

    assert len(sft.conversations) == 3
    assert len(ordinary.pairs) == 3
    assert len(contextual.pairs) == 9
    assert opened
    assert set(opened) == {TRAIN_PATH.resolve()}
    assert all("/validation/" not in path.as_posix() for path in opened)
    assert all("/test/" not in path.as_posix() for path in opened)
    assert all("native-evidence" not in path.name for path in opened)
