"""Leakage-safe projection of reviewed train preferences for ordinary DPO."""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from collections.abc import Callable
from typing import Any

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
from cvf_iotql.feedback.native_evidence import (
    NativeEvidenceReport,
    QueryEvidenceDisposition,
    load_native_evidence_report,
    native_case_evidence_sha256,
)
from cvf_iotql.models.formatting import MODEL_SYSTEM_MESSAGE, model_prompt_payload
from cvf_iotql.training.dpo_config import DPOTrainingConfig
from cvf_iotql.training.models import (
    PreferenceDataset,
    PreferencePair,
    PreferencePairType,
    RenderedPreferenceDataset,
    RenderedPreferencePair,
    TrainingMessage,
    TrainingRole,
)


class PreferenceDatasetError(ValueError):
    """Raised when ordinary-preference provenance or evidence fails closed."""


def build_preference_dataset(
    config: DPOTrainingConfig,
    *,
    compile_dataset: Callable[[object], CompiledDataset] | None = None,
    verify_expected_hash: bool = True,
) -> PreferenceDataset:
    """Compile and project only behaviorally evidenced train preference pairs."""
    if config.train_artifact_path is not None:
        from cvf_iotql.training.isolated_datasets import (
            build_isolated_preference_dataset,
            load_explicit_train_artifact,
        )

        assert config.expected_train_artifact_sha256 is not None
        artifact = load_explicit_train_artifact(
            config.train_artifact_path,
            expected_file_sha256=config.expected_train_artifact_sha256,
            expected_records_sha256=config.expected_records_sha256,
        )
        observed_custody = (
            artifact.operational_projection_id,
            artifact.operational_projection_records_sha256,
            artifact.evaluator_contract_id,
            artifact.evaluator_contract_records_sha256,
        )
        expected_custody = (
            config.expected_operational_projection_id,
            config.expected_operational_projection_records_sha256,
            config.expected_evaluator_contract_id,
            config.expected_evaluator_contract_records_sha256,
        )
        if observed_custody != expected_custody:
            raise PreferenceDatasetError(
                "train artifact projection/evaluator custody differs from DPO profile"
            )
        if (
            artifact.artifact_id,
            artifact.artifact_version,
            artifact.native_evidence_report_id,
            artifact.native_evidence_report_sha256,
        ) != (
            config.expected_dataset_id,
            config.expected_dataset_version,
            config.expected_native_evidence_report_id,
            config.expected_native_evidence_sha256,
        ):
            raise PreferenceDatasetError(
                "isolated train artifact identity differs from DPO profile"
            )
        return build_isolated_preference_dataset(
            artifact,
            expected_preference_dataset_sha256=(
                config.expected_preference_dataset_sha256
                if verify_expected_hash
                else None
            ),
        )
    compiler_config = load_compiler_config(config.compiler_config_path)
    observed_compiler_hash = compiler_config_sha256(compiler_config)
    if observed_compiler_hash != config.expected_compiler_config_sha256:
        raise PreferenceDatasetError(
            "compiler configuration hash differs from DPO profile"
        )
    compile_function = compile_dataset or compile_feedback_dataset
    compiled = compile_function(compiler_config)
    manifest = compiled.manifest
    if (
        manifest.dataset_id,
        manifest.dataset_version,
        manifest.records_sha256,
    ) != (
        config.expected_dataset_id,
        config.expected_dataset_version,
        config.expected_records_sha256,
    ):
        raise PreferenceDatasetError(
            "compiled dataset identity differs from DPO profile"
        )
    if (
        manifest.native_evidence_report_id,
        manifest.native_evidence_report_sha256,
    ) != (
        config.expected_native_evidence_report_id,
        config.expected_native_evidence_sha256,
    ):
        raise PreferenceDatasetError("compiled native-evidence identity differs")
    _audit_protected_split_boundaries(compiled)
    selected = tuple(
        sorted(
            (
                record
                for record in compiled.records
                if record.record_type is config.allowed_record_type
                and record.split is config.allowed_split
            ),
            key=lambda record: record.record_id,
        )
    )
    if len(selected) != config.expected_record_count:
        raise PreferenceDatasetError(
            "train preference count differs from the frozen DPO profile"
        )
    if any(
        record.record_type is not CompiledRecordType.PREFERENCE
        or record.split is not DatasetSplit.TRAIN
        for record in selected
    ):
        raise PreferenceDatasetError("non-train or non-preference record was selected")
    report = load_native_evidence_report(config.native_evidence_path)
    if (report.report_id, report.report_sha256) != (
        config.expected_native_evidence_report_id,
        config.expected_native_evidence_sha256,
    ):
        raise PreferenceDatasetError("native evidence report differs from DPO profile")
    if report.hidden_labels_ingested or report.query_visible_tables != (
        "IoTTelemetry",
    ):
        raise PreferenceDatasetError("native evidence violates hidden-label separation")
    pairs = tuple(_preference_pair(record, report=report) for record in selected)
    payload = [preference_pair_payload(pair) for pair in pairs]
    preference_hash = hashlib.sha256(_canonical_json_bytes(payload)).hexdigest()
    if (
        verify_expected_hash
        and preference_hash != config.expected_preference_dataset_sha256
    ):
        raise PreferenceDatasetError(
            "projected preference dataset hash differs from the frozen DPO profile: "
            f"observed={preference_hash}"
        )
    dataset = PreferenceDataset(
        dataset_id=manifest.dataset_id,
        dataset_version=manifest.dataset_version,
        source_records_sha256=manifest.records_sha256,
        compiler_config_sha256=observed_compiler_hash,
        native_evidence_report_id=report.report_id,
        native_evidence_report_sha256=report.report_sha256,
        preference_dataset_sha256=preference_hash,
        pairs=pairs,
        selected_preservation_count=0,
        selected_transfer_count=0,
    )
    _audit_model_visible_text(dataset)
    return dataset


