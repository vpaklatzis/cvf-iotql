"""Leakage-safe projection of compiled train records into SFT conversations."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable

from cvf_iotql.compiler import (
    CompiledDataset,
    CompiledOutput,
    CompiledRecord,
    CompiledRecordType,
    DatasetSplit,
    compile_feedback_dataset,
    compiler_config_sha256,
    load_compiler_config,
)
from cvf_iotql.models.formatting import MODEL_SYSTEM_MESSAGE, model_prompt_payload
from cvf_iotql.training.config import SFTTrainingConfig
from cvf_iotql.training.models import (
    SFTConversation,
    SFTDataset,
    TrainingMessage,
    TrainingRole,
)


class SFTDatasetError(ValueError):
    """Raised when compiled provenance or protected split checks fail."""


def build_sft_dataset(
    config: SFTTrainingConfig,
    *,
    compile_dataset: Callable[[object], CompiledDataset] | None = None,
) -> SFTDataset:
    """Compile and project only the exact protected train SFT records."""
    if config.train_artifact_path is not None:
        if config.expected_train_artifact_sha256 is None:
            raise SFTDatasetError("isolated SFT config lacks train artifact SHA-256")
        from cvf_iotql.training.isolated_datasets import (
            build_isolated_sft_dataset,
        )

        isolated = build_isolated_sft_dataset(
            config.train_artifact_path,
            expected_file_sha256=config.expected_train_artifact_sha256,
            expected_records_sha256=config.expected_records_sha256,
            expected_training_dataset_sha256=(config.expected_training_dataset_sha256),
            expected_operational_projection_id=(
                config.expected_operational_projection_id
            ),
            expected_operational_projection_records_sha256=(
                config.expected_operational_projection_records_sha256
            ),
            expected_evaluator_contract_id=config.expected_evaluator_contract_id,
            expected_evaluator_contract_records_sha256=(
                config.expected_evaluator_contract_records_sha256
            ),
        )
        if (
            isolated.dataset_id,
            isolated.dataset_version,
            isolated.compiler_config_sha256,
            len(isolated.conversations),
        ) != (
            config.expected_dataset_id,
            config.expected_dataset_version,
            config.expected_compiler_config_sha256,
            config.expected_record_count,
        ):
            raise SFTDatasetError("isolated SFT artifact identity differs")
        return isolated
    compiler_config = load_compiler_config(config.compiler_config_path)
    observed_compiler_hash = compiler_config_sha256(compiler_config)
    if observed_compiler_hash != config.expected_compiler_config_sha256:
        raise SFTDatasetError("compiler configuration hash differs from SFT profile")
    compile_function = compile_dataset or compile_feedback_dataset
    dataset = compile_function(compiler_config)
    manifest = dataset.manifest
    expected_identity = (
        config.expected_dataset_id,
        config.expected_dataset_version,
        config.expected_records_sha256,
    )
    observed_identity = (
        manifest.dataset_id,
        manifest.dataset_version,
        manifest.records_sha256,
    )
    if observed_identity != expected_identity:
        raise SFTDatasetError("compiled dataset identity differs from SFT profile")
    selected = tuple(
        sorted(
            (
                record
                for record in dataset.records
                if record.record_type is config.allowed_record_type
                and record.split is config.allowed_split
            ),
            key=lambda record: record.record_id,
        )
    )
    if len(selected) != config.expected_record_count:
        raise SFTDatasetError(
            "train SFT record count differs from the frozen training profile"
        )
    if any(
        record.split is not DatasetSplit.TRAIN
        or record.record_type is not CompiledRecordType.SFT
        for record in selected
    ):
        raise SFTDatasetError("non-train or non-SFT record reached SFT projection")
    conversations = tuple(_conversation(record) for record in selected)
    training_hash = hashlib.sha256(
        _canonical_json_bytes([conversation_payload(item) for item in conversations])
    ).hexdigest()
    if training_hash != config.expected_training_dataset_sha256:
        raise SFTDatasetError(
            "projected SFT dataset hash differs from the frozen training profile"
        )
    return SFTDataset(
        dataset_id=manifest.dataset_id,
        dataset_version=manifest.dataset_version,
        source_records_sha256=manifest.records_sha256,
        compiler_config_sha256=observed_compiler_hash,
        training_dataset_sha256=training_hash,
        conversations=conversations,
    )


def conversation_payload(conversation: SFTConversation) -> dict[str, object]:
    """Return one canonical machine-readable training conversation."""
    return {
        "record_id": conversation.record_id,
        "source_feedback_episode_id": conversation.source_feedback_episode_id,
        "source_scenario_family": conversation.source_scenario_family,
        "mutation_code": conversation.mutation_code,
        "protected_group_ids": list(conversation.protected_group_ids),
        "messages": [
            {"role": message.role.value, "content": message.content}
            for message in conversation.messages
        ],
    }


def conversations_for_framework(dataset: SFTDataset) -> list[dict[str, object]]:
    """Return the text-only conversation rows consumed by the optional stack."""
    return [
        {
            "record_id": conversation.record_id,
            "messages": [
                {"role": message.role.value, "content": message.content}
                for message in conversation.messages
            ],
        }
        for conversation in dataset.conversations
    ]


def _conversation(record: CompiledRecord) -> SFTConversation:
    feedback = record.prompt.analyst_feedback
    if feedback is None:
        raise SFTDatasetError("SFT record is missing reviewed analyst feedback")
    user_payload = model_prompt_payload(record.prompt, analyst_feedback=feedback)
    user_text = json.dumps(
        user_payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    assistant_text = json.dumps(
        _output_payload(record.chosen),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return SFTConversation(
        record_id=record.record_id,
        source_feedback_episode_id=record.source_feedback_episode_id,
        source_scenario_family=record.source_scenario_family,
        mutation_code=record.mutation_code,
        protected_group_ids=record.protected_group_ids,
        messages=(
            TrainingMessage(
                role=TrainingRole.SYSTEM,
                content=MODEL_SYSTEM_MESSAGE,
            ),
            TrainingMessage(role=TrainingRole.USER, content=user_text),
            TrainingMessage(role=TrainingRole.ASSISTANT, content=assistant_text),
        ),
    )


def _output_payload(output: CompiledOutput) -> dict[str, object]:
    return {
        "revised_query": output.revised_query,
        "change_summary": list(output.change_summary),
        "applicability_rationale": output.applicability_rationale,
        "abstain": output.abstain,
        "abstain_reason": output.abstain_reason,
    }


def _canonical_json_bytes(value: object) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
