"""Machine-readable freeze binding for the Issue 013 SFT checkpoint."""

from __future__ import annotations

import hashlib
import json
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final, cast

from cvf_iotql.models import (
    GEMMA4_12B_ID,
    GEMMA4_12B_REVISION,
    MODEL_OUTPUT_CONFORMANCE_POLICY_ID,
)
from cvf_iotql.training.config import (
    SFTTrainingConfig,
    load_sft_training_config,
    resolved_sft_run_sha256,
)
from cvf_iotql.training.gate_config import load_sft_gate_resources
from cvf_iotql.training.gates import load_sft_gate_candidate
from cvf_iotql.training.manifests import hash_directory, verify_manifest_bytes

DEFAULT_FROZEN_SFT_CHECKPOINT: Final = Path(
    "configs/training/gemma4_12b_sft_frozen.toml"
)


class FrozenSFTCheckpointError(ValueError):
    """Raised when frozen checkpoint metadata or local evidence differs."""


@dataclass(frozen=True, slots=True)
class FrozenSFTCheckpoint:
    """Exact local adapter and development-gate evidence selected for Issue 014."""

    schema_version: int
    checkpoint_id: str
    checkpoint_version: int
    decision_id: str
    purpose: str
    repository_commit: str
    model_id: str
    model_revision: str
    model_config_sha256: str
    training_config_path: Path
    training_config_sha256: str
    resolved_training_config_sha256: str
    training_seed: int
    source_records_sha256: str
    training_dataset_sha256: str
    training_manifest_path: Path
    training_manifest_sha256: str
    training_manifest_file_sha256: str
    adapter_path: Path
    adapter_sha256: str
    raw_output_path: Path
    raw_output_sha256: str
    raw_response_sha256: str
    verification_path: Path
    verification_sha256: str
    gate_config_path: Path
    gate_config_sha256: str
    gate_intent_path: Path
    gate_intent_sha256: str
    evaluation_path: Path
    evaluation_sha256: str
    gate_record_path: Path
    gate_record_sha256: str
    query_sha256: str
    output_conformance_policy_id: str
    candidate_count: int
    provider_retry_count: int
    syntax_repair_attempts: int
    behavior_case_ids: tuple[str, ...]
    smoke_only: bool
    final_test_records_used: bool
    hidden_labels_available_to_model: bool
    research_result: bool
    performance_benchmark: bool
    config_sha256: str

    def __post_init__(self) -> None:
        if self.schema_version != 1 or self.checkpoint_version != 1:
            raise ValueError("frozen checkpoint schema and version must be 1")
        if self.checkpoint_id != "gemma4-12b-sft-engineering-start-v1":
            raise ValueError("unsupported frozen checkpoint identity")
        if self.decision_id != "D-028":
            raise ValueError("frozen checkpoint must be adopted by D-028")
        if self.purpose != "issue-014-engineering-start-only":
            raise ValueError("frozen checkpoint purpose cannot imply a research result")
        if (self.model_id, self.model_revision) != (
            GEMMA4_12B_ID,
            GEMMA4_12B_REVISION,
        ):
            raise ValueError("frozen checkpoint model identity differs from the pin")
        if self.output_conformance_policy_id != MODEL_OUTPUT_CONFORMANCE_POLICY_ID:
            raise ValueError("frozen checkpoint output policy differs from shared code")
        _require_git_object_id(self.repository_commit, field_name="repository_commit")
        _require_git_object_id(self.model_revision, field_name="model_revision")
        for field_name in (
            "model_config_sha256",
            "training_config_sha256",
            "resolved_training_config_sha256",
            "source_records_sha256",
            "training_dataset_sha256",
            "training_manifest_sha256",
            "training_manifest_file_sha256",
            "adapter_sha256",
            "raw_output_sha256",
            "raw_response_sha256",
            "verification_sha256",
            "gate_config_sha256",
            "gate_intent_sha256",
            "evaluation_sha256",
            "gate_record_sha256",
            "query_sha256",
            "config_sha256",
        ):
            _require_digest(getattr(self, field_name), field_name=field_name)
        for field_name in (
            "training_config_path",
            "training_manifest_path",
            "adapter_path",
            "raw_output_path",
            "verification_path",
            "gate_config_path",
            "gate_intent_path",
            "evaluation_path",
            "gate_record_path",
        ):
            _require_repository_relative(
                getattr(self, field_name), field_name=field_name
            )
        for field_name in (
            "training_manifest_path",
            "adapter_path",
            "raw_output_path",
            "verification_path",
            "gate_intent_path",
            "evaluation_path",
            "gate_record_path",
        ):
            _require_ignored_output_path(
                getattr(self, field_name), field_name=field_name
            )
        if (
            self.candidate_count,
            self.provider_retry_count,
            self.syntax_repair_attempts,
        ) != (1, 0, 0):
            raise ValueError("frozen checkpoint must retain the sole-candidate budget")
        required_cases = (
            "case-rate-intended-v1",
            "case-rate-normal-device-v1",
            "case-rate-preservation-device-v1",
        )
        if self.behavior_case_ids != required_cases:
            raise ValueError("frozen checkpoint must retain all three gate cases")
        if self.training_seed != 13001:
            raise ValueError("frozen checkpoint training seed differs from Issue 013")
        if not self.smoke_only:
            raise ValueError("frozen checkpoint must remain labeled smoke-only")
        if any(
            (
                self.final_test_records_used,
                self.hidden_labels_available_to_model,
                self.research_result,
                self.performance_benchmark,
            )
        ):
            raise ValueError(
                "frozen checkpoint overstates scope or exposes private data"
            )