def preference_pair_payload(pair: PreferencePair) -> dict[str, object]:
    """Return one canonical machine-readable preference pair with provenance."""
    return {
        "record_id": pair.record_id,
        "source_feedback_episode_id": pair.source_feedback_episode_id,
        "source_feedback_episode_sha256": pair.source_feedback_episode_sha256,
        "source_scenario_family": pair.source_scenario_family,
        "mutation_code": pair.mutation_code,
        "protected_group_ids": list(pair.protected_group_ids),
        "pair_type": pair.pair_type.value,
        "native_evidence": {
            "active_evidence_id": pair.active_evidence_id,
            "active_evidence_sha256": pair.active_evidence_sha256,
            "accepted_execution_id": pair.accepted_execution_id,
            "accepted_result_sha256": pair.accepted_result_sha256,
            "accepted_query_sha256": pair.accepted_query_sha256,
            "defective_execution_id": pair.defective_execution_id,
            "defective_result_sha256": pair.defective_result_sha256,
            "defective_query_sha256": pair.defective_query_sha256,
        },
        "prompt": [_message_payload(item) for item in pair.prompt],
        "chosen": [_message_payload(item) for item in pair.chosen],
        "rejected": [_message_payload(item) for item in pair.rejected],
    }


def preference_pairs_for_framework(
    dataset: PreferenceDataset,
) -> list[dict[str, object]]:
    """Return only IDs and model-visible messages for the optional framework."""
    return [
        {
            "record_id": pair.record_id,
            "prompt": [_message_payload(item) for item in pair.prompt],
            "chosen": [_message_payload(item) for item in pair.chosen],
            "rejected": [_message_payload(item) for item in pair.rejected],
        }
        for pair in dataset.pairs
    ]


