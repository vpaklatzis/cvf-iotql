"""Train-only dataset builders that open one explicit split artifact."""

from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

from cvf_iotql.compiler import CompiledRecordType, DatasetSplit, PromptMode
from cvf_iotql.models.formatting import MODEL_SYSTEM_MESSAGE
from cvf_iotql.training.contextual_preference_datasets import (
    contextual_preference_pair_payload,
)
from cvf_iotql.training.datasets import conversation_payload
from cvf_iotql.training.models import (
    ContextualPreferenceDataset,
    ContextualPreferencePair,
    PairTypeWeight,
    PreferenceDataset,
    PreferencePair,
    PreferencePairType,
    SFTConversation,
    SFTDataset,
    TrainingDimensionCount,
    TrainingMessage,
    TrainingRole,
)
from cvf_iotql.training.preference_datasets import preference_pair_payload
from cvf_iotql.training.split_artifacts import (
    SplitTrainingArtifact,
    SplitTrainingRecord,
    audit_split_model_visible_rows,
    load_split_training_artifact,
    operational_training_output_payload,
    operational_training_prompt_payload,
)


class IsolatedDatasetError(ValueError):
    """Raised when explicit train data is stale, mixed, or incomplete."""


def load_explicit_train_artifact(
    path: Path,
    *,
    expected_file_sha256: str,
    expected_records_sha256: str,
) -> SplitTrainingArtifact:
    """Read exactly one configured train artifact and verify its identities."""
    try:
        data = path.read_bytes()
    except FileNotFoundError as error:
        raise IsolatedDatasetError(f"train artifact does not exist: {path}") from error
    except OSError as error:
        raise IsolatedDatasetError(f"cannot read train artifact: {error}") from error
    file_hash = hashlib.sha256(data).hexdigest()
    if file_hash != expected_file_sha256:
        raise IsolatedDatasetError(
            "train artifact file SHA-256 differs from configuration"
        )
    artifact = load_split_training_artifact(path)
    if artifact.split is not DatasetSplit.TRAIN:
        raise IsolatedDatasetError("configured training artifact is not split=train")
    if artifact.records_sha256 != expected_records_sha256:
        raise IsolatedDatasetError(
            "train artifact records SHA-256 differs from configuration"
        )
    audit_split_model_visible_rows(artifact)
    return artifact


def build_isolated_sft_dataset(
    path: Path,
    *,
    expected_file_sha256: str,
    expected_records_sha256: str,
    expected_training_dataset_sha256: str | None,
    expected_operational_projection_id: str | None = None,
    expected_operational_projection_records_sha256: str | None = None,
    expected_evaluator_contract_id: str | None = None,
    expected_evaluator_contract_records_sha256: str | None = None,
) -> SFTDataset:
    """Build three train SFT rows without loading catalog, evidence, or test."""
    artifact = load_explicit_train_artifact(
        path,
        expected_file_sha256=expected_file_sha256,
        expected_records_sha256=expected_records_sha256,
    )
    expected_custody = (
        expected_operational_projection_id,
        expected_operational_projection_records_sha256,
        expected_evaluator_contract_id,
        expected_evaluator_contract_records_sha256,
    )
    if any(value is not None for value in expected_custody):
        if any(value is None for value in expected_custody):
            raise IsolatedDatasetError(
                "isolated SFT custody expectations are incomplete"
            )
        if (
            artifact.operational_projection_id,
            artifact.operational_projection_records_sha256,
            artifact.evaluator_contract_id,
            artifact.evaluator_contract_records_sha256,
        ) != expected_custody:
            raise IsolatedDatasetError(
                "isolated SFT projection/evaluator custody differs"
            )
    selected = tuple(
        item for item in artifact.records if item.record_type is CompiledRecordType.SFT
    )
    if len(selected) != 3:
        raise IsolatedDatasetError("train artifact must contain three SFT rows")
    conversations = tuple(_sft_conversation(item) for item in selected)
    dataset_hash = hashlib.sha256(
        _canonical_json_bytes([conversation_payload(item) for item in conversations])
    ).hexdigest()
    if (
        expected_training_dataset_sha256 is not None
        and dataset_hash != expected_training_dataset_sha256
    ):
        raise IsolatedDatasetError(
            "isolated SFT dataset SHA-256 differs from configuration"
        )
    return SFTDataset(
        dataset_id=artifact.artifact_id,
        dataset_version=artifact.artifact_version,
        source_records_sha256=artifact.records_sha256,
        compiler_config_sha256=artifact.compiler_config_sha256,
        training_dataset_sha256=dataset_hash,
        conversations=conversations,
    )