@dataclass(frozen=True, slots=True)
class RemediationSFTCheckpoint:
    """Train-only engineering upstream without a behavioral-selection gate."""

    schema_version: int
    checkpoint_id: str
    checkpoint_version: int
    decision_id: str
    purpose: str
    artifact_classification: str
    training_run_id: str
    repository_commit: str
    repository_tree: str
    source_tree_sha256: str
    model_id: str
    model_revision: str
    model_config_sha256: str
    training_config_path: Path
    training_config_sha256: str
    resolved_training_config_sha256: str
    training_seed: int
    train_artifact_path: Path
    train_artifact_sha256: str
    source_records_sha256: str
    training_dataset_sha256: str
    operational_projection_id: str
    operational_projection_records_sha256: str
    evaluator_contract_id: str
    evaluator_contract_records_sha256: str
    training_manifest_path: Path
    training_manifest_sha256: str
    training_manifest_file_sha256: str
    adapter_path: Path
    adapter_sha256: str
    completed_optimizer_steps: int
    behavioral_gate_completed: bool
    native_execution_completed: bool
    smoke_only: bool
    final_test_records_used: bool
    hidden_labels_available_to_model: bool
    research_result: bool
    performance_benchmark: bool
    scientific_comparison_eligible: bool
    general_warm_start_eligible: bool
    remediation_chain_warm_start_eligible: bool
    config_sha256: str

    def __post_init__(self) -> None:
        if self.schema_version != 2 or self.checkpoint_version != 1:
            raise ValueError("remediation checkpoint schema must be 2 version 1")
        if self.checkpoint_id != "gemma4-12b-sft-operational-remediation-upstream-v1":
            raise ValueError("unsupported remediation checkpoint identity")
        if self.decision_id != "D-037":
            raise ValueError("remediation checkpoint must be adopted by D-037")
        if self.purpose != "issue-015r-engineering-upstream-only":
            raise ValueError("remediation checkpoint purpose is unsupported")
        if self.artifact_classification != "remediation_engineering_smoke":
            raise ValueError("remediation checkpoint classification is unsupported")
        if self.training_run_id != ("issue-015r-12b-operational-sft-smoke-seed-13001"):
            raise ValueError("remediation checkpoint training run differs")
        if (self.model_id, self.model_revision) != (
            GEMMA4_12B_ID,
            GEMMA4_12B_REVISION,
        ):
            raise ValueError("remediation checkpoint model differs from the pin")
        for field_name in ("repository_commit", "repository_tree", "model_revision"):
            _require_git_object_id(getattr(self, field_name), field_name=field_name)
        for field_name in (
            "source_tree_sha256",
            "model_config_sha256",
            "training_config_sha256",
            "resolved_training_config_sha256",
            "train_artifact_sha256",
            "source_records_sha256",
            "training_dataset_sha256",
            "operational_projection_records_sha256",
            "evaluator_contract_records_sha256",
            "training_manifest_sha256",
            "training_manifest_file_sha256",
            "adapter_sha256",
            "config_sha256",
        ):
            _require_digest(getattr(self, field_name), field_name=field_name)
        for field_name in (
            "operational_projection_id",
            "evaluator_contract_id",
        ):
            if not getattr(self, field_name).strip():
                raise ValueError(f"{field_name} must be non-empty")
        for field_name in (
            "training_config_path",
            "train_artifact_path",
            "training_manifest_path",
            "adapter_path",
        ):
            _require_repository_relative(
                getattr(self, field_name), field_name=field_name
            )
        for field_name in (
            "training_manifest_path",
            "adapter_path",
        ):
            _require_ignored_output_path(
                getattr(self, field_name), field_name=field_name
            )
        if self.training_seed != 13001 or self.completed_optimizer_steps != 1:
            raise ValueError("remediation checkpoint must retain the one-step seed")
        if not self.smoke_only or not self.remediation_chain_warm_start_eligible:
            raise ValueError("remediation checkpoint scope flags are incomplete")
        if any(
            (
                self.behavioral_gate_completed,
                self.native_execution_completed,
                self.final_test_records_used,
                self.hidden_labels_available_to_model,
                self.research_result,
                self.performance_benchmark,
                self.scientific_comparison_eligible,
                self.general_warm_start_eligible,
            )
        ):
            raise ValueError(
                "remediation checkpoint overstates evidence or eligibility"
            )


