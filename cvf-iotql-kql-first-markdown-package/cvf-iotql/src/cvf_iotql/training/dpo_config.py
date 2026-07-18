"""Strict configuration for ordinary fixed-reference DPO adaptation."""

from __future__ import annotations

import hashlib
import json
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from math import isfinite
from pathlib import Path
from typing import Final, cast

from cvf_iotql.compiler import CompiledRecordType, DatasetSplit
from cvf_iotql.domain._validation import require_non_empty
from cvf_iotql.models import Gemma4ModelConfig, load_gemma4_model_config
from cvf_iotql.training.frozen import (
    FrozenSFTCheckpointRecord,
    load_frozen_sft_checkpoint,
)

DEFAULT_12B_DPO_CONFIG: Final = Path("configs/training/gemma4_12b_dpo_seed_14001.toml")


class DPOConfigurationError(ValueError):
    """Raised when an ordinary-preference profile is incomplete or unsafe."""


@dataclass(frozen=True, slots=True)
class DPOTrainingConfig:
    """Complete immutable dataset, reference, optimizer, and output policy."""

    schema_version: int
    training_id: str
    training_version: int
    method: str
    model_config_path: Path
    model: Gemma4ModelConfig
    frozen_sft_checkpoint_path: Path
    frozen_sft_checkpoint: FrozenSFTCheckpointRecord
    expected_frozen_sft_config_sha256: str
    expected_sft_adapter_sha256: str
    compiler_config_path: Path
    expected_compiler_config_sha256: str
    expected_dataset_id: str
    expected_dataset_version: int
    expected_records_sha256: str
    train_artifact_path: Path | None
    expected_train_artifact_sha256: str | None
    expected_operational_projection_id: str | None
    expected_operational_projection_records_sha256: str | None
    expected_evaluator_contract_id: str | None
    expected_evaluator_contract_records_sha256: str | None
    native_evidence_path: Path
    expected_native_evidence_report_id: str
    expected_native_evidence_sha256: str
    expected_preference_dataset_sha256: str
    expected_framework_dataset_sha256: str
    prompt_rendering_policy_id: str
    dataset_materialization_policy_id: str
    allowed_split: DatasetSplit
    allowed_record_type: CompiledRecordType
    pair_type: str
    expected_record_count: int
    excluded_record_types: tuple[CompiledRecordType, ...]
    output_root: Path
    seed: int
    max_length: int
    max_steps: int
    per_device_train_batch_size: int
    gradient_accumulation_steps: int
    gradient_checkpointing: bool
    use_cache: bool
    optimizer: str
    learning_rate: float
    max_grad_norm: float
    logging_steps: int
    loss_type: str
    beta: float
    reference_policy_id: str
    reference_storage_policy_id: str
    train_adapter_name: str
    reference_adapter_name: str
    precompute_ref_log_probs: bool
    padding_free: bool
    activation_offload: bool
    save_adapter_only: bool
    push_to_hub: bool
    deterministic_algorithms: bool
    config_sha256: str

    def __post_init__(self) -> None:
        if self.schema_version not in {1, 2}:
            raise ValueError("DPO training schema_version must be 1 or 2")
        require_non_empty(self.training_id, field_name="training_id")
        expected_training_version = 2 if self.schema_version == 1 else 3
        if (
            self.training_version != expected_training_version
            or self.method != "dpo_qlora"
        ):
            raise ValueError("unsupported DPO training identity")
        for field_name in (
            "expected_frozen_sft_config_sha256",
            "expected_sft_adapter_sha256",
            "expected_compiler_config_sha256",
            "expected_records_sha256",
            "expected_native_evidence_sha256",
            "expected_preference_dataset_sha256",
            "expected_framework_dataset_sha256",
            "config_sha256",
        ):
            _require_digest(getattr(self, field_name), field_name=field_name)
        isolated_values = (
            self.train_artifact_path,
            self.expected_train_artifact_sha256,
            self.expected_operational_projection_id,
            self.expected_operational_projection_records_sha256,
            self.expected_evaluator_contract_id,
            self.expected_evaluator_contract_records_sha256,
        )
        if self.schema_version == 1:
            if any(value is not None for value in isolated_values):
                raise ValueError("legacy DPO profile cannot name isolated train data")
        else:
            if any(value is None for value in isolated_values):
                raise ValueError(
                    "remediated DPO profile requires complete train custody"
                )
            assert self.train_artifact_path is not None
            _require_relative(
                self.train_artifact_path, field_name="train_artifact_path"
            )
            for field_name in (
                "expected_train_artifact_sha256",
                "expected_operational_projection_records_sha256",
                "expected_evaluator_contract_records_sha256",
            ):
                value = getattr(self, field_name)
                assert isinstance(value, str)
                _require_digest(value, field_name=field_name)
            for field_name in (
                "expected_operational_projection_id",
                "expected_evaluator_contract_id",
            ):
                value = getattr(self, field_name)
                assert isinstance(value, str)
                require_non_empty(value, field_name=field_name)
            expected_id = (
                f"gemma4-12b-standard-dpo-operational-remediation-seed-{self.seed}-v3"
            )
            if self.training_id != expected_id:
                raise ValueError("remediated DPO training ID differs from seed")
        if (
            self.model.config_sha256 != self.frozen_sft_checkpoint.model_config_sha256
            or self.model.model_id != self.frozen_sft_checkpoint.model_id
            or self.model.model_revision != self.frozen_sft_checkpoint.model_revision
        ):
            raise ValueError("DPO model differs from the frozen SFT checkpoint")
        if (
            self.frozen_sft_checkpoint.config_sha256
            != self.expected_frozen_sft_config_sha256
            or self.frozen_sft_checkpoint.adapter_sha256
            != self.expected_sft_adapter_sha256
        ):
            raise ValueError("frozen SFT checkpoint binding differs from DPO profile")
        if self.frozen_sft_checkpoint.final_test_records_used:
            raise ValueError("DPO start checkpoint cannot include final-test records")
        require_non_empty(self.expected_dataset_id, field_name="expected_dataset_id")
        require_non_empty(
            self.expected_native_evidence_report_id,
            field_name="expected_native_evidence_report_id",
        )
        if self.expected_dataset_version != 1 or self.expected_record_count != 3:
            raise ValueError(
                "ordinary pilot DPO requires the frozen three-pair dataset"
            )
        if self.allowed_split is not DatasetSplit.TRAIN:
            raise ValueError("ordinary DPO can consume only the train split")
        if self.allowed_record_type is not CompiledRecordType.PREFERENCE:
            raise ValueError("ordinary DPO can consume only preference records")
        if self.pair_type != "applicable_correction":
            raise ValueError("ordinary DPO requires applicable correction pairs")
        if self.prompt_rendering_policy_id != "provider-rendered-no-thinking-v1":
            raise ValueError("unsupported DPO prompt-rendering policy")
        if self.dataset_materialization_policy_id != "disk-backed-arrow-precompute-v1":
            raise ValueError("unsupported DPO dataset-materialization policy")
        if self.excluded_record_types != (
            CompiledRecordType.PRESERVATION,
            CompiledRecordType.TRANSFER,
        ):
            raise ValueError(
                "ordinary DPO must explicitly exclude preservation/transfer"
            )
        for field_name in (
            "model_config_path",
            "frozen_sft_checkpoint_path",
            "compiler_config_path",
            "native_evidence_path",
            "output_root",
        ):
            _require_relative(getattr(self, field_name), field_name=field_name)
        expected_output_root = (
            Path("experiments/outputs/training")
            if self.schema_version == 1
            else Path("experiments/outputs/training/remediation/ordinary")
        )
        if self.output_root != expected_output_root:
            raise ValueError("DPO output root differs from schema policy")
        if self.seed not in {14001, 14002, 14003}:
            raise ValueError("ordinary DPO seed must be one of the frozen pilot seeds")
        if (
            self.max_length != 2048
            or self.max_length > self.model.context_window_tokens
        ):
            raise ValueError("ordinary DPO max_length must be the frozen 2048 tokens")
        if self.max_steps <= 0:
            raise ValueError("max_steps must be positive")
        if self.per_device_train_batch_size != 1:
            raise ValueError("ordinary DPO requires batch size one")
        if self.gradient_accumulation_steps != 16:
            raise ValueError("ordinary DPO requires gradient accumulation 16")
        if not self.gradient_checkpointing or self.use_cache:
            raise ValueError("DPO requires checkpointing and disabled cache")
        if self.optimizer != "adamw_torch_fused":
            raise ValueError("unsupported ordinary DPO optimizer")
        if not isfinite(self.learning_rate) or self.learning_rate != 1e-5:
            raise ValueError("ordinary DPO learning_rate must be 1e-5")
        if not isfinite(self.max_grad_norm) or self.max_grad_norm <= 0:
            raise ValueError("max_grad_norm must be finite and positive")
        if self.logging_steps != 1:
            raise ValueError("ordinary DPO must record every optimizer step")
        if self.loss_type != "sigmoid" or not isfinite(self.beta) or self.beta != 0.1:
            raise ValueError("ordinary DPO requires sigmoid loss with beta 0.1")
        if self.reference_policy_id != "fixed-sft-adapter-copy-v1":
            raise ValueError("unsupported DPO reference policy")
        if (
            self.reference_storage_policy_id
            != "exact-storage-copy-before-precompute-v1"
        ):
            raise ValueError("unsupported DPO reference-storage policy")
        if (self.train_adapter_name, self.reference_adapter_name) != (
            "default",
            "ref",
        ):
            raise ValueError("DPO adapter names differ from the audited TRL path")
        if not self.precompute_ref_log_probs:
            raise ValueError("ordinary DPO must precompute reference log probabilities")
        if self.padding_free or self.activation_offload:
            raise ValueError(
                "escalation-only memory options cannot be enabled by default"
            )
        if not self.save_adapter_only or self.push_to_hub:
            raise ValueError("DPO must save only a local reversible adapter")
        if not self.deterministic_algorithms:
            raise ValueError("ordinary DPO profiles require deterministic algorithms")


