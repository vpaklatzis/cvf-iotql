"""Leakage-safe contextual and preservation preference projection."""

from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from collections.abc import Callable
from typing import Any, cast

from cvf_iotql.compiler import (
    CompiledDataset,
    CompiledOutput,
    CompiledRecord,
    CompiledRecordType,
    DatasetSplit,
    PromptMode,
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
from cvf_iotql.training.contextual_dpo_config import ContextualDPOTrainingConfig
from cvf_iotql.training.models import (
    ContextualEvidenceRole,
    ContextualPreferenceDataset,
    ContextualPreferencePair,
    PairOrientation,
    PairTypeWeight,
    PreferenceDataset,
    PreferencePairType,
    RenderedPreferenceDataset,
    RenderedPreferencePair,
    TrainingDimensionCount,
    TrainingMessage,
    TrainingRole,
)
from cvf_iotql.training.preference_datasets import build_preference_dataset


class ContextualPreferenceDatasetError(ValueError):
    """Raised when contextual provenance, orientation, or isolation fails."""


def resolve_contextual_preference_dataset(
    config: ContextualDPOTrainingConfig,
    *,
    compile_dataset: Callable[[object], CompiledDataset] | None = None,
) -> PreferenceDataset | ContextualPreferenceDataset:
    """Resolve enabled contextual data or delegate exactly to ordinary DPO."""
    if not config.contextual_enabled:
        if config.train_artifact_path is not None:
            if (
                config.expected_train_artifact_sha256 is None
                or config.expected_train_records_sha256 is None
            ):
                raise ContextualPreferenceDatasetError(
                    "isolated ordinary mode lacks train artifact custody"
                )
            from cvf_iotql.training.isolated_datasets import (
                build_isolated_preference_dataset,
                load_explicit_train_artifact,
            )

            artifact = load_explicit_train_artifact(
                config.train_artifact_path,
                expected_file_sha256=config.expected_train_artifact_sha256,
                expected_records_sha256=config.expected_train_records_sha256,
            )
            ordinary = build_isolated_preference_dataset(
                artifact,
                expected_preference_dataset_sha256=(
                    config.expected_ordinary_dataset_sha256
                ),
            )
            return ordinary
        ordinary = build_preference_dataset(
            config.ordinary_dpo_config,
            compile_dataset=compile_dataset,
        )
        if (
            ordinary.preference_dataset_sha256
            != config.expected_ordinary_dataset_sha256
        ):
            raise ContextualPreferenceDatasetError(
                "disabled contextual mode differs from ordinary DPO"
            )
        return ordinary
    return build_contextual_preference_dataset(
        config,
        compile_dataset=compile_dataset,
    )


def build_contextual_preference_dataset(
    config: ContextualDPOTrainingConfig,
    *,
    compile_dataset: Callable[[object], CompiledDataset] | None = None,
    verify_expected_hash: bool = True,
) -> ContextualPreferenceDataset:
    """Compile and validate all train contextual and preservation pair types."""
    if not config.contextual_enabled:
        raise ContextualPreferenceDatasetError(
            "enabled contextual builder cannot run with contextual mode disabled"
        )
    if config.train_artifact_path is not None:
        isolated_values = (
            config.expected_train_artifact_sha256,
            config.expected_train_records_sha256,
            config.expected_operational_projection_id,
            config.expected_operational_projection_records_sha256,
            config.expected_evaluator_contract_id,
            config.expected_evaluator_contract_records_sha256,
        )
        if any(value is None for value in isolated_values):
            raise ContextualPreferenceDatasetError(
                "isolated contextual config lacks complete train custody"
            )
        from cvf_iotql.training.isolated_datasets import (
            build_isolated_contextual_dataset,
        )

        dataset = build_isolated_contextual_dataset(
            config.train_artifact_path,
            expected_file_sha256=cast(str, isolated_values[0]),
            expected_records_sha256=cast(str, isolated_values[1]),
            expected_contextual_dataset_sha256=(
                config.expected_contextual_dataset_sha256
                if verify_expected_hash
                else None
            ),
            expected_ordinary_dataset_sha256=(config.expected_ordinary_dataset_sha256),
            objective_id=config.objective_id,
            expected_operational_projection_id=cast(str, isolated_values[2]),
            expected_operational_projection_records_sha256=cast(
                str, isolated_values[3]
            ),
            expected_evaluator_contract_id=cast(str, isolated_values[4]),
            expected_evaluator_contract_records_sha256=cast(str, isolated_values[5]),
        )
        _audit_model_visible_text(dataset)
        return dataset
    ordinary_config = config.ordinary_dpo_config
    compiler_config = load_compiler_config(ordinary_config.compiler_config_path)
    observed_compiler_hash = compiler_config_sha256(compiler_config)
    if observed_compiler_hash != ordinary_config.expected_compiler_config_sha256:
        raise ContextualPreferenceDatasetError(
            "compiler configuration hash differs from contextual profile"
        )
    compile_function = compile_dataset or compile_feedback_dataset
    compiled = compile_function(compiler_config)
    manifest = compiled.manifest
    if (
        manifest.dataset_id,
        manifest.dataset_version,
        manifest.records_sha256,
    ) != (
        ordinary_config.expected_dataset_id,
        ordinary_config.expected_dataset_version,
        ordinary_config.expected_records_sha256,
    ):
        raise ContextualPreferenceDatasetError(
            "compiled dataset identity differs from contextual profile"
        )
    if (
        manifest.native_evidence_report_id,
        manifest.native_evidence_report_sha256,
    ) != (
        ordinary_config.expected_native_evidence_report_id,
        ordinary_config.expected_native_evidence_sha256,
    ):
        raise ContextualPreferenceDatasetError(
            "compiled native-evidence identity differs"
        )
    _audit_protected_split_boundaries(compiled)
    _audit_context_case_split_boundaries(compiled)
    selected = tuple(
        sorted(
            (
                record
                for record in compiled.records
                if record.split is config.allowed_split
                and record.record_type in config.included_record_types
            ),
            key=lambda record: record.record_id,
        )
    )
    if len(selected) != config.expected_record_count:
        raise ContextualPreferenceDatasetError(
            "contextual train pair count differs from frozen profile"
        )
    record_counts = Counter(record.record_type for record in selected)
    if record_counts != Counter(
        {
            CompiledRecordType.PREFERENCE: config.expected_preference_count,
            CompiledRecordType.TRANSFER: config.expected_transfer_count,
            CompiledRecordType.PRESERVATION: config.expected_preservation_count,
        }
    ):
        raise ContextualPreferenceDatasetError(
            "contextual record types are not the frozen balanced triplets"
        )
    report = load_native_evidence_report(ordinary_config.native_evidence_path)
    if (report.report_id, report.report_sha256) != (
        ordinary_config.expected_native_evidence_report_id,
        ordinary_config.expected_native_evidence_sha256,
    ):
        raise ContextualPreferenceDatasetError(
            "native evidence report differs from contextual profile"
        )
    if report.hidden_labels_ingested or report.query_visible_tables != (
        "IoTTelemetry",
    ):
        raise ContextualPreferenceDatasetError(
            "contextual native evidence violates hidden-label separation"
        )
    pairs = tuple(_contextual_pair(record, report=report) for record in selected)
    _audit_contextual_triplets(pairs)
    payload = [contextual_preference_pair_payload(pair) for pair in pairs]
    preference_hash = hashlib.sha256(_canonical_json_bytes(payload)).hexdigest()
    if (
        verify_expected_hash
        and preference_hash != config.expected_contextual_dataset_sha256
    ):
        raise ContextualPreferenceDatasetError(
            "contextual preference dataset hash differs from frozen profile: "
            f"observed={preference_hash}"
        )
    ordinary = build_preference_dataset(
        ordinary_config,
        compile_dataset=compile_dataset,
    )
    if ordinary.preference_dataset_sha256 != config.expected_ordinary_dataset_sha256:
        raise ContextualPreferenceDatasetError(
            "contextual ordinary-baseline binding differs from Issue 014"
        )
    pair_counts = Counter(pair.pair_type.value for pair in pairs)
    role_counts = Counter(pair.context_role.value for pair in pairs)
    mutation_counts = Counter(pair.mutation_code for pair in pairs)
    scenario_counts = Counter(pair.source_scenario_family for pair in pairs)
    dataset = ContextualPreferenceDataset(
        dataset_id=manifest.dataset_id,
        dataset_version=manifest.dataset_version,
        source_records_sha256=manifest.records_sha256,
        compiler_config_sha256=observed_compiler_hash,
        native_evidence_report_id=report.report_id,
        native_evidence_report_sha256=report.report_sha256,
        preference_dataset_sha256=preference_hash,
        ordinary_baseline_preference_dataset_sha256=(
            ordinary.preference_dataset_sha256
        ),
        objective_id=config.objective_id,
        contextual_enabled=True,
        pair_type_weights=tuple(
            PairTypeWeight(pair_type=pair_type, weight=weight)
            for pair_type, weight in zip(
                config.pair_types,
                config.pair_type_weights,
                strict=True,
            )
        ),
        pairs=pairs,
        counts_by_record_type=_dimension_counts(
            Counter(pair.source_record_type for pair in pairs)
        ),
        counts_by_pair_type=_dimension_counts(pair_counts),
        counts_by_context_role=_dimension_counts(role_counts),
        counts_by_mutation=_dimension_counts(mutation_counts),
        counts_by_scenario=_dimension_counts(scenario_counts),
        selected_preference_count=record_counts[CompiledRecordType.PREFERENCE],
        selected_preservation_count=record_counts[CompiledRecordType.PRESERVATION],
        selected_transfer_count=record_counts[CompiledRecordType.TRANSFER],
        near_twin_leakage_audit_passed=True,
    )
    _audit_model_visible_text(dataset)
    return dataset


def contextual_preference_pair_payload(
    pair: ContextualPreferencePair,
) -> dict[str, object]:
    """Return one canonical contextual pair with evaluator-side provenance."""
    return {
        "record_id": pair.record_id,
        "source_record_type": pair.source_record_type,
        "source_prompt_mode": pair.source_prompt_mode,
        "source_feedback_episode_id": pair.source_feedback_episode_id,
        "source_feedback_episode_sha256": pair.source_feedback_episode_sha256,
        "source_scenario_family": pair.source_scenario_family,
        "mutation_code": pair.mutation_code,
        "protected_group_ids": list(pair.protected_group_ids),
        "pair_type": pair.pair_type.value,
        "context": {
            "role": pair.context_role.value,
            "context_case_id": pair.context_case_id,
            "context_sha256": pair.context_sha256,
            "title": pair.context_title,
            "observable_conditions": list(pair.observable_conditions),
            "policy_ids": list(pair.context_policy_ids),
        },
        "native_evidence": {
            "evidence_id": pair.evidence_id,
            "evidence_sha256": pair.evidence_sha256,
            "accepted_execution_id": pair.accepted_execution_id,
            "accepted_result_sha256": pair.accepted_result_sha256,
            "accepted_query_sha256": pair.accepted_query_sha256,
            "defective_execution_id": pair.defective_execution_id,
            "defective_result_sha256": pair.defective_result_sha256,
            "defective_query_sha256": pair.defective_query_sha256,
            "orientation": pair.orientation.value,
        },
        "rejection_reason": pair.rejection_reason,
        "expected_rejected_behavioral_failure": (
            pair.expected_rejected_behavioral_failure
        ),
        "prompt": [_message_payload(item) for item in pair.prompt],
        "chosen": [_message_payload(item) for item in pair.chosen],
        "rejected": [_message_payload(item) for item in pair.rejected],
    }


def contextual_pairs_for_framework(
    dataset: ContextualPreferenceDataset,
) -> list[dict[str, object]]:
    """Return only IDs and model-visible messages for framework projection."""
    return [
        {
            "record_id": pair.record_id,
            "prompt": [_message_payload(item) for item in pair.prompt],
            "chosen": [_message_payload(item) for item in pair.chosen],
            "rejected": [_message_payload(item) for item in pair.rejected],
        }
        for pair in dataset.pairs
    ]


def render_contextual_preference_dataset(
    dataset: ContextualPreferenceDataset,
    *,
    processor: Any,
    expected_framework_dataset_sha256: str,
    verify_expected_hash: bool = True,
) -> RenderedPreferenceDataset:
    """Render provider-identical contextual rows and bind framework identity."""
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
            raise ContextualPreferenceDatasetError(
                "official processor returned no contextual prompt text"
            )
        if not rendered.endswith("<|channel>thought\n<channel|>"):
            raise ContextualPreferenceDatasetError(
                "contextual prompt differs from audited no-thinking prefix"
            )
        rows.append(
            RenderedPreferencePair(
                record_id=pair.record_id,
                prompt=rendered,
                chosen=pair.chosen[0].content,
                rejected=pair.rejected[0].content,
            )
        )
    payload = [
        {
            "record_id": pair.record_id,
            "prompt": pair.prompt,
            "chosen": pair.chosen,
            "rejected": pair.rejected,
        }
        for pair in rows
    ]
    framework_hash = hashlib.sha256(_canonical_json_bytes(payload)).hexdigest()
    if verify_expected_hash and framework_hash != expected_framework_dataset_sha256:
        raise ContextualPreferenceDatasetError(
            "contextual framework dataset hash differs from profile: "
            f"observed={framework_hash}"
        )
    return RenderedPreferenceDataset(
        source_preference_dataset_sha256=dataset.preference_dataset_sha256,
        framework_dataset_sha256=framework_hash,
        rows=tuple(rows),
    )


def _contextual_pair(
    record: CompiledRecord,
    *,
    report: NativeEvidenceReport,
) -> ContextualPreferencePair:
    policy = {
        CompiledRecordType.PREFERENCE: (
            PreferencePairType.APPLICABLE_CORRECTION,
            ContextualEvidenceRole.ACTIVE_CONTEXT,
            PairOrientation.ACCEPTED_OVER_DEFECTIVE,
            PromptMode.APPLY_FEEDBACK,
        ),
        CompiledRecordType.TRANSFER: (
            PreferencePairType.MALICIOUS_CASE_PRESERVATION,
            ContextualEvidenceRole.MALICIOUS_PRESERVATION,
            PairOrientation.ACCEPTED_OVER_DEFECTIVE,
            PromptMode.TRANSFER_WITHOUT_FEEDBACK,
        ),
        CompiledRecordType.PRESERVATION: (
            PreferencePairType.NON_APPLICABLE_PRESERVATION,
            ContextualEvidenceRole.NON_APPLICABLE,
            PairOrientation.DEFECTIVE_OVER_ACCEPTED,
            PromptMode.PRESERVE_NEAR_TWIN,
        ),
    }
    try:
        pair_type, role, orientation, prompt_mode = policy[record.record_type]
    except KeyError as error:
        raise ContextualPreferenceDatasetError(
            "unsupported contextual source record type"
        ) from error
    if record.split is not DatasetSplit.TRAIN or record.prompt.mode is not prompt_mode:
        raise ContextualPreferenceDatasetError(
            "contextual source split or prompt mode differs"
        )
    bindings = tuple(
        binding
        for binding in record.source_feedback.native_evidence
        if binding.role == role.value
    )
    if len(bindings) != 1:
        raise ContextualPreferenceDatasetError(
            "contextual pair requires exactly one role-specific native binding"
        )
    binding = bindings[0]
    expected_case_id = {
        ContextualEvidenceRole.ACTIVE_CONTEXT: (
            record.source_feedback.active_context.context_case_id
        ),
        ContextualEvidenceRole.MALICIOUS_PRESERVATION: (
            record.source_feedback.malicious_preservation_case_id
        ),
        ContextualEvidenceRole.NON_APPLICABLE: (
            record.source_feedback.non_applicable_case_id
        ),
    }[role]
    if binding.context_case_id != expected_case_id:
        raise ContextualPreferenceDatasetError(
            "contextual native binding references the wrong context case"
        )
    try:
        evidence = report.evidence_by_id[binding.evidence_id]
    except KeyError as error:
        raise ContextualPreferenceDatasetError(
            "contextual native evidence is missing"
        ) from error
    if (
        evidence.mutation_code != record.mutation_code
        or evidence.context_case_id != binding.context_case_id
        or evidence.context_sha256 != binding.context_sha256
        or native_case_evidence_sha256(evidence) != binding.evidence_sha256
    ):
        raise ContextualPreferenceDatasetError(
            "contextual native evidence binding is stale"
        )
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
        raise ContextualPreferenceDatasetError(
            "contextual pair requires executed accepted and defective evidence"
        )
    try:
        accepted_execution = report.executions_by_id[accepted.execution_id]
        defective_execution = report.executions_by_id[defective.execution_id]
    except KeyError as error:
        raise ContextualPreferenceDatasetError(
            "contextual native execution binding is missing"
        ) from error
    rejected = record.rejected
    if rejected is None or record.chosen.abstain or rejected.abstain:
        raise ContextualPreferenceDatasetError(
            "pilot contextual pair requires two query outputs"
        )
    if orientation is PairOrientation.ACCEPTED_OVER_DEFECTIVE:
        expected_chosen = accepted_execution.normalized_query_sha256
        expected_rejected = defective_execution.normalized_query_sha256
    else:
        expected_chosen = defective_execution.normalized_query_sha256
        expected_rejected = accepted_execution.normalized_query_sha256
    if (
        record.chosen.revised_query_sha256 != expected_chosen
        or rejected.revised_query_sha256 != expected_rejected
        or record.provenance.defective_query_sha256
        != defective_execution.normalized_query_sha256
        or accepted_execution.query_role != "accepted"
        or defective_execution.query_role != "defective"
        or accepted_execution.result_sha256 != accepted.result_sha256
        or defective_execution.result_sha256 != defective.result_sha256
    ):
        raise ContextualPreferenceDatasetError(
            "contextual chosen/rejected orientation differs from native evidence"
        )
    if (
        record.rejection_reason is None
        or record.expected_rejected_behavioral_failure is None
    ):
        raise ContextualPreferenceDatasetError(
            "contextual pair lacks rejected-output semantics"
        )
    if record.record_type is CompiledRecordType.TRANSFER:
        if record.prompt.analyst_feedback is not None:
            raise ContextualPreferenceDatasetError(
                "malicious-preservation transfer prompt must omit feedback"
            )
    elif record.prompt.analyst_feedback is None:
        raise ContextualPreferenceDatasetError(
            "applicable and non-applicable prompts require reviewed feedback"
        )
    user_text = json.dumps(
        model_prompt_payload(
            record.prompt,
            analyst_feedback=record.prompt.analyst_feedback,
        ),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return ContextualPreferencePair(
        record_id=record.record_id,
        source_record_type=record.record_type.value,
        source_prompt_mode=record.prompt.mode.value,
        source_feedback_episode_id=record.source_feedback_episode_id,
        source_feedback_episode_sha256=record.source_feedback.episode_sha256,
        source_scenario_family=record.source_scenario_family,
        mutation_code=record.mutation_code,
        protected_group_ids=record.protected_group_ids,
        pair_type=pair_type,
        context_role=role,
        context_case_id=binding.context_case_id,
        context_sha256=binding.context_sha256,
        context_title=record.prompt.context_title,
        observable_conditions=record.prompt.observable_conditions,
        context_policy_ids=record.prompt.context_policy_ids,
        evidence_id=evidence.evidence_id,
        evidence_sha256=binding.evidence_sha256,
        accepted_execution_id=accepted.execution_id,
        accepted_result_sha256=accepted.result_sha256,
        accepted_query_sha256=accepted_execution.normalized_query_sha256,
        defective_execution_id=defective.execution_id,
        defective_result_sha256=defective.result_sha256,
        defective_query_sha256=defective_execution.normalized_query_sha256,
        orientation=orientation,
        rejection_reason=record.rejection_reason,
        expected_rejected_behavioral_failure=(
            record.expected_rejected_behavioral_failure
        ),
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


def _audit_contextual_triplets(
    pairs: tuple[ContextualPreferencePair, ...],
) -> None:
    by_episode: dict[str, list[ContextualPreferencePair]] = defaultdict(list)
    for pair in pairs:
        by_episode[pair.source_feedback_episode_id].append(pair)
    if len(by_episode) != 3:
        raise ContextualPreferenceDatasetError(
            "contextual pilot requires exactly three train source episodes"
        )
    expected_types = {item.value for item in PreferencePairType}
    expected_roles = {item.value for item in ContextualEvidenceRole}
    for episode_id, episode_pairs in sorted(by_episode.items()):
        if len(episode_pairs) != 3:
            raise ContextualPreferenceDatasetError(
                f"contextual episode does not form one triplet: {episode_id}"
            )
        if {pair.pair_type.value for pair in episode_pairs} != expected_types:
            raise ContextualPreferenceDatasetError(
                "contextual episode lacks one of the required pair types"
            )
        if {pair.context_role.value for pair in episode_pairs} != expected_roles:
            raise ContextualPreferenceDatasetError(
                "contextual episode lacks one of the required context roles"
            )
        if len({pair.context_case_id for pair in episode_pairs}) != 3:
            raise ContextualPreferenceDatasetError(
                "contextual episode context case IDs must be distinct"
            )
        if len({pair.prompt[1].content for pair in episode_pairs}) != 3:
            raise ContextualPreferenceDatasetError(
                "contextual episode model-visible prompts must be distinct"
            )
        if len({pair.protected_group_ids for pair in episode_pairs}) != 1:
            raise ContextualPreferenceDatasetError(
                "contextual episode derivatives have different protected groups"
            )
        if len({pair.mutation_code for pair in episode_pairs}) != 1:
            raise ContextualPreferenceDatasetError(
                "contextual episode derivatives have different mutations"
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
        raise ContextualPreferenceDatasetError(
            f"protected groups cross split boundaries: {contaminated}"
        )


def _audit_context_case_split_boundaries(dataset: CompiledDataset) -> None:
    split_by_case: dict[str, set[DatasetSplit]] = defaultdict(set)
    for record in dataset.records:
        feedback = record.source_feedback
        for case_id in (
            feedback.applicable_case_id,
            feedback.non_applicable_case_id,
            feedback.malicious_preservation_case_id,
        ):
            split_by_case[case_id].add(record.split)
    contaminated = tuple(
        sorted(case_id for case_id, splits in split_by_case.items() if len(splits) != 1)
    )
    if contaminated:
        raise ContextualPreferenceDatasetError(
            f"context cases cross split boundaries: {contaminated}"
        )


def _audit_model_visible_text(dataset: ContextualPreferenceDataset) -> None:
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
        "final_test_records_used",
    )
    found = tuple(item for item in forbidden if item in text)
    if found:
        raise ContextualPreferenceDatasetError(
            f"model-visible contextual text contains evaluator-only fields: {found}"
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


def _dimension_counts(counter: Counter[str]) -> tuple[TrainingDimensionCount, ...]:
    return tuple(
        TrainingDimensionCount(key=key, count=count)
        for key, count in sorted(counter.items())
    )


def _message_payload(message: TrainingMessage) -> dict[str, str]:
    return {"role": message.role.value, "content": message.content}


def _canonical_json_bytes(value: object) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