FrozenSFTCheckpointRecord = FrozenSFTCheckpoint | RemediationSFTCheckpoint


_EXPECTED_KEYS_V1 = {
    "schema_version",
    "checkpoint_id",
    "checkpoint_version",
    "decision_id",
    "purpose",
    "repository_commit",
    "model_id",
    "model_revision",
    "model_config_sha256",
    "training_config_path",
    "training_config_sha256",
    "resolved_training_config_sha256",
    "training_seed",
    "source_records_sha256",
    "training_dataset_sha256",
    "training_manifest_path",
    "training_manifest_sha256",
    "training_manifest_file_sha256",
    "adapter_path",
    "adapter_sha256",
    "raw_output_path",
    "raw_output_sha256",
    "raw_response_sha256",
    "verification_path",
    "verification_sha256",
    "gate_config_path",
    "gate_config_sha256",
    "gate_intent_path",
    "gate_intent_sha256",
    "evaluation_path",
    "evaluation_sha256",
    "gate_record_path",
    "gate_record_sha256",
    "query_sha256",
    "output_conformance_policy_id",
    "candidate_count",
    "provider_retry_count",
    "syntax_repair_attempts",
    "behavior_case_ids",
    "smoke_only",
    "final_test_records_used",
    "hidden_labels_available_to_model",
    "research_result",
    "performance_benchmark",
}
_EXPECTED_KEYS_V2 = {
    "schema_version",
    "checkpoint_id",
    "checkpoint_version",
    "decision_id",
    "purpose",
    "artifact_classification",
    "training_run_id",
    "repository_commit",
    "repository_tree",
    "source_tree_sha256",
    "model_id",
    "model_revision",
    "model_config_sha256",
    "training_config_path",
    "training_config_sha256",
    "resolved_training_config_sha256",
    "training_seed",
    "train_artifact_path",
    "train_artifact_sha256",
    "source_records_sha256",
    "training_dataset_sha256",
    "operational_projection_id",
    "operational_projection_records_sha256",
    "evaluator_contract_id",
    "evaluator_contract_records_sha256",
    "training_manifest_path",
    "training_manifest_sha256",
    "training_manifest_file_sha256",
    "adapter_path",
    "adapter_sha256",
    "completed_optimizer_steps",
    "behavioral_gate_completed",
    "native_execution_completed",
    "smoke_only",
    "final_test_records_used",
    "hidden_labels_available_to_model",
    "research_result",
    "performance_benchmark",
    "scientific_comparison_eligible",
    "general_warm_start_eligible",
    "remediation_chain_warm_start_eligible",
}


def load_frozen_sft_checkpoint(
    path: Path = DEFAULT_FROZEN_SFT_CHECKPOINT,
) -> FrozenSFTCheckpointRecord:
    """Load strict committed freeze metadata without requiring local artifacts."""
    try:
        data = path.read_bytes()
    except FileNotFoundError as error:
        raise FrozenSFTCheckpointError(
            f"frozen SFT checkpoint config does not exist: {path}"
        ) from error
    except OSError as error:
        raise FrozenSFTCheckpointError(
            f"cannot read frozen SFT checkpoint config: {error}"
        ) from error
    return parse_frozen_sft_checkpoint(data)