_ROOT_KEYS_V1 = {
    "schema_version",
    "training_id",
    "training_version",
    "method",
    "model_config_path",
    "frozen_sft_checkpoint_path",
    "expected_frozen_sft_config_sha256",
    "expected_sft_adapter_sha256",
    "compiler_config_path",
    "expected_compiler_config_sha256",
    "expected_dataset_id",
    "expected_dataset_version",
    "expected_records_sha256",
    "native_evidence_path",
    "expected_native_evidence_report_id",
    "expected_native_evidence_sha256",
    "expected_preference_dataset_sha256",
    "expected_framework_dataset_sha256",
    "prompt_rendering_policy_id",
    "dataset_materialization_policy_id",
    "allowed_split",
    "allowed_record_type",
    "pair_type",
    "expected_record_count",
    "excluded_record_types",
    "output_root",
    "seed",
    "max_length",
    "max_steps",
    "per_device_train_batch_size",
    "gradient_accumulation_steps",
    "gradient_checkpointing",
    "use_cache",
    "optimizer",
    "learning_rate",
    "max_grad_norm",
    "logging_steps",
    "loss_type",
    "beta",
    "reference_policy_id",
    "reference_storage_policy_id",
    "train_adapter_name",
    "reference_adapter_name",
    "precompute_ref_log_probs",
    "padding_free",
    "activation_offload",
    "save_adapter_only",
    "push_to_hub",
    "deterministic_algorithms",
}
_ROOT_KEYS_V2 = _ROOT_KEYS_V1 | {
    "train_artifact_path",
    "expected_train_artifact_sha256",
    "expected_operational_projection_id",
    "expected_operational_projection_records_sha256",
    "expected_evaluator_contract_id",
    "expected_evaluator_contract_records_sha256",
}


