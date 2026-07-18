"""Canonical immutable records for Gemma preflight, SFT, and reload checks."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
from collections.abc import Mapping
from dataclasses import asdict, dataclass, is_dataclass
from datetime import UTC, datetime
from enum import Enum, StrEnum
from math import isfinite
from pathlib import Path, PurePosixPath
from typing import cast

from cvf_iotql.models import ModelDescriptor
from cvf_iotql.training.models import (
    PairTypeWeight,
    PreferencePairType,
    TrainingDimensionCount,
)
from cvf_iotql.training.runtime import (
    CudaMemory,
    ParameterInspection,
    RuntimeEnvironment,
)


class RunStatus(StrEnum):
    """Terminal status retained by every model-engineering record."""

    COMPLETED = "completed"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class FailureRecord:
    """Normalized failure without credentials or unrestricted trace content."""

    stage: str
    error_type: str
    message: str
    mitigation_attempts: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if (
            not self.stage.strip()
            or not self.error_type.strip()
            or not self.message.strip()
        ):
            raise ValueError("failure stage, type, and message must be non-empty")


@dataclass(frozen=True, slots=True)
class RepositoryIdentity:
    """Committed source identity required by future model-engineering runs."""

    git_commit: str
    git_branch: str
    git_dirty: bool | None
    git_tree: str = "unavailable"
    source_tree_sha256: str = "unavailable"

    def __post_init__(self) -> None:
        if (
            self.git_commit != "unavailable"
            and re.fullmatch(r"[a-f0-9]{40}", self.git_commit) is None
        ):
            raise ValueError("git_commit must be a Git object ID")
        if (
            self.git_tree != "unavailable"
            and re.fullmatch(r"[a-f0-9]{40}", self.git_tree) is None
        ):
            raise ValueError("git_tree must be a Git tree object ID")
        if self.source_tree_sha256 != "unavailable":
            _require_digest(self.source_tree_sha256, field_name="source_tree_sha256")


@dataclass(frozen=True, slots=True)
class TrainingDataCustody:
    """Explicit train-only artifact and model/evaluator separation attestation."""

    policy_id: str
    train_artifact_path: PurePosixPath
    train_artifact_sha256: str
    train_records_sha256: str
    operational_projection_id: str
    operational_projection_records_sha256: str
    evaluator_contract_id: str
    evaluator_contract_records_sha256: str
    validation_artifact_loaded: bool
    final_test_artifact_loaded: bool
    runtime_native_evidence_loaded: bool
    rag_corpus_split: str
    all_framework_records_train_scoped: bool

    def __post_init__(self) -> None:
        if self.policy_id != "explicit-train-artifact-only-v1":
            raise ValueError("unsupported training data-custody policy")
        if (
            self.train_artifact_path.is_absolute()
            or ".." in self.train_artifact_path.parts
        ):
            raise ValueError("train artifact path must remain repository-relative")
        for field_name in (
            "operational_projection_id",
            "evaluator_contract_id",
        ):
            if not getattr(self, field_name).strip():
                raise ValueError(f"{field_name} must be non-empty")
        for field_name in (
            "train_artifact_sha256",
            "train_records_sha256",
            "operational_projection_records_sha256",
            "evaluator_contract_records_sha256",
        ):
            _require_digest(getattr(self, field_name), field_name=field_name)
        if (
            self.validation_artifact_loaded
            or self.final_test_artifact_loaded
            or self.runtime_native_evidence_loaded
            or self.rag_corpus_split != "train"
            or not self.all_framework_records_train_scoped
        ):
            raise ValueError("training data custody is not train-only")


def explicit_train_data_custody(
    *,
    train_artifact_path: Path | None,
    train_artifact_sha256: str | None,
    train_records_sha256: str,
    operational_projection_id: str | None,
    operational_projection_records_sha256: str | None,
    evaluator_contract_id: str | None,
    evaluator_contract_records_sha256: str | None,
) -> TrainingDataCustody | None:
    """Build complete custody for remediated profiles or no custody for legacy."""
    optional = (
        train_artifact_path,
        train_artifact_sha256,
        operational_projection_id,
        operational_projection_records_sha256,
        evaluator_contract_id,
        evaluator_contract_records_sha256,
    )
    if all(value is None for value in optional):
        return None
    if any(value is None for value in optional):
        raise ValueError("explicit train custody inputs are incomplete")
    assert train_artifact_path is not None
    assert train_artifact_sha256 is not None
    assert operational_projection_id is not None
    assert operational_projection_records_sha256 is not None
    assert evaluator_contract_id is not None
    assert evaluator_contract_records_sha256 is not None
    return TrainingDataCustody(
        policy_id="explicit-train-artifact-only-v1",
        train_artifact_path=PurePosixPath(train_artifact_path.as_posix()),
        train_artifact_sha256=train_artifact_sha256,
        train_records_sha256=train_records_sha256,
        operational_projection_id=operational_projection_id,
        operational_projection_records_sha256=(operational_projection_records_sha256),
        evaluator_contract_id=evaluator_contract_id,
        evaluator_contract_records_sha256=evaluator_contract_records_sha256,
        validation_artifact_loaded=False,
        final_test_artifact_loaded=False,
        runtime_native_evidence_loaded=False,
        rag_corpus_split="train",
        all_framework_records_train_scoped=True,
    )


@dataclass(frozen=True, slots=True)
class ModelInspection:
    """Measured processor, template, vocabulary, dtype, and parameter scope."""

    chat_template_sha256: str
    vocabulary_size_before: int
    vocabulary_size_after: int
    compute_dtype: str
    parameters: ParameterInspection

    def __post_init__(self) -> None:
        _require_digest(self.chat_template_sha256, field_name="chat_template_sha256")
        if self.vocabulary_size_before <= 0:
            raise ValueError("vocabulary size must be positive")
        if self.vocabulary_size_after != self.vocabulary_size_before:
            raise ValueError("tokenizer vocabulary changed during model preparation")
        if self.compute_dtype not in {"bfloat16", "float16"}:
            raise ValueError("unsupported measured compute dtype")


@dataclass(frozen=True, slots=True)
class PreflightManifest:
    """One completed or failed Gemma 4 preflight observation."""

    schema_version: int
    artifact_kind: str
    run_id: str
    created_at_utc: str
    completed_at_utc: str
    status: RunStatus
    smoke_only: bool
    research_result: bool
    final_test_records_used: bool
    model: ModelDescriptor
    model_config_sha256: str
    repository: RepositoryIdentity
    environment: RuntimeEnvironment | None
    inspection: ModelInspection | None
    memory: CudaMemory
    failure: FailureRecord | None

    def __post_init__(self) -> None:
        if self.schema_version != 1 or self.artifact_kind != "gemma4_preflight":
            raise ValueError("preflight manifest identity is unsupported")
        _validate_common(
            run_id=self.run_id,
            created_at=self.created_at_utc,
            completed_at=self.completed_at_utc,
            smoke_only=self.smoke_only,
            research_result=self.research_result,
            final_test_records_used=self.final_test_records_used,
        )
        _require_digest(self.model_config_sha256, field_name="model_config_sha256")
        if self.status is RunStatus.COMPLETED:
            if self.environment is None or self.inspection is None or self.failure:
                raise ValueError(
                    "completed preflight requires inspection and no failure"
                )
        elif self.failure is None:
            raise ValueError("failed preflight requires a failure record")


@dataclass(frozen=True, slots=True)
class SFTManifest:
    """One completed or failed adapter-only SFT smoke run."""

    schema_version: int
    artifact_kind: str
    run_id: str
    created_at_utc: str
    completed_at_utc: str
    status: RunStatus
    smoke_only: bool
    research_result: bool
    final_test_records_used: bool
    model: ModelDescriptor
    model_config_sha256: str
    training_config_sha256: str
    repository: RepositoryIdentity
    data_custody: TrainingDataCustody | None
    environment: RuntimeEnvironment | None
    inspection: ModelInspection | None
    memory: CudaMemory
    dataset_id: str
    dataset_version: int
    source_records_sha256: str
    training_dataset_sha256: str | None
    compiler_config_sha256: str
    source_record_ids: tuple[str, ...]
    protected_group_ids: tuple[str, ...]
    training_seed: int
    configured_max_steps: int
    completed_optimizer_steps: int
    max_length: int
    per_device_train_batch_size: int
    gradient_accumulation_steps: int
    learning_rate: float
    lora_rank: int
    lora_alpha: int
    lora_dropout: float
    adapter_path: PurePosixPath | None
    adapter_sha256: str | None
    final_training_loss: float | None
    failure: FailureRecord | None

    def __post_init__(self) -> None:
        if self.schema_version not in {1, 2} or self.artifact_kind != "sft_training":
            raise ValueError("SFT manifest identity is unsupported")
        if (self.schema_version == 1) != (self.data_custody is None):
            raise ValueError("SFT manifest data custody differs from schema")
        _validate_common(
            run_id=self.run_id,
            created_at=self.created_at_utc,
            completed_at=self.completed_at_utc,
            smoke_only=self.smoke_only,
            research_result=self.research_result,
            final_test_records_used=self.final_test_records_used,
        )
        for field_name in (
            "model_config_sha256",
            "training_config_sha256",
            "source_records_sha256",
            "compiler_config_sha256",
        ):
            _require_digest(getattr(self, field_name), field_name=field_name)
        if self.training_dataset_sha256 is not None:
            _require_digest(
                self.training_dataset_sha256,
                field_name="training_dataset_sha256",
            )
        if self.dataset_version <= 0 or not self.dataset_id.strip():
            raise ValueError("dataset identity is invalid")
        if len(set(self.source_record_ids)) != len(self.source_record_ids):
            raise ValueError("source_record_ids must be unique")
        if len(set(self.protected_group_ids)) != len(self.protected_group_ids):
            raise ValueError("protected_group_ids must be unique")
        if self.training_seed < 0 or self.configured_max_steps <= 0:
            raise ValueError("training seed or configured steps are invalid")
        if not 0 <= self.completed_optimizer_steps <= self.configured_max_steps:
            raise ValueError("completed optimizer steps are invalid")
        if self.status is RunStatus.COMPLETED:
            if (
                self.environment is None
                or self.inspection is None
                or not self.source_record_ids
                or not self.protected_group_ids
                or self.training_dataset_sha256 is None
                or self.adapter_path is None
                or self.adapter_sha256 is None
                or self.completed_optimizer_steps <= 0
                or self.failure is not None
            ):
                raise ValueError("completed SFT run lacks required measured outputs")
            _require_digest(self.adapter_sha256, field_name="adapter_sha256")
        elif self.failure is None:
            raise ValueError("failed SFT run requires a failure record")


@dataclass(frozen=True, slots=True)
class DPOManifest:
    """One completed or failed fixed-reference ordinary-DPO smoke run."""

    schema_version: int
    artifact_kind: str
    run_id: str
    created_at_utc: str
    completed_at_utc: str
    status: RunStatus
    smoke_only: bool
    research_result: bool
    final_test_records_used: bool
    hidden_labels_available_to_model: bool
    model: ModelDescriptor
    model_config_sha256: str
    profile_config_sha256: str
    resolved_training_config_sha256: str
    repository: RepositoryIdentity
    data_custody: TrainingDataCustody | None
    environment: RuntimeEnvironment | None
    inspection: ModelInspection | None
    memory: CudaMemory
    dataset_id: str
    dataset_version: int
    source_records_sha256: str
    preference_dataset_sha256: str | None
    framework_dataset_sha256: str | None
    compiler_config_sha256: str
    native_evidence_report_id: str
    native_evidence_report_sha256: str
    source_record_ids: tuple[str, ...]
    source_feedback_episode_ids: tuple[str, ...]
    source_scenario_families: tuple[str, ...]
    mutation_codes: tuple[str, ...]
    protected_group_ids: tuple[str, ...]
    pair_types: tuple[str, ...]
    selected_preference_count: int
    selected_preservation_count: int
    selected_transfer_count: int
    prompt_rendering_policy_id: str
    dataset_materialization_policy_id: str
    frozen_checkpoint_id: str
    frozen_checkpoint_config_sha256: str
    frozen_sft_adapter_path: PurePosixPath
    frozen_sft_adapter_sha256: str
    reference_policy_id: str
    reference_storage_policy_id: str
    train_adapter_name: str
    reference_adapter_name: str
    reference_adapter_tensor_sha256_before: str | None
    reference_adapter_tensor_sha256_after: str | None
    fixed_reference_unchanged: bool
    reference_logps_path: PurePosixPath | None
    reference_logps_sha256: str | None
    reference_logps_reloaded: bool
    truncation_audit_path: PurePosixPath | None
    truncation_audit_sha256: str | None
    truncation_audit_passed: bool
    diagnostics_path: PurePosixPath | None
    diagnostics_sha256: str | None
    training_seed: int
    configured_max_steps: int
    completed_optimizer_steps: int
    max_length: int
    per_device_train_batch_size: int
    gradient_accumulation_steps: int
    learning_rate: float
    loss_type: str
    beta: float
    adapter_path: PurePosixPath | None
    adapter_sha256: str | None
    final_training_loss: float | None
    performance_benchmark: bool
    failure: FailureRecord | None

    def __post_init__(self) -> None:
        if self.schema_version not in {1, 2} or self.artifact_kind != "dpo_training":
            raise ValueError("DPO manifest identity is unsupported")
        if (self.schema_version == 1) != (self.data_custody is None):
            raise ValueError("DPO manifest data custody differs from schema")
        _validate_common(
            run_id=self.run_id,
            created_at=self.created_at_utc,
            completed_at=self.completed_at_utc,
            smoke_only=self.smoke_only,
            research_result=self.research_result,
            final_test_records_used=self.final_test_records_used,
        )
        if self.hidden_labels_available_to_model or self.performance_benchmark:
            raise ValueError("DPO smoke cannot expose labels or claim a benchmark")
        for field_name in (
            "model_config_sha256",
            "profile_config_sha256",
            "resolved_training_config_sha256",
            "source_records_sha256",
            "compiler_config_sha256",
            "native_evidence_report_sha256",
            "frozen_checkpoint_config_sha256",
            "frozen_sft_adapter_sha256",
        ):
            _require_digest(getattr(self, field_name), field_name=field_name)
        for field_name in (
            "preference_dataset_sha256",
            "framework_dataset_sha256",
            "reference_adapter_tensor_sha256_before",
            "reference_adapter_tensor_sha256_after",
            "reference_logps_sha256",
            "truncation_audit_sha256",
            "diagnostics_sha256",
            "adapter_sha256",
        ):
            value = getattr(self, field_name)
            if value is not None:
                _require_digest(value, field_name=field_name)
        for field_name in (
            "dataset_id",
            "native_evidence_report_id",
            "frozen_checkpoint_id",
            "reference_policy_id",
            "reference_storage_policy_id",
            "train_adapter_name",
            "reference_adapter_name",
            "loss_type",
            "prompt_rendering_policy_id",
            "dataset_materialization_policy_id",
        ):
            if not getattr(self, field_name).strip():
                raise ValueError(f"{field_name} must be non-empty")
        if self.dataset_version <= 0:
            raise ValueError("DPO dataset version must be positive")
        for field_name in (
            "source_record_ids",
            "source_feedback_episode_ids",
            "source_scenario_families",
            "mutation_codes",
            "protected_group_ids",
            "pair_types",
        ):
            values = getattr(self, field_name)
            if len(values) != len(set(values)):
                raise ValueError(f"{field_name} must contain unique values")
        if self.selected_preference_count < 0:
            raise ValueError("selected preference count cannot be negative")
        if self.selected_preservation_count != 0 or self.selected_transfer_count != 0:
            raise ValueError("ordinary DPO cannot select preservation or transfer")
        if self.training_seed < 0 or self.configured_max_steps <= 0:
            raise ValueError("DPO seed or configured steps are invalid")
        if not 0 <= self.completed_optimizer_steps <= self.configured_max_steps:
            raise ValueError("DPO completed optimizer steps are invalid")
        if not isfinite(self.learning_rate) or self.learning_rate <= 0:
            raise ValueError("DPO learning rate must be finite and positive")
        if not isfinite(self.beta) or self.beta <= 0:
            raise ValueError("DPO beta must be finite and positive")
        if self.final_training_loss is not None and not isfinite(
            self.final_training_loss
        ):
            raise ValueError("DPO training loss must be finite")
        if self.status is RunStatus.COMPLETED:
            if (
                self.environment is None
                or self.inspection is None
                or self.preference_dataset_sha256 is None
                or self.framework_dataset_sha256 is None
                or not self.source_record_ids
                or self.selected_preference_count != len(self.source_record_ids)
                or self.reference_adapter_tensor_sha256_before is None
                or self.reference_adapter_tensor_sha256_after is None
                or not self.fixed_reference_unchanged
                or self.reference_logps_path is None
                or self.reference_logps_sha256 is None
                or not self.reference_logps_reloaded
                or self.truncation_audit_path is None
                or self.truncation_audit_sha256 is None
                or not self.truncation_audit_passed
                or self.diagnostics_path is None
                or self.diagnostics_sha256 is None
                or self.adapter_path is None
                or self.adapter_sha256 is None
                or self.completed_optimizer_steps <= 0
                or self.final_training_loss is None
                or self.failure is not None
            ):
                raise ValueError("completed DPO run lacks required measured outputs")
            if (
                self.reference_adapter_tensor_sha256_before
                != self.reference_adapter_tensor_sha256_after
            ):
                raise ValueError("fixed DPO reference changed during optimization")
        elif self.failure is None:
            raise ValueError("failed DPO run requires a failure record")


@dataclass(frozen=True, slots=True)
class ContextualDPOManifest:
    """One contextual-plus-preservation DPO engineering smoke run."""

    schema_version: int
    artifact_kind: str
    run_id: str
    created_at_utc: str
    completed_at_utc: str
    status: RunStatus
    smoke_only: bool
    research_result: bool
    final_test_records_used: bool
    hidden_labels_available_to_model: bool
    method: str
    contextual_enabled: bool
    ordinary_baseline_mode_id: str
    ordinary_profile_config_sha256: str
    ordinary_baseline_preference_dataset_sha256: str
    objective_id: str
    pair_type_weights: tuple[PairTypeWeight, ...]
    model: ModelDescriptor
    model_config_sha256: str
    code_sha256: str
    profile_config_sha256: str
    resolved_training_config_sha256: str
    repository: RepositoryIdentity
    data_custody: TrainingDataCustody | None
    environment: RuntimeEnvironment | None
    inspection: ModelInspection | None
    memory: CudaMemory
    dataset_id: str
    dataset_version: int
    source_records_sha256: str
    preference_dataset_sha256: str | None
    framework_dataset_sha256: str | None
    compiler_config_sha256: str
    native_evidence_report_id: str
    native_evidence_report_sha256: str
    source_record_ids: tuple[str, ...]
    source_feedback_episode_ids: tuple[str, ...]
    source_scenario_families: tuple[str, ...]
    mutation_codes: tuple[str, ...]
    protected_group_ids: tuple[str, ...]
    pair_types: tuple[str, ...]
    counts_by_record_type: tuple[TrainingDimensionCount, ...]
    counts_by_pair_type: tuple[TrainingDimensionCount, ...]
    counts_by_context_role: tuple[TrainingDimensionCount, ...]
    counts_by_mutation: tuple[TrainingDimensionCount, ...]
    counts_by_scenario: tuple[TrainingDimensionCount, ...]
    selected_preference_count: int
    selected_preservation_count: int
    selected_transfer_count: int
    near_twin_leakage_audit_passed: bool
    prompt_rendering_policy_id: str
    dataset_materialization_policy_id: str
    frozen_checkpoint_id: str
    frozen_checkpoint_config_sha256: str
    frozen_sft_adapter_path: PurePosixPath
    frozen_sft_adapter_sha256: str
    reference_policy_id: str
    reference_storage_policy_id: str
    train_adapter_name: str
    reference_adapter_name: str
    reference_adapter_tensor_sha256_before: str | None
    reference_adapter_tensor_sha256_after: str | None
    fixed_reference_unchanged: bool
    reference_logps_path: PurePosixPath | None
    reference_logps_sha256: str | None
    reference_logps_reloaded: bool
    truncation_audit_path: PurePosixPath | None
    truncation_audit_sha256: str | None
    truncation_audit_passed: bool
    diagnostics_path: PurePosixPath | None
    diagnostics_sha256: str | None
    training_seed: int
    configured_max_steps: int
    completed_optimizer_steps: int
    max_length: int
    per_device_train_batch_size: int
    gradient_accumulation_steps: int
    learning_rate: float
    loss_type: str
    beta: float
    adapter_path: PurePosixPath | None
    adapter_sha256: str | None
    final_training_loss: float | None
    performance_benchmark: bool
    failure: FailureRecord | None

    def __post_init__(self) -> None:
        if (
            self.schema_version not in {1, 2}
            or self.artifact_kind != "contextual_dpo_training"
        ):
            raise ValueError("contextual DPO manifest identity is unsupported")
        if (self.schema_version == 1) != (self.data_custody is None):
            raise ValueError("contextual manifest data custody differs from schema")
        _validate_common(
            run_id=self.run_id,
            created_at=self.created_at_utc,
            completed_at=self.completed_at_utc,
            smoke_only=self.smoke_only,
            research_result=self.research_result,
            final_test_records_used=self.final_test_records_used,
        )
        if self.hidden_labels_available_to_model or self.performance_benchmark:
            raise ValueError("contextual DPO cannot expose labels or claim a benchmark")
        if (
            self.method != "contextual_preservation_dpo_qlora"
            or not self.contextual_enabled
            or self.ordinary_baseline_mode_id
            not in {
                "exact-issue-014-ordinary-dpo-v1",
                "isolated-operational-ordinary-dpo-v1",
            }
            or self.objective_id != "equal-record-contextual-preservation-dpo-v1"
        ):
            raise ValueError("contextual DPO manifest policy is unsupported")
        for field_name in (
            "ordinary_profile_config_sha256",
            "ordinary_baseline_preference_dataset_sha256",
            "model_config_sha256",
            "code_sha256",
            "profile_config_sha256",
            "resolved_training_config_sha256",
            "source_records_sha256",
            "compiler_config_sha256",
            "native_evidence_report_sha256",
            "frozen_checkpoint_config_sha256",
            "frozen_sft_adapter_sha256",
        ):
            _require_digest(getattr(self, field_name), field_name=field_name)
        for field_name in (
            "preference_dataset_sha256",
            "framework_dataset_sha256",
            "reference_adapter_tensor_sha256_before",
            "reference_adapter_tensor_sha256_after",
            "reference_logps_sha256",
            "truncation_audit_sha256",
            "diagnostics_sha256",
            "adapter_sha256",
        ):
            value = getattr(self, field_name)
            if value is not None:
                _require_digest(value, field_name=field_name)
        for field_name in (
            "dataset_id",
            "native_evidence_report_id",
            "frozen_checkpoint_id",
            "reference_policy_id",
            "reference_storage_policy_id",
            "train_adapter_name",
            "reference_adapter_name",
            "loss_type",
            "prompt_rendering_policy_id",
            "dataset_materialization_policy_id",
        ):
            if not getattr(self, field_name).strip():
                raise ValueError(f"{field_name} must be non-empty")
        if self.dataset_version <= 0:
            raise ValueError("contextual DPO dataset version must be positive")
        for field_name in (
            "source_record_ids",
            "source_feedback_episode_ids",
            "source_scenario_families",
            "mutation_codes",
            "protected_group_ids",
            "pair_types",
        ):
            values = getattr(self, field_name)
            if len(values) != len(set(values)):
                raise ValueError(f"{field_name} must contain unique values")
        if tuple(item.pair_type for item in self.pair_type_weights) != tuple(
            PreferencePairType
        ) or tuple(item.weight for item in self.pair_type_weights) != (1.0, 1.0, 1.0):
            raise ValueError("contextual DPO pair weights differ from frozen policy")
        pair_count = (
            self.selected_preference_count
            + self.selected_preservation_count
            + self.selected_transfer_count
        )
        selected_counts = (
            self.selected_preference_count,
            self.selected_preservation_count,
            self.selected_transfer_count,
        )
        if selected_counts not in {(0, 0, 0), (3, 3, 3)}:
            raise ValueError("contextual DPO requires zero or nine balanced pairs")
        if self.source_record_ids and len(self.source_record_ids) != pair_count:
            raise ValueError("contextual source record count differs from pair count")
        if pair_count == 9 and not self.near_twin_leakage_audit_passed:
            raise ValueError("contextual DPO requires a passing near-twin audit")
        if pair_count == 0 and self.near_twin_leakage_audit_passed:
            raise ValueError("empty contextual data cannot pass near-twin audit")
        for field_name in (
            "counts_by_record_type",
            "counts_by_pair_type",
            "counts_by_context_role",
            "counts_by_mutation",
            "counts_by_scenario",
        ):
            values = getattr(self, field_name)
            keys = tuple(item.key for item in values)
            if len(keys) != len(set(keys)) or tuple(sorted(keys)) != keys:
                raise ValueError(f"{field_name} must have sorted unique keys")
            if sum(item.count for item in values) != pair_count:
                raise ValueError(f"{field_name} does not sum to contextual pairs")
        if self.training_seed < 0 or self.configured_max_steps <= 0:
            raise ValueError("contextual DPO seed or configured steps are invalid")
        if not 0 <= self.completed_optimizer_steps <= self.configured_max_steps:
            raise ValueError("contextual DPO completed steps are invalid")
        if not isfinite(self.learning_rate) or self.learning_rate <= 0:
            raise ValueError("contextual DPO learning rate must be positive")
        if not isfinite(self.beta) or self.beta <= 0:
            raise ValueError("contextual DPO beta must be positive")
        if self.final_training_loss is not None and not isfinite(
            self.final_training_loss
        ):
            raise ValueError("contextual DPO loss must be finite")
        if self.status is RunStatus.COMPLETED:
            if (
                self.environment is None
                or self.inspection is None
                or self.preference_dataset_sha256 is None
                or self.framework_dataset_sha256 is None
                or len(self.source_record_ids) != pair_count
                or self.reference_adapter_tensor_sha256_before is None
                or self.reference_adapter_tensor_sha256_after is None
                or not self.fixed_reference_unchanged
                or self.reference_logps_path is None
                or self.reference_logps_sha256 is None
                or not self.reference_logps_reloaded
                or self.truncation_audit_path is None
                or self.truncation_audit_sha256 is None
                or not self.truncation_audit_passed
                or self.diagnostics_path is None
                or self.diagnostics_sha256 is None
                or self.adapter_path is None
                or self.adapter_sha256 is None
                or self.completed_optimizer_steps <= 0
                or self.final_training_loss is None
                or self.failure is not None
            ):
                raise ValueError(
                    "completed contextual DPO run lacks required measured outputs"
                )
            if (
                self.reference_adapter_tensor_sha256_before
                != self.reference_adapter_tensor_sha256_after
            ):
                raise ValueError(
                    "fixed contextual DPO reference changed during optimization"
                )
        elif self.failure is None:
            raise ValueError("failed contextual DPO run requires a failure record")


@dataclass(frozen=True, slots=True)
class WrittenRecord:
    """Path and exact content hash of one immutable canonical JSON record."""

    path: Path
    sha256: str


class ManifestError(ValueError):
    """Raised when an immutable model-engineering record cannot be written."""


def utc_now_text() -> str:
    """Return a second-precision canonical UTC timestamp."""
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def collect_repository_identity(
    root: Path | None = None, *, require_clean: bool = False
) -> RepositoryIdentity:
    """Collect commit, tree, source hash, and dirty state; optionally fail closed."""
    cwd = root or Path.cwd()
    try:
        commit = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=cwd,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
        branch = subprocess.run(
            ["git", "branch", "--show-current"],
            cwd=cwd,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
        tree = subprocess.run(
            ["git", "rev-parse", "HEAD^{tree}"],
            cwd=cwd,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
        dirty = bool(
            subprocess.run(
                ["git", "status", "--porcelain"],
                cwd=cwd,
                check=True,
                capture_output=True,
                text=True,
            ).stdout.strip()
        )
        source_hash = hash_python_source_tree()
    except (OSError, subprocess.CalledProcessError, ManifestError):
        identity = RepositoryIdentity("unavailable", "unavailable", None)
    else:
        identity = RepositoryIdentity(
            commit or "unavailable",
            branch or "detached",
            dirty,
            tree or "unavailable",
            source_hash,
        )
    if require_clean and (
        identity.git_commit == "unavailable"
        or identity.git_tree == "unavailable"
        or identity.source_tree_sha256 == "unavailable"
        or identity.git_dirty is not False
    ):
        raise ManifestError(
            "training requires a clean committed source identity with Git tree"
        )
    return identity


def write_manifest(
    path: Path,
    manifest: ContextualDPOManifest | DPOManifest | PreflightManifest | SFTManifest,
) -> WrittenRecord:
    """Write one canonical manifest atomically and refuse every overwrite."""
    core = _machine_value(manifest)
    if not isinstance(core, dict):
        raise ManifestError("manifest did not serialize to an object")
    core_bytes = _canonical_json_bytes(core)
    content_hash = hashlib.sha256(core_bytes).hexdigest()
    payload = dict(core)
    payload["manifest_sha256"] = content_hash
    data = _canonical_json_bytes(payload) + b"\n"
    _write_once(path, data)
    verify_manifest_bytes(data)
    return WrittenRecord(path=path, sha256=hashlib.sha256(data).hexdigest())


def write_canonical_record(path: Path, payload: Mapping[str, object]) -> WrittenRecord:
    """Write and reload one arbitrary canonical machine record exactly once."""
    data = _canonical_json_bytes(dict(payload)) + b"\n"
    _write_once(path, data)
    try:
        reloaded = json.loads(path.read_bytes())
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ManifestError(f"cannot reload canonical record: {error}") from error
    if reloaded != dict(payload):
        raise ManifestError("canonical record changed during write/reload")
    return WrittenRecord(path=path, sha256=hashlib.sha256(data).hexdigest())


def verify_manifest_bytes(data: bytes) -> str:
    """Verify the complete stored digest and return its semantic content hash."""
    if not data.endswith(b"\n"):
        raise ManifestError("manifest JSON must be newline terminated")
    try:
        decoded = json.loads(data)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ManifestError(f"invalid manifest JSON: {error}") from error
    if not isinstance(decoded, dict) or "manifest_sha256" not in decoded:
        raise ManifestError("manifest must contain manifest_sha256")
    payload = cast(dict[str, object], decoded)
    observed = payload.pop("manifest_sha256")
    expected = hashlib.sha256(_canonical_json_bytes(payload)).hexdigest()
    if observed != expected:
        raise ManifestError("manifest_sha256 does not match canonical content")
    return expected


def hash_directory(directory: Path) -> str:
    """Hash relative paths and exact bytes for one immutable adapter tree."""
    if not directory.is_dir():
        raise ManifestError(f"adapter directory does not exist: {directory}")
    digest = hashlib.sha256()
    files = tuple(sorted(path for path in directory.rglob("*") if path.is_file()))
    if not files:
        raise ManifestError("adapter directory contains no files")
    for path in files:
        relative = path.relative_to(directory).as_posix().encode("utf-8")
        digest.update(len(relative).to_bytes(8, "big"))
        digest.update(relative)
        data = path.read_bytes()
        digest.update(len(data).to_bytes(8, "big"))
        digest.update(data)
    return digest.hexdigest()


def hash_python_source_tree(
    root: Path | None = None,
) -> str:
    """Hash exact repository Python source bytes without caches or artifacts."""
    source_root = Path(__file__).resolve().parents[1] if root is None else root
    if not source_root.is_dir():
        raise ManifestError(f"Python source tree does not exist: {source_root}")
    files = tuple(sorted(path for path in source_root.rglob("*.py") if path.is_file()))
    if not files:
        raise ManifestError("Python source tree contains no Python files")
    digest = hashlib.sha256()
    for path in files:
        relative = path.relative_to(source_root).as_posix().encode("utf-8")
        digest.update(len(relative).to_bytes(8, "big"))
        digest.update(relative)
        data = path.read_bytes()
        digest.update(len(data).to_bytes(8, "big"))
        digest.update(data)
    return digest.hexdigest()


def safe_run_directory(output_root: Path, run_id: str) -> Path:
    """Return a repository-local ignored output path after strict checks."""
    if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", run_id) is None:
        raise ManifestError("run_id must be path-safe")
    if run_id in {
        "issue-015-12b-contextual-dpo-smoke-seed-14001",
        "issue-015-12b-contextual-dpo-smoke-seed-14001-raw",
    }:
        raise ManifestError(
            "historical Issue 015 run IDs are immutable and cannot be reused"
        )
    if output_root.is_absolute():
        raise ManifestError("model output root must be repository-relative")
    allowed = Path("experiments/outputs").resolve()
    resolved_root = output_root.resolve()
    if resolved_root != allowed and allowed not in resolved_root.parents:
        raise ManifestError("model artifacts must remain under experiments/outputs")
    return output_root / run_id


def _write_once(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError as error:
        raise ManifestError(
            f"refusing to overwrite immutable artifact: {path}"
        ) from error
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
    except Exception:
        path.unlink(missing_ok=True)
        raise


def _machine_value(value: object) -> object:
    if is_dataclass(value) and not isinstance(value, type):
        return {key: _machine_value(item) for key, item in asdict(value).items()}
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, PurePosixPath):
        return value.as_posix()
    if isinstance(value, tuple):
        return [_machine_value(item) for item in value]
    if isinstance(value, list):
        return [_machine_value(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _machine_value(item) for key, item in value.items()}
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    raise TypeError(f"unsupported manifest value: {type(value).__name__}")


def _canonical_json_bytes(value: object) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


def _validate_common(
    *,
    run_id: str,
    created_at: str,
    completed_at: str,
    smoke_only: bool,
    research_result: bool,
    final_test_records_used: bool,
) -> None:
    if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", run_id) is None:
        raise ValueError("run_id must be path-safe")
    for field_name, value in (
        ("created_at_utc", created_at),
        ("completed_at_utc", completed_at),
    ):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as error:
            raise ValueError(f"invalid {field_name}: {error}") from error
        if parsed.utcoffset() != UTC.utcoffset(parsed):
            raise ValueError(f"{field_name} must be UTC")
    if not smoke_only or research_result or final_test_records_used:
        raise ValueError(
            "model-engineering records must be smoke-only and use no final test"
        )


def _require_digest(value: str, *, field_name: str) -> None:
    if len(value) != 64 or any(
        character not in "0123456789abcdef" for character in value
    ):
        raise ValueError(f"{field_name} must be a lowercase SHA-256 digest")