def parse_frozen_sft_checkpoint(data: bytes) -> FrozenSFTCheckpointRecord:
    """Parse and canonically hash strict frozen-checkpoint TOML."""
    try:
        decoded = tomllib.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise FrozenSFTCheckpointError(
            f"invalid frozen SFT checkpoint TOML: {error}"
        ) from error
    raw = _mapping(decoded, label="frozen checkpoint root")
    schema_version = _integer(raw, "schema_version")
    expected_keys = _EXPECTED_KEYS_V1 if schema_version == 1 else _EXPECTED_KEYS_V2
    if schema_version not in {1, 2}:
        raise FrozenSFTCheckpointError("unsupported frozen checkpoint schema")
    _require_exact_keys(raw, expected_keys, label="frozen checkpoint")
    config_sha256 = hashlib.sha256(_canonical_json_bytes(raw)).hexdigest()
    try:
        if schema_version == 2:
            return RemediationSFTCheckpoint(
                schema_version=schema_version,
                checkpoint_id=_text(raw, "checkpoint_id"),
                checkpoint_version=_integer(raw, "checkpoint_version"),
                decision_id=_text(raw, "decision_id"),
                purpose=_text(raw, "purpose"),
                artifact_classification=_text(raw, "artifact_classification"),
                training_run_id=_text(raw, "training_run_id"),
                repository_commit=_text(raw, "repository_commit"),
                repository_tree=_text(raw, "repository_tree"),
                source_tree_sha256=_text(raw, "source_tree_sha256"),
                model_id=_text(raw, "model_id"),
                model_revision=_text(raw, "model_revision"),
                model_config_sha256=_text(raw, "model_config_sha256"),
                training_config_path=Path(_text(raw, "training_config_path")),
                training_config_sha256=_text(raw, "training_config_sha256"),
                resolved_training_config_sha256=_text(
                    raw, "resolved_training_config_sha256"
                ),
                training_seed=_integer(raw, "training_seed"),
                train_artifact_path=Path(_text(raw, "train_artifact_path")),
                train_artifact_sha256=_text(raw, "train_artifact_sha256"),
                source_records_sha256=_text(raw, "source_records_sha256"),
                training_dataset_sha256=_text(raw, "training_dataset_sha256"),
                operational_projection_id=_text(raw, "operational_projection_id"),
                operational_projection_records_sha256=_text(
                    raw, "operational_projection_records_sha256"
                ),
                evaluator_contract_id=_text(raw, "evaluator_contract_id"),
                evaluator_contract_records_sha256=_text(
                    raw, "evaluator_contract_records_sha256"
                ),
                training_manifest_path=Path(_text(raw, "training_manifest_path")),
                training_manifest_sha256=_text(raw, "training_manifest_sha256"),
                training_manifest_file_sha256=_text(
                    raw, "training_manifest_file_sha256"
                ),
                adapter_path=Path(_text(raw, "adapter_path")),
                adapter_sha256=_text(raw, "adapter_sha256"),
                completed_optimizer_steps=_integer(raw, "completed_optimizer_steps"),
                behavioral_gate_completed=_boolean(raw, "behavioral_gate_completed"),
                native_execution_completed=_boolean(raw, "native_execution_completed"),
                smoke_only=_boolean(raw, "smoke_only"),
                final_test_records_used=_boolean(raw, "final_test_records_used"),
                hidden_labels_available_to_model=_boolean(
                    raw, "hidden_labels_available_to_model"
                ),
                research_result=_boolean(raw, "research_result"),
                performance_benchmark=_boolean(raw, "performance_benchmark"),
                scientific_comparison_eligible=_boolean(
                    raw, "scientific_comparison_eligible"
                ),
                general_warm_start_eligible=_boolean(
                    raw, "general_warm_start_eligible"
                ),
                remediation_chain_warm_start_eligible=_boolean(
                    raw, "remediation_chain_warm_start_eligible"
                ),
                config_sha256=config_sha256,
            )
        return FrozenSFTCheckpoint(
            schema_version=schema_version,
            checkpoint_id=_text(raw, "checkpoint_id"),
            checkpoint_version=_integer(raw, "checkpoint_version"),
            decision_id=_text(raw, "decision_id"),
            purpose=_text(raw, "purpose"),
            repository_commit=_text(raw, "repository_commit"),
            model_id=_text(raw, "model_id"),
            model_revision=_text(raw, "model_revision"),
            model_config_sha256=_text(raw, "model_config_sha256"),
            training_config_path=Path(_text(raw, "training_config_path")),
            training_config_sha256=_text(raw, "training_config_sha256"),
            resolved_training_config_sha256=_text(
                raw, "resolved_training_config_sha256"
            ),
            training_seed=_integer(raw, "training_seed"),
            source_records_sha256=_text(raw, "source_records_sha256"),
            training_dataset_sha256=_text(raw, "training_dataset_sha256"),
            training_manifest_path=Path(_text(raw, "training_manifest_path")),
            training_manifest_sha256=_text(raw, "training_manifest_sha256"),
            training_manifest_file_sha256=_text(raw, "training_manifest_file_sha256"),
            adapter_path=Path(_text(raw, "adapter_path")),
            adapter_sha256=_text(raw, "adapter_sha256"),
            raw_output_path=Path(_text(raw, "raw_output_path")),
            raw_output_sha256=_text(raw, "raw_output_sha256"),
            raw_response_sha256=_text(raw, "raw_response_sha256"),
            verification_path=Path(_text(raw, "verification_path")),
            verification_sha256=_text(raw, "verification_sha256"),
            gate_config_path=Path(_text(raw, "gate_config_path")),
            gate_config_sha256=_text(raw, "gate_config_sha256"),
            gate_intent_path=Path(_text(raw, "gate_intent_path")),
            gate_intent_sha256=_text(raw, "gate_intent_sha256"),
            evaluation_path=Path(_text(raw, "evaluation_path")),
            evaluation_sha256=_text(raw, "evaluation_sha256"),
            gate_record_path=Path(_text(raw, "gate_record_path")),
            gate_record_sha256=_text(raw, "gate_record_sha256"),
            query_sha256=_text(raw, "query_sha256"),
            output_conformance_policy_id=_text(raw, "output_conformance_policy_id"),
            candidate_count=_integer(raw, "candidate_count"),
            provider_retry_count=_integer(raw, "provider_retry_count"),
            syntax_repair_attempts=_integer(raw, "syntax_repair_attempts"),
            behavior_case_ids=_texts(raw, "behavior_case_ids"),
            smoke_only=_boolean(raw, "smoke_only"),
            final_test_records_used=_boolean(raw, "final_test_records_used"),
            hidden_labels_available_to_model=_boolean(
                raw, "hidden_labels_available_to_model"
            ),
            research_result=_boolean(raw, "research_result"),
            performance_benchmark=_boolean(raw, "performance_benchmark"),
            config_sha256=config_sha256,
        )
    except ValueError as error:
        raise FrozenSFTCheckpointError(
            f"invalid frozen SFT checkpoint: {error}"
        ) from error