def load_dpo_training_config(
    path: Path = DEFAULT_12B_DPO_CONFIG,
) -> DPOTrainingConfig:
    """Load one strict DPO profile and its pinned model/checkpoint metadata."""
    try:
        data = path.read_bytes()
    except FileNotFoundError as error:
        raise DPOConfigurationError(
            f"DPO configuration does not exist: {path}"
        ) from error
    except OSError as error:
        raise DPOConfigurationError(f"cannot read {path}: {error}") from error
    try:
        decoded = tomllib.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise DPOConfigurationError(f"invalid DPO TOML: {error}") from error
    root = _mapping(decoded, location="root")
    model_path = Path(_string(root, "model_config_path", location="root"))
    checkpoint_path = Path(_string(root, "frozen_sft_checkpoint_path", location="root"))
    try:
        model = load_gemma4_model_config(model_path)
        checkpoint = load_frozen_sft_checkpoint(checkpoint_path)
    except ValueError as error:
        raise DPOConfigurationError(f"invalid DPO dependency: {error}") from error
    return parse_dpo_training_config(data, model=model, checkpoint=checkpoint)


def parse_dpo_training_config(
    data: bytes,
    *,
    model: Gemma4ModelConfig,
    checkpoint: FrozenSFTCheckpointRecord,
) -> DPOTrainingConfig:
    """Parse and hash one DPO profile against validated dependencies."""
    try:
        decoded = tomllib.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise DPOConfigurationError(f"invalid DPO TOML: {error}") from error
    root = _mapping(decoded, location="root")
    schema_version = _integer(root, "schema_version", location="root")
    root_keys = _ROOT_KEYS_V2 if schema_version == 2 else _ROOT_KEYS_V1
    _keys(root, root_keys, location="root")
    resolved = {key: root[key] for key in sorted(root_keys)}
    resolved["model_config_sha256"] = model.config_sha256
    resolved["frozen_sft_checkpoint_config_sha256"] = checkpoint.config_sha256
    config_hash = hashlib.sha256(_canonical_json_bytes(resolved)).hexdigest()
    try:
        return DPOTrainingConfig(
            schema_version=schema_version,
            training_id=_string(root, "training_id", location="root"),
            training_version=_integer(root, "training_version", location="root"),
            method=_string(root, "method", location="root"),
            model_config_path=Path(_string(root, "model_config_path", location="root")),
            model=model,
            frozen_sft_checkpoint_path=Path(
                _string(root, "frozen_sft_checkpoint_path", location="root")
            ),
            frozen_sft_checkpoint=checkpoint,
            expected_frozen_sft_config_sha256=_string(
                root, "expected_frozen_sft_config_sha256", location="root"
            ),
            expected_sft_adapter_sha256=_string(
                root, "expected_sft_adapter_sha256", location="root"
            ),
            compiler_config_path=Path(
                _string(root, "compiler_config_path", location="root")
            ),
            expected_compiler_config_sha256=_string(
                root, "expected_compiler_config_sha256", location="root"
            ),
            expected_dataset_id=_string(root, "expected_dataset_id", location="root"),
            expected_dataset_version=_integer(
                root, "expected_dataset_version", location="root"
            ),
            expected_records_sha256=_string(
                root, "expected_records_sha256", location="root"
            ),
            train_artifact_path=(
                None
                if schema_version == 1
                else Path(_string(root, "train_artifact_path", location="root"))
            ),
            expected_train_artifact_sha256=(
                None
                if schema_version == 1
                else _string(root, "expected_train_artifact_sha256", location="root")
            ),
            expected_operational_projection_id=(
                None
                if schema_version == 1
                else _string(
                    root, "expected_operational_projection_id", location="root"
                )
            ),
            expected_operational_projection_records_sha256=(
                None
                if schema_version == 1
                else _string(
                    root,
                    "expected_operational_projection_records_sha256",
                    location="root",
                )
            ),
            expected_evaluator_contract_id=(
                None
                if schema_version == 1
                else _string(root, "expected_evaluator_contract_id", location="root")
            ),
            expected_evaluator_contract_records_sha256=(
                None
                if schema_version == 1
                else _string(
                    root,
                    "expected_evaluator_contract_records_sha256",
                    location="root",
                )
            ),
            native_evidence_path=Path(
                _string(root, "native_evidence_path", location="root")
            ),
            expected_native_evidence_report_id=_string(
                root, "expected_native_evidence_report_id", location="root"
            ),
            expected_native_evidence_sha256=_string(
                root, "expected_native_evidence_sha256", location="root"
            ),
            expected_preference_dataset_sha256=_string(
                root, "expected_preference_dataset_sha256", location="root"
            ),
            expected_framework_dataset_sha256=_string(
                root, "expected_framework_dataset_sha256", location="root"
            ),
            prompt_rendering_policy_id=_string(
                root, "prompt_rendering_policy_id", location="root"
            ),
            dataset_materialization_policy_id=_string(
                root, "dataset_materialization_policy_id", location="root"
            ),
            allowed_split=DatasetSplit(_string(root, "allowed_split", location="root")),
            allowed_record_type=CompiledRecordType(
                _string(root, "allowed_record_type", location="root")
            ),
            pair_type=_string(root, "pair_type", location="root"),
            expected_record_count=_integer(
                root, "expected_record_count", location="root"
            ),
            excluded_record_types=tuple(
                CompiledRecordType(value)
                for value in _strings(root, "excluded_record_types", location="root")
            ),
            output_root=Path(_string(root, "output_root", location="root")),
            seed=_integer(root, "seed", location="root"),
            max_length=_integer(root, "max_length", location="root"),
            max_steps=_integer(root, "max_steps", location="root"),
            per_device_train_batch_size=_integer(
                root, "per_device_train_batch_size", location="root"
            ),
            gradient_accumulation_steps=_integer(
                root, "gradient_accumulation_steps", location="root"
            ),
            gradient_checkpointing=_boolean(
                root, "gradient_checkpointing", location="root"
            ),
            use_cache=_boolean(root, "use_cache", location="root"),
            optimizer=_string(root, "optimizer", location="root"),
            learning_rate=_number(root, "learning_rate", location="root"),
            max_grad_norm=_number(root, "max_grad_norm", location="root"),
            logging_steps=_integer(root, "logging_steps", location="root"),
            loss_type=_string(root, "loss_type", location="root"),
            beta=_number(root, "beta", location="root"),
            reference_policy_id=_string(root, "reference_policy_id", location="root"),
            reference_storage_policy_id=_string(
                root, "reference_storage_policy_id", location="root"
            ),
            train_adapter_name=_string(root, "train_adapter_name", location="root"),
            reference_adapter_name=_string(
                root, "reference_adapter_name", location="root"
            ),
            precompute_ref_log_probs=_boolean(
                root, "precompute_ref_log_probs", location="root"
            ),
            padding_free=_boolean(root, "padding_free", location="root"),
            activation_offload=_boolean(root, "activation_offload", location="root"),
            save_adapter_only=_boolean(root, "save_adapter_only", location="root"),
            push_to_hub=_boolean(root, "push_to_hub", location="root"),
            deterministic_algorithms=_boolean(
                root, "deterministic_algorithms", location="root"
            ),
            config_sha256=config_hash,
        )
    except (ValueError, KeyError) as error:
        raise DPOConfigurationError(f"invalid DPO configuration: {error}") from error


