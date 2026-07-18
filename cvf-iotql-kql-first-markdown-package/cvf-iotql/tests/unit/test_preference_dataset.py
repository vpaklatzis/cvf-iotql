"""Behavioral evidence, leakage, and projection tests for ordinary DPO."""

import hashlib
import json
from dataclasses import replace

import pytest

from cvf_iotql.compiler import (
    CompiledDataset,
    CompiledRecordType,
    DatasetSplit,
    compile_feedback_dataset,
    load_compiler_config,
)
from cvf_iotql.training import (
    PreferenceDatasetError,
    PreferencePairType,
    build_preference_dataset,
    load_dpo_training_config,
    preference_pairs_for_framework,
    render_preference_dataset,
    rendered_preference_pairs_for_framework,
)


def test_preference_projection_is_train_only_evidenced_and_deterministic() -> None:
    config = load_dpo_training_config()

    first = build_preference_dataset(config)
    second = build_preference_dataset(config)

    assert first == second
    assert first.preference_dataset_sha256 == (
        "9e6938a21596449ba782b81737797c0ca23333616ccf04c3b449c3be86e0cba5"
    )
    assert tuple(pair.mutation_code for pair in first.pairs) == (
        "QD-01",
        "QD-02",
        "QD-10",
    )
    assert all(
        pair.pair_type is PreferencePairType.APPLICABLE_CORRECTION
        for pair in first.pairs
    )
    assert first.selected_preservation_count == 0
    assert first.selected_transfer_count == 0
    assert all(pair.accepted_execution_id for pair in first.pairs)
    assert all(pair.defective_execution_id for pair in first.pairs)


def test_framework_rows_exclude_native_evidence_and_private_labels() -> None:
    dataset = build_preference_dataset(load_dpo_training_config())
    rows = preference_pairs_for_framework(dataset)

    assert all(
        set(row) == {"record_id", "prompt", "chosen", "rejected"} for row in rows
    )
    visible = str(rows).casefold()
    for forbidden in (
        "native_evidence",
        "active_evidence_id",
        "must_detect_label_ids",
        "hiddenanomalyinterval",
        "data/labels",
    ):
        assert forbidden not in visible


class _RenderingProcessor:
    def apply_chat_template(
        self,
        messages: list[dict[str, str]],
        **unused: object,
    ) -> str:
        return (
            json.dumps(messages, sort_keys=True, separators=(",", ":"))
            + "<|channel>thought\n<channel|>"
        )


def test_framework_rendering_is_hash_bound_and_nonconversational() -> None:
    dataset = build_preference_dataset(load_dpo_training_config())
    processor = _RenderingProcessor()
    expected_rows = [
        {
            "record_id": pair.record_id,
            "prompt": processor.apply_chat_template(
                [
                    {"role": message.role.value, "content": message.content}
                    for message in pair.prompt
                ]
            ),
            "chosen": pair.chosen[0].content,
            "rejected": pair.rejected[0].content,
        }
        for pair in dataset.pairs
    ]
    expected_hash = hashlib.sha256(
        json.dumps(
            expected_rows,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")
    ).hexdigest()

    rendered = render_preference_dataset(
        dataset,
        processor=processor,
        expected_framework_dataset_sha256=expected_hash,
    )

    assert rendered.framework_dataset_sha256 == expected_hash
    assert rendered_preference_pairs_for_framework(rendered) == expected_rows
    assert isinstance(expected_rows[0]["prompt"], str)


def test_preference_projection_rejects_protected_split_contamination() -> None:
    config = load_dpo_training_config()
    compiled = compile_feedback_dataset(load_compiler_config())
    index = next(
        position
        for position, record in enumerate(compiled.records)
        if record.record_type is CompiledRecordType.SFT
        and record.split is DatasetSplit.TRAIN
    )
    records = list(compiled.records)
    records[index] = replace(records[index], split=DatasetSplit.VALIDATION)
    contaminated = CompiledDataset(records=tuple(records), manifest=compiled.manifest)

    with pytest.raises(PreferenceDatasetError, match="cross split boundaries"):
        build_preference_dataset(config, compile_dataset=lambda unused: contaminated)


def test_preference_projection_rejects_query_evidence_drift() -> None:
    config = load_dpo_training_config()
    compiled = compile_feedback_dataset(load_compiler_config())
    index = next(
        position
        for position, record in enumerate(compiled.records)
        if record.record_type is CompiledRecordType.PREFERENCE
        and record.split is DatasetSplit.TRAIN
    )
    records = list(compiled.records)
    record = records[index]
    records[index] = replace(
        record,
        chosen=replace(record.chosen, revised_query_sha256="0" * 64),
    )
    contaminated = CompiledDataset(records=tuple(records), manifest=compiled.manifest)

    with pytest.raises(PreferenceDatasetError, match="differs from native evidence"):
        build_preference_dataset(config, compile_dataset=lambda unused: contaminated)