def validate_frozen_sft_checkpoint_artifacts(
    checkpoint: FrozenSFTCheckpointRecord,
) -> None:
    """Verify all ignored local artifacts without contacting a model or Kusto."""
    training = load_sft_training_config(checkpoint.training_config_path)
    resolved_hash = resolved_sft_run_sha256(
        training,
        max_steps=(
            checkpoint.completed_optimizer_steps
            if isinstance(checkpoint, RemediationSFTCheckpoint)
            else None
        ),
    )
    if (
        training.config_sha256,
        resolved_hash,
        training.seed,
        training.expected_records_sha256,
        training.expected_training_dataset_sha256,
        training.model.model_id,
        training.model.model_revision,
        training.model.config_sha256,
    ) != (
        checkpoint.training_config_sha256,
        checkpoint.resolved_training_config_sha256,
        checkpoint.training_seed,
        checkpoint.source_records_sha256,
        checkpoint.training_dataset_sha256,
        checkpoint.model_id,
        checkpoint.model_revision,
        checkpoint.model_config_sha256,
    ):
        raise FrozenSFTCheckpointError(
            "committed training configuration differs from frozen checkpoint"
        )

    if isinstance(checkpoint, RemediationSFTCheckpoint):
        _validate_remediation_checkpoint_artifacts(checkpoint, training)
        return

    resources = load_sft_gate_resources(checkpoint.gate_config_path)
    if resources.config.config_sha256 != checkpoint.gate_config_sha256:
        raise FrozenSFTCheckpointError(
            "committed gate configuration differs from frozen checkpoint"
        )

    manifest_bytes = _read_bound_bytes(
        checkpoint.training_manifest_path,
        checkpoint.training_manifest_file_sha256,
        label="training manifest",
    )
    if verify_manifest_bytes(manifest_bytes) != checkpoint.training_manifest_sha256:
        raise FrozenSFTCheckpointError("training manifest semantic hash differs")
    manifest = _json_object(manifest_bytes, label="training manifest")
    _require_values(
        manifest,
        {
            "run_id": "issue-013-12b-sft-gate-v2",
            "status": "completed",
            "smoke_only": True,
            "research_result": False,
            "final_test_records_used": False,
            "completed_optimizer_steps": 10,
            "configured_max_steps": 10,
            "training_config_sha256": checkpoint.resolved_training_config_sha256,
            "training_dataset_sha256": checkpoint.training_dataset_sha256,
            "source_records_sha256": checkpoint.source_records_sha256,
            "training_seed": checkpoint.training_seed,
            "model_config_sha256": checkpoint.model_config_sha256,
            "adapter_path": checkpoint.adapter_path.as_posix(),
            "adapter_sha256": checkpoint.adapter_sha256,
        },
        label="training manifest",
    )
    repository = _mapping(manifest.get("repository"), label="manifest repository")
    if (
        repository.get("git_commit") != checkpoint.repository_commit
        or repository.get("git_dirty") is not False
    ):
        raise FrozenSFTCheckpointError("training repository identity differs")
    model = _mapping(manifest.get("model"), label="manifest model")
    if (model.get("model_id"), model.get("model_revision")) != (
        checkpoint.model_id,
        checkpoint.model_revision,
    ):
        raise FrozenSFTCheckpointError("training manifest model differs")
    if hash_directory(checkpoint.adapter_path) != checkpoint.adapter_sha256:
        raise FrozenSFTCheckpointError("adapter tree differs from frozen checkpoint")

    candidate = load_sft_gate_candidate(resources, checkpoint.raw_output_path)
    if (
        candidate.adapter_path,
        candidate.adapter_sha256,
        candidate.raw_output_sha256,
        candidate.raw_response_sha256,
        candidate.verification_path,
        candidate.verification_sha256,
        candidate.query_sha256,
    ) != (
        checkpoint.adapter_path,
        checkpoint.adapter_sha256,
        checkpoint.raw_output_sha256,
        checkpoint.raw_response_sha256,
        checkpoint.verification_path,
        checkpoint.verification_sha256,
        checkpoint.query_sha256,
    ):
        raise FrozenSFTCheckpointError("raw or verification evidence differs")

    intent = _read_bound_json(
        checkpoint.gate_intent_path,
        checkpoint.gate_intent_sha256,
        label="gate intent",
    )
    _require_values(
        intent,
        {
            "gate_config_sha256": checkpoint.gate_config_sha256,
            "adapter_sha256": checkpoint.adapter_sha256,
            "raw_output_sha256": checkpoint.raw_output_sha256,
            "verification_sha256": checkpoint.verification_sha256,
            "query_sha256": checkpoint.query_sha256,
            "candidate_count": 1,
            "provider_retry_count": 0,
            "syntax_repair_attempts": 0,
            "hidden_labels_available_to_model": False,
            "recorded_before_native_execution": True,
            "performance_benchmark": False,
        },
        label="gate intent",
    )

    evaluation = _read_bound_json(
        checkpoint.evaluation_path,
        checkpoint.evaluation_sha256,
        label="evaluation",
    )
    _validate_passing_evaluation(checkpoint, evaluation)

    gate = _read_bound_json(
        checkpoint.gate_record_path,
        checkpoint.gate_record_sha256,
        label="gate record",
    )
    _require_values(
        gate,
        {
            "status": "passed",
            "gate_config_sha256": checkpoint.gate_config_sha256,
            "adapter_sha256": checkpoint.adapter_sha256,
            "raw_output_sha256": checkpoint.raw_output_sha256,
            "verification_sha256": checkpoint.verification_sha256,
            "query_sha256": checkpoint.query_sha256,
            "behavioral_credit_eligible": True,
            "behavior_correct": True,
            "correction_success": True,
            "failure": None,
            "cleanup_errors": [],
            "generated_artifacts_removed": True,
            "hidden_labels_available_to_model": False,
            "final_test_records_used": False,
            "research_result": False,
            "performance_benchmark": False,
        },
        label="gate record",
    )
    if gate.get("intent") != {
        "path": checkpoint.gate_intent_path.as_posix(),
        "sha256": checkpoint.gate_intent_sha256,
    } or gate.get("evaluation") != {
        "path": checkpoint.evaluation_path.as_posix(),
        "sha256": checkpoint.evaluation_sha256,
    }:
        raise FrozenSFTCheckpointError("gate evidence references differ")