def resolved_dpo_run_sha256(
    config: DPOTrainingConfig,
    *,
    max_steps: int | None = None,
) -> str:
    """Hash the committed profile plus one explicit bounded smoke override."""
    effective_steps = config.max_steps if max_steps is None else max_steps
    if effective_steps <= 0 or effective_steps > config.max_steps:
        raise DPOConfigurationError(
            "max_steps override must be positive and no larger than the profile"
        )
    return hashlib.sha256(
        _canonical_json_bytes(
            {
                "source_config_sha256": config.config_sha256,
                "effective_max_steps": effective_steps,
            }
        )
    ).hexdigest()


def _canonical_json_bytes(value: object) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


def _mapping(value: object, *, location: str) -> Mapping[str, object]:
    if not isinstance(value, dict) or any(not isinstance(key, str) for key in value):
        raise DPOConfigurationError(f"{location} must be a TOML table")
    return cast(Mapping[str, object], value)


def _keys(raw: Mapping[str, object], expected: set[str], *, location: str) -> None:
    if set(raw) != expected:
        raise DPOConfigurationError(
            f"{location} keys differ: missing={sorted(expected - set(raw))}, "
            f"extra={sorted(set(raw) - expected)}"
        )


def _string(raw: Mapping[str, object], key: str, *, location: str) -> str:
    value = raw[key]
    if not isinstance(value, str) or not value.strip():
        raise DPOConfigurationError(f"{location}.{key} must be non-empty text")
    return value