def render_preference_dataset(
    dataset: PreferenceDataset,
    *,
    processor: Any,
    expected_framework_dataset_sha256: str,
) -> RenderedPreferenceDataset:
    """Render provider-identical prompts and fail on framework identity drift."""
    rows: list[RenderedPreferencePair] = []
    for pair in dataset.pairs:
        messages = [_message_payload(item) for item in pair.prompt]
        rendered = processor.apply_chat_template(
            messages,
            tokenize=False,
            add_generation_prompt=True,
            enable_thinking=False,
        )
        if not isinstance(rendered, str) or not rendered.strip():
            raise PreferenceDatasetError("official processor returned no prompt text")
        if not rendered.endswith("<|channel>thought\n<channel|>"):
            raise PreferenceDatasetError(
                "rendered prompt differs from the audited no-thinking generation prefix"
            )
        rows.append(
            RenderedPreferencePair(
                record_id=pair.record_id,
                prompt=rendered,
                chosen=pair.chosen[0].content,
                rejected=pair.rejected[0].content,
            )
        )
    payload = [rendered_preference_pair_payload(item) for item in rows]
    framework_hash = hashlib.sha256(_canonical_json_bytes(payload)).hexdigest()
    if framework_hash != expected_framework_dataset_sha256:
        raise PreferenceDatasetError(
            "rendered framework dataset hash differs from DPO profile: "
            f"observed={framework_hash}"
        )
    return RenderedPreferenceDataset(
        source_preference_dataset_sha256=dataset.preference_dataset_sha256,
        framework_dataset_sha256=framework_hash,
        rows=tuple(rows),
    )


def rendered_preference_pair_payload(
    pair: RenderedPreferencePair,
) -> dict[str, str]:
    """Return one exact processor-rendered framework row."""
    return {
        "record_id": pair.record_id,
        "prompt": pair.prompt,
        "chosen": pair.chosen,
        "rejected": pair.rejected,
    }


def rendered_preference_pairs_for_framework(
    dataset: RenderedPreferenceDataset,
) -> list[dict[str, str]]:
    """Return exact non-conversational rows accepted by pinned TRL."""
    return [rendered_preference_pair_payload(item) for item in dataset.rows]