def build_isolated_preference_dataset(
    artifact: SplitTrainingArtifact,
    *,
    expected_preference_dataset_sha256: str | None,
) -> PreferenceDataset:
    """Build ordinary train preference rows from an already isolated artifact."""
    _require_train(artifact)
    selected = tuple(
        item
        for item in artifact.records
        if item.record_type is CompiledRecordType.PREFERENCE
        and item.record_id in artifact.contextual_selected_record_ids
    )
    if len(selected) != 3:
        raise IsolatedDatasetError("ordinary train data requires three preference rows")
    pairs = tuple(_ordinary_pair(item) for item in selected)
    payload = [preference_pair_payload(item) for item in pairs]
    dataset_hash = hashlib.sha256(_canonical_json_bytes(payload)).hexdigest()
    if (
        expected_preference_dataset_sha256 is not None
        and dataset_hash != expected_preference_dataset_sha256
    ):
        raise IsolatedDatasetError(
            "isolated ordinary preference SHA-256 differs from configuration"
        )
    return PreferenceDataset(
        dataset_id=artifact.artifact_id,
        dataset_version=artifact.artifact_version,
        source_records_sha256=artifact.records_sha256,
        compiler_config_sha256=artifact.compiler_config_sha256,
        native_evidence_report_id=artifact.native_evidence_report_id,
        native_evidence_report_sha256=artifact.native_evidence_report_sha256,
        preference_dataset_sha256=dataset_hash,
        pairs=pairs,
        selected_preservation_count=0,
        selected_transfer_count=0,
    )


def build_isolated_contextual_dataset(
    path: Path,
    *,
    expected_file_sha256: str,
    expected_records_sha256: str,
    expected_contextual_dataset_sha256: str | None,
    expected_ordinary_dataset_sha256: str | None,
    objective_id: str,
    expected_operational_projection_id: str | None = None,
    expected_operational_projection_records_sha256: str | None = None,
    expected_evaluator_contract_id: str | None = None,
    expected_evaluator_contract_records_sha256: str | None = None,
) -> ContextualPreferenceDataset:
    """Build the nine contextual pairs from one explicit train artifact only."""
    artifact = load_explicit_train_artifact(
        path,
        expected_file_sha256=expected_file_sha256,
        expected_records_sha256=expected_records_sha256,
    )
    expected_custody = (
        expected_operational_projection_id,
        expected_operational_projection_records_sha256,
        expected_evaluator_contract_id,
        expected_evaluator_contract_records_sha256,
    )
    if any(value is not None for value in expected_custody):
        if any(value is None for value in expected_custody):
            raise IsolatedDatasetError("isolated custody expectations are incomplete")
        if (
            artifact.operational_projection_id,
            artifact.operational_projection_records_sha256,
            artifact.evaluator_contract_id,
            artifact.evaluator_contract_records_sha256,
        ) != expected_custody:
            raise IsolatedDatasetError(
                "train artifact projection/evaluator custody differs"
            )
    selected = tuple(
        artifact.records_by_id[record_id]
        for record_id in artifact.contextual_selected_record_ids
    )
    if len(selected) != 9:
        raise IsolatedDatasetError("contextual train data requires nine rows")
    pairs = tuple(_contextual_pair(item) for item in selected)
    _audit_triplets(pairs)
    payload = [contextual_preference_pair_payload(item) for item in pairs]
    dataset_hash = hashlib.sha256(_canonical_json_bytes(payload)).hexdigest()
    if (
        expected_contextual_dataset_sha256 is not None
        and dataset_hash != expected_contextual_dataset_sha256
    ):
        raise IsolatedDatasetError(
            "isolated contextual dataset SHA-256 differs from configuration"
        )
    ordinary = build_isolated_preference_dataset(
        artifact,
        expected_preference_dataset_sha256=expected_ordinary_dataset_sha256,
    )
    pair_counts = Counter(item.pair_type.value for item in pairs)
    role_counts = Counter(item.context_role.value for item in pairs)
    mutation_counts = Counter(item.mutation_code for item in pairs)
    scenario_counts = Counter(item.source_scenario_family for item in pairs)
    record_counts = Counter(item.source_record_type for item in pairs)
    return ContextualPreferenceDataset(
        dataset_id=artifact.artifact_id,
        dataset_version=artifact.artifact_version,
        source_records_sha256=artifact.records_sha256,
        compiler_config_sha256=artifact.compiler_config_sha256,
        native_evidence_report_id=artifact.native_evidence_report_id,
        native_evidence_report_sha256=artifact.native_evidence_report_sha256,
        preference_dataset_sha256=dataset_hash,
        ordinary_baseline_preference_dataset_sha256=(
            ordinary.preference_dataset_sha256
        ),
        objective_id=objective_id,
        contextual_enabled=True,
        pair_type_weights=tuple(
            PairTypeWeight(pair_type=item, weight=1.0) for item in PreferencePairType
        ),
        pairs=pairs,
        counts_by_record_type=_counts(record_counts),
        counts_by_pair_type=_counts(pair_counts),
        counts_by_context_role=_counts(role_counts),
        counts_by_mutation=_counts(mutation_counts),
        counts_by_scenario=_counts(scenario_counts),
        selected_preference_count=record_counts[CompiledRecordType.PREFERENCE.value],
        selected_preservation_count=record_counts[
            CompiledRecordType.PRESERVATION.value
        ],
        selected_transfer_count=record_counts[CompiledRecordType.TRANSFER.value],
        near_twin_leakage_audit_passed=True,
    )


