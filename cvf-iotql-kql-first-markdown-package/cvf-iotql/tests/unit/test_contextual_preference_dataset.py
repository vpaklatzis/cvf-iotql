"""Context role, preservation orientation, and leakage tests for Issue 015."""

import hashlib
import json
from collections import defaultdict
from dataclasses import replace

import pytest

from cvf_iotql.compiler import (
    CompiledDataset,
    CompiledRecordType,
    DatasetSplit,
    PromptMode,
    compile_feedback_dataset,
    load_compiler_config,
)
from cvf_iotql.training import (
    ContextualEvidenceRole,
    ContextualPreferenceDatasetError,
    ContextualPreferencePair,
    PairOrientation,
    PreferencePairType,
    build_contextual_preference_dataset,
    contextual_pairs_for_framework,
    load_contextual_dpo_training_config,
    render_contextual_preference_dataset,
    rendered_preference_pairs_for_framework,
)


def test_contextual_projection_is_balanced_grounded_and_deterministic() -> None:
    config = load_contextual_dpo_training_config()

    first = build_contextual_preference_dataset(config)
    second = build_contextual_preference_dataset(config)

    assert first == second
    assert first.preference_dataset_sha256 == (
        "21eeae1f1bdad9616c3b328b10c8208527cbbbcf0f62ac4f54f8ff2556b92861"
    )
    assert (
        first.selected_preference_count,
        first.selected_transfer_count,
        first.selected_preservation_count,
    ) == (3, 3, 3)
    assert {pair.mutation_code for pair in first.pairs} == {
        "QD-01",
        "QD-02",
        "QD-10",
    }
    assert {pair.pair_type for pair in first.pairs} == set(PreferencePairType)
    assert {pair.context_role for pair in first.pairs} == set(ContextualEvidenceRole)
    assert all(pair.evidence_id for pair in first.pairs)
    assert all(pair.accepted_execution_id for pair in first.pairs)
    assert all(pair.defective_execution_id for pair in first.pairs)
    assert first.near_twin_leakage_audit_passed is True


def test_every_train_episode_forms_applicable_and_preservation_triplet() -> None:
    dataset = build_contextual_preference_dataset(load_contextual_dpo_training_config())
    by_episode: dict[str, list[ContextualPreferencePair]] = defaultdict(list)
    for pair in dataset.pairs:
        by_episode[pair.source_feedback_episode_id].append(pair)

    assert len(by_episode) == 3
    for pairs in by_episode.values():
        typed_pairs = tuple(pairs)
        assert len(typed_pairs) == 3
        assert {pair.pair_type for pair in typed_pairs} == set(PreferencePairType)
        assert {pair.context_role for pair in typed_pairs} == set(
            ContextualEvidenceRole
        )
        assert len({pair.context_case_id for pair in typed_pairs}) == 3
        assert len({pair.prompt[1].content for pair in typed_pairs}) == 3


def test_pair_orientation_changes_only_for_non_applicable_near_twins() -> None:
    dataset = build_contextual_preference_dataset(load_contextual_dpo_training_config())

    for pair in dataset.pairs:
        if pair.pair_type is PreferencePairType.NON_APPLICABLE_PRESERVATION:
            assert pair.source_record_type == CompiledRecordType.PRESERVATION.value
            assert pair.source_prompt_mode == PromptMode.PRESERVE_NEAR_TWIN.value
            assert pair.context_role is ContextualEvidenceRole.NON_APPLICABLE
            assert pair.orientation is PairOrientation.DEFECTIVE_OVER_ACCEPTED
        else:
            assert pair.orientation is PairOrientation.ACCEPTED_OVER_DEFECTIVE


def test_framework_projection_excludes_native_and_hidden_evaluator_fields() -> None:
    dataset = build_contextual_preference_dataset(load_contextual_dpo_training_config())
    rows = contextual_pairs_for_framework(dataset)

    assert all(
        set(row) == {"record_id", "prompt", "chosen", "rejected"} for row in rows
    )
    visible = json.dumps(rows, sort_keys=True).casefold()
    for forbidden in (
        "native_evidence",
        "evidence_sha256",
        "must_detect_label_ids",
        "missed_anomaly_interval_ids",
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


def test_contextual_framework_rendering_is_hash_bound() -> None:
    dataset = build_contextual_preference_dataset(load_contextual_dpo_training_config())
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

    rendered = render_contextual_preference_dataset(
        dataset,
        processor=processor,
        expected_framework_dataset_sha256=expected_hash,
    )

    assert rendered.framework_dataset_sha256 == expected_hash
    assert rendered_preference_pairs_for_framework(rendered) == expected_rows


def test_contextual_projection_rejects_protected_split_contamination() -> None:
    config = load_contextual_dpo_training_config()
    compiled = compile_feedback_dataset(load_compiler_config())
    index = next(
        position
        for position, record in enumerate(compiled.records)
        if record.record_type is CompiledRecordType.PREFERENCE
        and record.split is DatasetSplit.TRAIN
    )
    records = list(compiled.records)
    records[index] = replace(records[index], split=DatasetSplit.VALIDATION)
    contaminated = CompiledDataset(records=tuple(records), manifest=compiled.manifest)

    with pytest.raises(
        ContextualPreferenceDatasetError,
        match="protected groups cross split boundaries",
    ):
        build_contextual_preference_dataset(
            config,
            compile_dataset=lambda unused: contaminated,
        )


def test_contextual_projection_rejects_preservation_orientation_drift() -> None:
    config = load_contextual_dpo_training_config()
    compiled = compile_feedback_dataset(load_compiler_config())
    index = next(
        position
        for position, record in enumerate(compiled.records)
        if record.record_type is CompiledRecordType.PRESERVATION
        and record.split is DatasetSplit.TRAIN
    )
    records = list(compiled.records)
    record = records[index]
    records[index] = replace(
        record,
        chosen=replace(record.chosen, revised_query_sha256="0" * 64),
    )
    contaminated = CompiledDataset(records=tuple(records), manifest=compiled.manifest)

    with pytest.raises(
        ContextualPreferenceDatasetError,
        match="orientation differs from native evidence",
    ):
        build_contextual_preference_dataset(
            config,
            compile_dataset=lambda unused: contaminated,
        )