def _validate_remediation_checkpoint_artifacts(
    checkpoint: RemediationSFTCheckpoint,
    training: SFTTrainingConfig,
) -> None:
    """Validate train custody and measured adapter without inventing a gate."""
    if (
        training.train_artifact_path,
        training.expected_train_artifact_sha256,
        training.expected_operational_projection_id,
        training.expected_operational_projection_records_sha256,
        training.expected_evaluator_contract_id,
        training.expected_evaluator_contract_records_sha256,
    ) != (
        checkpoint.train_artifact_path,
        checkpoint.train_artifact_sha256,
        checkpoint.operational_projection_id,
        checkpoint.operational_projection_records_sha256,
        checkpoint.evaluator_contract_id,
        checkpoint.evaluator_contract_records_sha256,
    ):
        raise FrozenSFTCheckpointError(
            "remediation training data custody differs from checkpoint"
        )

    manifest_bytes = _read_bound_bytes(
        checkpoint.training_manifest_path,
        checkpoint.training_manifest_file_sha256,
        label="remediation training manifest",
    )
    if verify_manifest_bytes(manifest_bytes) != checkpoint.training_manifest_sha256:
        raise FrozenSFTCheckpointError(
            "remediation training manifest semantic hash differs"
        )
    manifest = _json_object(manifest_bytes, label="remediation training manifest")
    _require_values(
        manifest,
        {
            "schema_version": 2,
            "artifact_kind": "sft_training",
            "run_id": checkpoint.training_run_id,
            "status": "completed",
            "smoke_only": True,
            "research_result": False,
            "final_test_records_used": False,
            "completed_optimizer_steps": checkpoint.completed_optimizer_steps,
            "configured_max_steps": checkpoint.completed_optimizer_steps,
            "training_config_sha256": checkpoint.resolved_training_config_sha256,
            "training_dataset_sha256": checkpoint.training_dataset_sha256,
            "source_records_sha256": checkpoint.source_records_sha256,
            "training_seed": checkpoint.training_seed,
            "model_config_sha256": checkpoint.model_config_sha256,
            "adapter_path": checkpoint.adapter_path.as_posix(),
            "adapter_sha256": checkpoint.adapter_sha256,
        },
        label="remediation training manifest",
    )
    repository = _mapping(manifest.get("repository"), label="manifest repository")
    _require_values(
        repository,
        {
            "git_commit": checkpoint.repository_commit,
            "git_tree": checkpoint.repository_tree,
            "source_tree_sha256": checkpoint.source_tree_sha256,
            "git_dirty": False,
        },
        label="manifest repository",
    )
    model = _mapping(manifest.get("model"), label="manifest model")
    if (model.get("model_id"), model.get("model_revision")) != (
        checkpoint.model_id,
        checkpoint.model_revision,
    ):
        raise FrozenSFTCheckpointError("remediation training manifest model differs")
    custody = _mapping(manifest.get("data_custody"), label="manifest data custody")
    _require_values(
        custody,
        {
            "policy_id": "explicit-train-artifact-only-v1",
            "train_artifact_path": checkpoint.train_artifact_path.as_posix(),
            "train_artifact_sha256": checkpoint.train_artifact_sha256,
            "train_records_sha256": checkpoint.source_records_sha256,
            "operational_projection_id": checkpoint.operational_projection_id,
            "operational_projection_records_sha256": (
                checkpoint.operational_projection_records_sha256
            ),
            "evaluator_contract_id": checkpoint.evaluator_contract_id,
            "evaluator_contract_records_sha256": (
                checkpoint.evaluator_contract_records_sha256
            ),
            "validation_artifact_loaded": False,
            "final_test_artifact_loaded": False,
            "runtime_native_evidence_loaded": False,
            "rag_corpus_split": "train",
            "all_framework_records_train_scoped": True,
        },
        label="manifest data custody",
    )
    if hash_directory(checkpoint.adapter_path) != checkpoint.adapter_sha256:
        raise FrozenSFTCheckpointError(
            "remediation adapter tree differs from checkpoint"
        )