def _sft_conversation(record: SplitTrainingRecord) -> SFTConversation:
    if record.prompt.analyst_feedback is None:
        raise IsolatedDatasetError("isolated SFT prompt lacks operational feedback")
    user = json.dumps(
        operational_training_prompt_payload(record.prompt),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    assistant = json.dumps(
        operational_training_output_payload(record.chosen),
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
            TrainingMessage(role=TrainingRole.SYSTEM, content=MODEL_SYSTEM_MESSAGE),
            TrainingMessage(role=TrainingRole.USER, content=user),
            TrainingMessage(role=TrainingRole.ASSISTANT, content=assistant),
        ),
    )


def _ordinary_pair(record: SplitTrainingRecord) -> PreferencePair:
    _require_complete_pair(record)
    prompt, chosen, rejected = _messages(record)
    assert record.pair_type is PreferencePairType.APPLICABLE_CORRECTION
    assert record.evidence_id is not None
    assert record.evidence_sha256 is not None
    assert record.accepted_execution_id is not None
    assert record.accepted_result_sha256 is not None
    assert record.accepted_query_sha256 is not None
    assert record.defective_execution_id is not None
    assert record.defective_result_sha256 is not None
    assert record.defective_query_sha256 is not None
    return PreferencePair(
        record_id=record.record_id,
        source_feedback_episode_id=record.source_feedback_episode_id,
        source_feedback_episode_sha256=record.source_feedback_episode_sha256,
        source_scenario_family=record.source_scenario_family,
        mutation_code=record.mutation_code,
        protected_group_ids=record.protected_group_ids,
        pair_type=record.pair_type,
        active_evidence_id=record.evidence_id,
        active_evidence_sha256=record.evidence_sha256,
        accepted_execution_id=record.accepted_execution_id,
        accepted_result_sha256=record.accepted_result_sha256,
        accepted_query_sha256=record.accepted_query_sha256,
        defective_execution_id=record.defective_execution_id,
        defective_result_sha256=record.defective_result_sha256,
        defective_query_sha256=record.defective_query_sha256,
        prompt=prompt,
        chosen=chosen,
        rejected=rejected,
    )


