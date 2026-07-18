"""Pure unit tests for DPO truncation and fixed-reference artifacts."""

import json
from pathlib import Path

import pytest

from cvf_iotql.training import (
    DPOArtifactError,
    ReferenceLogProbabilityArtifact,
    audit_tokenized_preference_rows,
    load_reference_logps_artifact,
    precompute_fixed_reference_logps,
    reference_logps_from_rows,
    require_truncation_audit,
    tokenize_rendered_preference_rows,
    write_reference_logps_artifact,
)
from cvf_iotql.training.manifests import utc_now_text


def _tokenized_rows() -> list[dict[str, object]]:
    return [
        {
            "record_id": "pair-a",
            "prompt_ids": [1, 2],
            "chosen_ids": [3, 4],
            "rejected_ids": [5],
            "ref_chosen_logps": -2.5,
            "ref_rejected_logps": -4.0,
        },
        {
            "record_id": "pair-b",
            "prompt_ids": [6],
            "chosen_ids": [7],
            "rejected_ids": [8, 9],
            "ref_chosen_logps": -1.25,
            "ref_rejected_logps": -3.75,
        },
    ]


def test_truncation_audit_accepts_complete_pairs_and_rejects_overlength() -> None:
    rows = _tokenized_rows()
    accepted = audit_tokenized_preference_rows(
        rows, expected_record_ids=("pair-a", "pair-b"), max_length=4
    )

    assert accepted.passed is True
    require_truncation_audit(accepted)

    rejected = audit_tokenized_preference_rows(
        rows, expected_record_ids=("pair-a", "pair-b"), max_length=3
    )
    assert rejected.passed is False
    with pytest.raises(DPOArtifactError, match="truncation audit failed"):
        require_truncation_audit(rejected)


def test_reference_logps_round_trip_with_exact_record_order(tmp_path: Path) -> None:
    values = reference_logps_from_rows(
        _tokenized_rows(), expected_record_ids=("pair-a", "pair-b")
    )
    artifact = ReferenceLogProbabilityArtifact(
        schema_version=1,
        artifact_kind="dpo_reference_logps",
        created_at_utc=utc_now_text(),
        reference_policy_id="fixed-sft-adapter-copy-v1",
        reference_storage_policy_id="exact-storage-copy-before-precompute-v1",
        training_config_sha256="a" * 64,
        preference_dataset_sha256="b" * 64,
        framework_dataset_sha256="1" * 64,
        prompt_rendering_policy_id="provider-rendered-no-thinking-v1",
        dataset_materialization_policy_id="disk-backed-arrow-precompute-v1",
        frozen_checkpoint_id="frozen-sft-unit-v1",
        frozen_checkpoint_config_sha256="c" * 64,
        frozen_sft_adapter_sha256="d" * 64,
        reference_adapter_tensor_sha256="e" * 64,
        chat_template_sha256="f" * 64,
        values=values,
        final_test_records_used=False,
        hidden_labels_available_to_model=False,
    )

    written = write_reference_logps_artifact(tmp_path / "reference.json", artifact)
    reloaded = load_reference_logps_artifact(written.path)

    assert reloaded == artifact
    assert json.loads(written.path.read_bytes())["values"][0]["record_id"] == "pair-a"


def test_reference_logps_reject_nonfinite_and_reordered_values() -> None:
    rows = _tokenized_rows()
    rows[0]["ref_chosen_logps"] = float("nan")
    with pytest.raises(DPOArtifactError, match="must be finite"):
        reference_logps_from_rows(rows, expected_record_ids=("pair-a", "pair-b"))

    with pytest.raises(DPOArtifactError, match="record order"):
        reference_logps_from_rows(
            _tokenized_rows(), expected_record_ids=("pair-b", "pair-a")
        )


class _CharacterProcessor:
    class _Tokenizer:
        eos_token = "<eos>"

    tokenizer = _Tokenizer()

    def __call__(self, *, text: str) -> dict[str, list[list[int]]]:
        return {"input_ids": [[ord(character) for character in text]]}


def test_rendered_string_tokenization_has_an_exact_prompt_prefix() -> None:
    rows = [
        {
            "record_id": "pair-a",
            "prompt": "prompt:",
            "chosen": "chosen",
            "rejected": "rejected",
        }
    ]

    tokenized, violations = tokenize_rendered_preference_rows(
        rows, processor=_CharacterProcessor()
    )

    assert violations == ()
    assert tokenized[0]["prompt_ids"] == [ord(item) for item in "prompt:"]
    assert tokenized[0]["chosen_ids"] == [ord(item) for item in "chosen<eos>"]


class _DeferredPrecomputeTrainer:
    def __init__(self) -> None:
        self.train_dataset = ("prepared",)
        self.precompute_ref_logps = False
        self.args = type("Args", (), {"precompute_ref_log_probs": False})()
        self.calls: list[tuple[object, str, int]] = []

    def _precompute_ref_logps(
        self, dataset: object, name: str, batch_size: int
    ) -> tuple[str, ...]:
        self.calls.append((dataset, name, batch_size))
        return ("with-reference-logps",)


def test_reference_precompute_is_explicitly_deferred_until_after_audits() -> None:
    trainer = _DeferredPrecomputeTrainer()

    result = precompute_fixed_reference_logps(trainer, batch_size=1)

    assert result == ("with-reference-logps",)
    assert trainer.calls == [(("prepared",), "train", 1)]
    assert trainer.precompute_ref_logps is True
    assert trainer.args.precompute_ref_log_probs is True