def _validate_passing_evaluation(
    checkpoint: FrozenSFTCheckpoint, evaluation: Mapping[str, object]
) -> None:
    _require_values(
        evaluation,
        {
            "query_sha256": checkpoint.query_sha256,
            "behavioral_credit_eligible": True,
            "behavior_correct": True,
            "correction_success": True,
            "query_valid": True,
            "execution_valid": True,
            "output_schema_valid": True,
            "interval_precision": 1.0,
            "interval_recall": 1.0,
        },
        label="evaluation",
    )
    audit = _mapping(evaluation.get("causal_audit"), label="causal audit")
    _require_values(
        audit,
        {
            "passed": True,
            "causal_result_unchanged": True,
            "retrospective_control_changed": True,
        },
        label="causal audit",
    )
    metrics = _mapping(evaluation.get("interval_metrics"), label="interval metrics")
    _require_values(
        metrics,
        {
            "interval_precision": 1.0,
            "interval_recall": 1.0,
            "duplicate_alert_count": 0,
            "false_positive_count": 0,
            "missed_label_count": 0,
        },
        label="interval metrics",
    )
    assessment = _mapping(
        evaluation.get("contextual_assessment"), label="contextual assessment"
    )
    if assessment.get("behavior_correct") is not True:
        raise FrozenSFTCheckpointError("contextual assessment did not pass")
    cases = assessment.get("cases")
    if not isinstance(cases, list):
        raise FrozenSFTCheckpointError("contextual cases must be a list")
    observed = tuple(
        _text(_mapping(case, label="contextual case"), "case_id") for case in cases
    )
    if observed != checkpoint.behavior_case_ids or any(
        _mapping(case, label="contextual case").get("correct") is not True
        for case in cases
    ):
        raise FrozenSFTCheckpointError("frozen behavior cases did not all pass")