def _preference_pair(
    record: CompiledRecord, *, report: NativeEvidenceReport
) -> PreferencePair:
    evidence_by_id = report.evidence_by_id
    executions_by_id = report.executions_by_id
    active_bindings = tuple(
        binding
        for binding in record.source_feedback.native_evidence
        if binding.role == "active_context"
    )
    if len(active_bindings) != 1:
        raise PreferenceDatasetError(
            "preference pair requires one active evidence binding"
        )
    binding = active_bindings[0]
    try:
        evidence = evidence_by_id[binding.evidence_id]
    except KeyError as error:
        raise PreferenceDatasetError("active native evidence is missing") from error
    if (
        evidence.mutation_code != record.mutation_code
        or evidence.context_case_id != binding.context_case_id
        or evidence.context_sha256 != binding.context_sha256
        or native_case_evidence_sha256(evidence) != binding.evidence_sha256
    ):
        raise PreferenceDatasetError("active native evidence binding is stale")
    accepted = evidence.accepted
    defective = evidence.defective
    if (
        accepted.disposition is not QueryEvidenceDisposition.EXECUTED
        or defective.disposition is not QueryEvidenceDisposition.EXECUTED
        or accepted.execution_id is None
        or accepted.result_sha256 is None
        or defective.execution_id is None
        or defective.result_sha256 is None
    ):
        raise PreferenceDatasetError(
            "ordinary preference requires executed accepted and defective evidence"
        )
    try:
        accepted_execution = executions_by_id[accepted.execution_id]
        defective_execution = executions_by_id[defective.execution_id]
    except KeyError as error:
        raise PreferenceDatasetError("native execution binding is missing") from error
    rejected = record.rejected
    if rejected is None or record.chosen.abstain or rejected.abstain:
        raise PreferenceDatasetError("ordinary preference requires two query outputs")
    if (
        record.chosen.revised_query_sha256 != accepted_execution.normalized_query_sha256
        or rejected.revised_query_sha256 != defective_execution.normalized_query_sha256
        or record.provenance.defective_query_sha256
        != defective_execution.normalized_query_sha256
        or accepted_execution.query_role != "accepted"
        or defective_execution.query_role != "defective"
        or accepted_execution.result_sha256 != accepted.result_sha256
        or defective_execution.result_sha256 != defective.result_sha256
    ):
        raise PreferenceDatasetError(
            "chosen/rejected query differs from native evidence"
        )
    feedback = record.prompt.analyst_feedback
    if feedback is None:
        raise PreferenceDatasetError("preference prompt is missing reviewed feedback")
    user_text = json.dumps(
        model_prompt_payload(record.prompt, analyst_feedback=feedback),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return PreferencePair(
        record_id=record.record_id,
        source_feedback_episode_id=record.source_feedback_episode_id,
        source_feedback_episode_sha256=record.source_feedback.episode_sha256,
        source_scenario_family=record.source_scenario_family,
        mutation_code=record.mutation_code,
        protected_group_ids=record.protected_group_ids,
        pair_type=PreferencePairType.APPLICABLE_CORRECTION,
        active_evidence_id=evidence.evidence_id,
        active_evidence_sha256=binding.evidence_sha256,
        accepted_execution_id=accepted.execution_id,
        accepted_result_sha256=accepted.result_sha256,
        accepted_query_sha256=accepted_execution.normalized_query_sha256,
        defective_execution_id=defective.execution_id,
        defective_result_sha256=defective.result_sha256,
        defective_query_sha256=defective_execution.normalized_query_sha256,
        prompt=(
            TrainingMessage(role=TrainingRole.SYSTEM, content=MODEL_SYSTEM_MESSAGE),
            TrainingMessage(role=TrainingRole.USER, content=user_text),
        ),
        chosen=(
            TrainingMessage(
                role=TrainingRole.ASSISTANT,
                content=_output_text(record.chosen),
            ),
        ),
        rejected=(
            TrainingMessage(
                role=TrainingRole.ASSISTANT,
                content=_output_text(rejected),
            ),
        ),
    )


def _output_text(output: CompiledOutput) -> str:
    return json.dumps(
        {
            "revised_query": output.revised_query,
            "change_summary": list(output.change_summary),
            "applicability_rationale": output.applicability_rationale,
            "abstain": output.abstain,
            "abstain_reason": output.abstain_reason,
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )


def _audit_protected_split_boundaries(dataset: CompiledDataset) -> None:
    split_by_group: dict[str, set[DatasetSplit]] = defaultdict(set)
    for record in dataset.records:
        for group in record.protected_group_ids:
            split_by_group[group].add(record.split)
    contaminated = tuple(
        sorted(group for group, splits in split_by_group.items() if len(splits) != 1)
    )
    if contaminated:
        raise PreferenceDatasetError(
            f"protected groups cross split boundaries: {contaminated}"
        )


def _audit_model_visible_text(dataset: PreferenceDataset) -> None:
    text = "\n".join(
        message.content
        for pair in dataset.pairs
        for messages in (pair.prompt, pair.chosen, pair.rejected)
        for message in messages
    ).casefold()
    forbidden = (
        "pilot-feedback-native-evidence-v1",
        "must_detect_label_ids",
        "missed_anomaly_interval_ids",
        "data/labels",
        "hiddenanomalyinterval",
    )
    found = tuple(item for item in forbidden if item in text)
    if found:
        raise PreferenceDatasetError(
            f"model-visible preference text contains evaluator-only fields: {found}"
        )


def _message_payload(message: TrainingMessage) -> dict[str, str]:
    return {"role": message.role.value, "content": message.content}


def _canonical_json_bytes(value: object) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