def _contextual_pair(record: SplitTrainingRecord) -> ContextualPreferencePair:
    _require_complete_pair(record)
    prompt, chosen, rejected = _messages(record)
    assert record.pair_type is not None
    assert record.context_role is not None
    assert record.context_case_id is not None
    assert record.context_sha256 is not None
    assert record.evidence_id is not None
    assert record.evidence_sha256 is not None
    assert record.accepted_execution_id is not None
    assert record.accepted_result_sha256 is not None
    assert record.accepted_query_sha256 is not None
    assert record.defective_execution_id is not None
    assert record.defective_result_sha256 is not None
    assert record.defective_query_sha256 is not None
    assert record.orientation is not None
    prompt_mode = {
        CompiledRecordType.PREFERENCE: PromptMode.APPLY_FEEDBACK,
        CompiledRecordType.TRANSFER: PromptMode.TRANSFER_WITHOUT_FEEDBACK,
        CompiledRecordType.PRESERVATION: PromptMode.PRESERVE_NEAR_TWIN,
    }[record.record_type]
    return ContextualPreferencePair(
        record_id=record.record_id,
        source_record_type=record.record_type.value,
        source_prompt_mode=prompt_mode.value,
        source_feedback_episode_id=record.source_feedback_episode_id,
        source_feedback_episode_sha256=record.source_feedback_episode_sha256,
        source_scenario_family=record.source_scenario_family,
        mutation_code=record.mutation_code,
        protected_group_ids=record.protected_group_ids,
        pair_type=record.pair_type,
        context_role=record.context_role,
        context_case_id=record.context_case_id,
        context_sha256=record.context_sha256,
        context_title=record.prompt.context_title,
        observable_conditions=record.prompt.observable_conditions,
        context_policy_ids=(),
        evidence_id=record.evidence_id,
        evidence_sha256=record.evidence_sha256,
        accepted_execution_id=record.accepted_execution_id,
        accepted_result_sha256=record.accepted_result_sha256,
        accepted_query_sha256=record.accepted_query_sha256,
        defective_execution_id=record.defective_execution_id,
        defective_result_sha256=record.defective_result_sha256,
        defective_query_sha256=record.defective_query_sha256,
        orientation=record.orientation,
        rejection_reason="offline_validated_behavioral_rejection",
        expected_rejected_behavioral_failure=(
            record.rejected.applicability_rationale
            if record.rejected is not None
            else "rejected output is unavailable"
        ),
        prompt=prompt,
        chosen=chosen,
        rejected=rejected,
    )


def _messages(
    record: SplitTrainingRecord,
) -> tuple[
    tuple[TrainingMessage, ...],
    tuple[TrainingMessage, ...],
    tuple[TrainingMessage, ...],
]:
    if record.rejected is None:
        raise IsolatedDatasetError("preference record lacks rejected output")
    user = json.dumps(
        operational_training_prompt_payload(record.prompt),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    chosen = json.dumps(
        operational_training_output_payload(record.chosen),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    rejected = json.dumps(
        operational_training_output_payload(record.rejected),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return (
        (
            TrainingMessage(role=TrainingRole.SYSTEM, content=MODEL_SYSTEM_MESSAGE),
            TrainingMessage(role=TrainingRole.USER, content=user),
        ),
        (TrainingMessage(role=TrainingRole.ASSISTANT, content=chosen),),
        (TrainingMessage(role=TrainingRole.ASSISTANT, content=rejected),),
    )


def _require_complete_pair(record: SplitTrainingRecord) -> None:
    if (
        record.split is not DatasetSplit.TRAIN
        or record.pair_type is None
        or record.context_role is None
        or record.orientation is None
        or record.rejected is None
    ):
        raise IsolatedDatasetError("isolated preference row is incomplete or non-train")


def _require_train(artifact: SplitTrainingArtifact) -> None:
    if artifact.split is not DatasetSplit.TRAIN:
        raise IsolatedDatasetError("dataset builder requires split=train")


def _audit_triplets(pairs: tuple[ContextualPreferencePair, ...]) -> None:
    by_episode: dict[str, list[ContextualPreferencePair]] = defaultdict(list)
    for pair in pairs:
        by_episode[pair.source_feedback_episode_id].append(pair)
    if len(by_episode) != 3:
        raise IsolatedDatasetError("contextual train data requires three episodes")
    for episode_id, episode_pairs in by_episode.items():
        if (
            len(episode_pairs) != 3
            or {item.pair_type for item in episode_pairs} != set(PreferencePairType)
            or len({item.context_case_id for item in episode_pairs}) != 3
            or len({item.prompt[1].content for item in episode_pairs}) != 3
        ):
            raise IsolatedDatasetError(
                f"isolated contextual triplet is incomplete: {episode_id}"
            )


def _counts(counter: Counter[str]) -> tuple[TrainingDimensionCount, ...]:
    return tuple(
        TrainingDimensionCount(key=key, count=count)
        for key, count in sorted(counter.items())
    )


def _canonical_json_bytes(value: object) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