def _read_bound_json(path: Path, digest: str, *, label: str) -> Mapping[str, object]:
    return _json_object(_read_bound_bytes(path, digest, label=label), label=label)


def _read_bound_bytes(path: Path, digest: str, *, label: str) -> bytes:
    try:
        data = path.read_bytes()
    except FileNotFoundError as error:
        raise FrozenSFTCheckpointError(
            f"{label} is unavailable locally: {path}"
        ) from error
    except OSError as error:
        raise FrozenSFTCheckpointError(f"cannot read {label}: {error}") from error
    if hashlib.sha256(data).hexdigest() != digest:
        raise FrozenSFTCheckpointError(f"{label} file hash differs")
    return data


def _json_object(data: bytes, *, label: str) -> Mapping[str, object]:
    try:
        decoded = json.loads(data)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise FrozenSFTCheckpointError(f"{label} is not valid JSON: {error}") from error
    return _mapping(decoded, label=label)


def _mapping(value: object, *, label: str) -> Mapping[str, object]:
    if not isinstance(value, dict) or any(not isinstance(key, str) for key in value):
        raise FrozenSFTCheckpointError(f"{label} must be an object")
    return cast(Mapping[str, object], value)


def _require_exact_keys(
    value: Mapping[str, object], expected: set[str], *, label: str
) -> None:
    if set(value) != expected:
        missing = sorted(expected - set(value))
        extra = sorted(set(value) - expected)
        raise FrozenSFTCheckpointError(
            f"{label} keys differ: missing={missing}, extra={extra}"
        )


def _require_values(
    value: Mapping[str, object], expected: Mapping[str, object], *, label: str
) -> None:
    differences = {
        key: {"expected": wanted, "observed": value.get(key)}
        for key, wanted in expected.items()
        if value.get(key) != wanted
    }
    if differences:
        raise FrozenSFTCheckpointError(f"{label} values differ: {differences}")


def _text(raw: Mapping[str, object], key: str) -> str:
    value = raw.get(key)
    if not isinstance(value, str) or not value.strip():
        raise FrozenSFTCheckpointError(f"{key} must be non-empty text")
    return value


def _texts(raw: Mapping[str, object], key: str) -> tuple[str, ...]:
    value = raw.get(key)
    if not isinstance(value, list) or not value:
        raise FrozenSFTCheckpointError(f"{key} must be a non-empty list")
    if any(not isinstance(item, str) or not item.strip() for item in value):
        raise FrozenSFTCheckpointError(f"{key} must contain non-empty text")
    result = tuple(cast(list[str], value))
    if len(set(result)) != len(result):
        raise FrozenSFTCheckpointError(f"{key} must contain unique values")
    return result


def _integer(raw: Mapping[str, object], key: str) -> int:
    value = raw.get(key)
    if isinstance(value, bool) or not isinstance(value, int):
        raise FrozenSFTCheckpointError(f"{key} must be an integer")
    return value


def _boolean(raw: Mapping[str, object], key: str) -> bool:
    value = raw.get(key)
    if not isinstance(value, bool):
        raise FrozenSFTCheckpointError(f"{key} must be a boolean")
    return value


def _canonical_json_bytes(value: object) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


def _require_repository_relative(path: Path, *, field_name: str) -> None:
    if path.is_absolute() or ".." in path.parts or not path.parts:
        raise ValueError(f"{field_name} must be a repository-relative path")


def _require_ignored_output_path(path: Path, *, field_name: str) -> None:
    root = Path("experiments/outputs")
    if path != root and root not in path.parents:
        raise ValueError(f"{field_name} must remain under experiments/outputs")


def _require_digest(value: str, *, field_name: str) -> None:
    if len(value) != 64 or any(
        character not in "0123456789abcdef" for character in value
    ):
        raise ValueError(f"{field_name} must be a lowercase SHA-256 digest")


def _require_git_object_id(value: str, *, field_name: str) -> None:
    if len(value) != 40 or any(
        character not in "0123456789abcdef" for character in value
    ):
        raise ValueError(f"{field_name} must be a full lowercase Git object ID")