def _strings(raw: Mapping[str, object], key: str, *, location: str) -> tuple[str, ...]:
    value = raw[key]
    if not isinstance(value, list) or any(
        not isinstance(item, str) or not item.strip() for item in value
    ):
        raise DPOConfigurationError(
            f"{location}.{key} must be a list of non-empty text"
        )
    return tuple(cast(list[str], value))


def _integer(raw: Mapping[str, object], key: str, *, location: str) -> int:
    value = raw[key]
    if isinstance(value, bool) or not isinstance(value, int):
        raise DPOConfigurationError(f"{location}.{key} must be an integer")
    return value


def _number(raw: Mapping[str, object], key: str, *, location: str) -> float:
    value = raw[key]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise DPOConfigurationError(f"{location}.{key} must be numeric")
    return float(value)


def _boolean(raw: Mapping[str, object], key: str, *, location: str) -> bool:
    value = raw[key]
    if not isinstance(value, bool):
        raise DPOConfigurationError(f"{location}.{key} must be a boolean")
    return value


def _require_digest(value: str, *, field_name: str) -> None:
    if len(value) != 64 or any(
        character not in "0123456789abcdef" for character in value
    ):
        raise ValueError(f"{field_name} must be a lowercase SHA-256 digest")


def _require_relative(path: Path, *, field_name: str) -> None:
    if path.is_absolute() or ".." in path.parts:
        raise ValueError(f"{field_name} must be repository-relative")
