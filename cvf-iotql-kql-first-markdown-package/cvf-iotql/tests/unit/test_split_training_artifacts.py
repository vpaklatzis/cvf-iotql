from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from cvf_iotql.compiler import DatasetSplit
from cvf_iotql.training.isolated_datasets import (
    IsolatedDatasetError,
    build_isolated_contextual_dataset,
    build_isolated_sft_dataset,
)
from cvf_iotql.training.split_artifacts import (
    audit_split_model_visible_rows,
    load_split_training_artifact,
    operational_training_output_payload,
    operational_training_prompt_payload,
)

ROOT = Path("data/model_inputs/pilot-operational-v1")
TRAIN_PATH = ROOT / "train/artifact.json"


def _file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_split_artifacts_are_single_split_and_have_frozen_counts() -> None:
    expected_counts = {
        DatasetSplit.TRAIN: 12,
        DatasetSplit.VALIDATION: 11,
        DatasetSplit.TEST: 4,
    }
    for split, count in expected_counts.items():
        artifact = load_split_training_artifact(ROOT / split.value / "artifact.json")
        assert artifact.split is split
        assert artifact.record_count == count
        assert {record.split for record in artifact.records} == {split}
        audit_split_model_visible_rows(artifact)


def test_train_selection_documents_nine_rows_and_three_exclusions() -> None:
    artifact = load_split_training_artifact(TRAIN_PATH)

    assert len(artifact.contextual_selected_record_ids) == 9
    excluded = [
        item for item in artifact.selection_decisions if item.disposition == "excluded"
    ]
    assert len(excluded) == 3
    assert {item.reason for item in excluded} == {"record_type_not_contextual_pair"}
    assert all(
        artifact.records_by_id[record_id].split is DatasetSplit.TRAIN
        for record_id in artifact.contextual_selected_record_ids
    )


def test_isolated_sft_and_contextual_records_round_trip() -> None:
    artifact = load_split_training_artifact(TRAIN_PATH)
    file_hash = _file_hash(TRAIN_PATH)
    sft = build_isolated_sft_dataset(
        TRAIN_PATH,
        expected_file_sha256=file_hash,
        expected_records_sha256=artifact.records_sha256,
        expected_training_dataset_sha256=(
            "a0129e67f2468f38745a771364a97fead2a6115d038aeda6c0172a020e1a7243"
        ),
    )
    contextual = build_isolated_contextual_dataset(
        TRAIN_PATH,
        expected_file_sha256=file_hash,
        expected_records_sha256=artifact.records_sha256,
        expected_contextual_dataset_sha256=(
            "d0c34ca36f631b750d7f49167c49a078e05cdeb3cbbde26adcefceeb6b407462"
        ),
        expected_ordinary_dataset_sha256=(
            "ca6d37968901116b17a46d77056ccd0e66984642b0b887bdad41ed61c3bb793f"
        ),
        objective_id="equal-record-contextual-preservation-dpo-v1",
        expected_operational_projection_id="pilot-operational-feedback-v1",
        expected_operational_projection_records_sha256=(
            "d091d07febc775b554144a2df7d3c095912cde40d517a92fb5c30bc38089090c"
        ),
        expected_evaluator_contract_id="pilot-feedback-evaluator-contract-v1",
        expected_evaluator_contract_records_sha256=(
            "3f0660734884065629fd89441958bd72264843180a3b34dc0af4fde84d77e2e6"
        ),
    )

    assert len(sft.conversations) == 3
    assert len(contextual.pairs) == 9
    assert all(
        "labeled interval" not in pair.prompt[1].content for pair in contextual.pairs
    )
    assert all(
        "frozen_bound" not in pair.prompt[1].content for pair in contextual.pairs
    )


def test_test_artifact_cannot_be_used_as_training_input() -> None:
    path = ROOT / "test/artifact.json"
    artifact = load_split_training_artifact(path)

    with pytest.raises(IsolatedDatasetError, match="not split=train"):
        build_isolated_sft_dataset(
            path,
            expected_file_sha256=_file_hash(path),
            expected_records_sha256=artifact.records_sha256,
            expected_training_dataset_sha256=None,
        )


def test_framework_payloads_exclude_evaluator_fields() -> None:
    artifact = load_split_training_artifact(TRAIN_PATH)
    forbidden = {
        "mutation_code",
        "context_case_id",
        "evidence_id",
        "fixture_id",
        "expected_behavior",
        "accepted_query_sha256",
        "split",
    }
    for record in artifact.records:
        payloads = [
            operational_training_prompt_payload(record.prompt),
            operational_training_output_payload(record.chosen),
        ]
        if record.rejected is not None:
            payloads.append(operational_training_output_payload(record.rejected))
        encoded = json.dumps(payloads, sort_keys=True)
        assert not any(f'"{field}"' in encoded for field in forbidden)
