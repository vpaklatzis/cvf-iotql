"""Strict seeded configuration for Gemma 4 completion-only SFT."""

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

DEFAULT_E4B_SFT_CONFIG: Final = Path("configs/training/gemma4_e4b_sft_smoke.toml")
DEFAULT_12B_SFT_CONFIG: Final = Path("configs/training/gemma4_12b_sft.toml")


class SFTConfigurationError(ValueError):
    """Raised when a training profile is incomplete, mutable, or unsafe."""


@dataclass(frozen=True, slots=True)
class LoRAConfig:
    """Reversible language-model-only PEFT settings."""

    rank: int
    alpha: int
    dropout: float
    bias: str
    task_type: str
    use_model_family_defaults: bool
    train_embeddings: bool
    train_lm_head: bool

    def __post_init__(self) -> None:
        if self.rank <= 0 or self.alpha <= 0:
            raise ValueError("LoRA rank and alpha must be positive")
        if not isfinite(self.dropout) or not 0.0 <= self.dropout < 1.0:
            raise ValueError("LoRA dropout must be finite and in [0, 1)")
        if self.bias != "none" or self.task_type != "CAUSAL_LM":
            raise ValueError("unsupported LoRA bias or task type")
        if not self.use_model_family_defaults:
            raise ValueError("Gemma 4 must use inspected PEFT family defaults")
        if self.train_embeddings or self.train_lm_head:
            raise ValueError("Issue 013 cannot train embeddings or lm_head")


@dataclass(frozen=True, slots=True)
class SFTTrainingConfig:
    """Complete immutable data, optimizer, adapter, and output configuration."""

    schema_version: int
    training_id: str
    training_version: int
    method: str
    model_config_path: Path
    model: Gemma4ModelConfig
    compiler_config_path: Path
    expected_compiler_config_sha256: str
    train_artifact_path: Path | None
    expected_train_artifact_sha256: str | None
    expected_operational_projection_id: str | None
    expected_operational_projection_records_sha256: str | None
    expected_evaluator_contract_id: str | None
    expected_evaluator_contract_records_sha256: str | None
    expected_dataset_id: str
    expected_dataset_version: int
    expected_records_sha256: str
    expected_training_dataset_sha256: str
    allowed_split: DatasetSplit
    allowed_record_type: CompiledRecordType
    expected_record_count: int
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
    completion_only_loss: bool
    save_adapter_only: bool
    push_to_hub: bool
    deterministic_algorithms: bool
    lora: LoRAConfig
    config_sha256: str

    def __post_init__(self) -> None:
        if self.schema_version not in {1, 2}:
            raise ValueError("SFT training schema_version must be 1 or 2")
        require_non_empty(self.training_id, field_name="training_id")
        if self.training_version <= 0:
            raise ValueError("training_version must be positive")
        if self.method != "sft_qlora":
            raise ValueError("Issue 013 supports only sft_qlora")
        for field_name in (
            "expected_compiler_config_sha256",
            "expected_records_sha256",
            "expected_training_dataset_sha256",
            "config_sha256",
        ):
            _require_digest(getattr(self, field_name), field_name=field_name)
        if self.schema_version == 1:
            if any(
                value is not None
                for value in (
                    self.train_artifact_path,
                    self.expected_train_artifact_sha256,
                    self.expected_operational_projection_id,
                    self.expected_operational_projection_records_sha256,
                    self.expected_evaluator_contract_id,
                    self.expected_evaluator_contract_records_sha256,
                )
            ):
                raise ValueError("legacy SFT cannot name an isolated train artifact")
        else:
            custody = (
                self.train_artifact_path,
                self.expected_train_artifact_sha256,
                self.expected_operational_projection_id,
                self.expected_operational_projection_records_sha256,
                self.expected_evaluator_contract_id,
                self.expected_evaluator_contract_records_sha256,
            )
            if self.training_version != 2 or any(value is None for value in custody):
                raise ValueError(
                    "remediated SFT requires version 2 and complete train custody"
                )
            assert self.expected_train_artifact_sha256 is not None
            _require_digest(
                self.expected_train_artifact_sha256,
                field_name="expected_train_artifact_sha256",
            )
            for field_name in (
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
            assert self.train_artifact_path is not None
            _require_relative(
                self.train_artifact_path, field_name="train_artifact_path"
            )
        require_non_empty(self.expected_dataset_id, field_name="expected_dataset_id")
        if self.expected_dataset_version <= 0 or self.expected_record_count <= 0:
            raise ValueError(
                "dataset version and expected record count must be positive"
            )
        if self.allowed_split is not DatasetSplit.TRAIN:
            raise ValueError("SFT can consume only the protected train split")
        if self.allowed_record_type is not CompiledRecordType.SFT:
            raise ValueError("Issue 013 can consume only SFT records")
        if self.output_root.is_absolute():
            raise ValueError("output_root must remain repository-relative")
        if self.seed < 0:
            raise ValueError("seed must be non-negative")
        if self.max_length <= 0 or self.max_length > self.model.context_window_tokens:
            raise ValueError("max_length must fit the configured context window")
        if self.max_steps <= 0:
            raise ValueError("max_steps must be positive")
        if self.per_device_train_batch_size != 1:
            raise ValueError("Issue 013 profiles require batch size one")
        if self.gradient_accumulation_steps <= 0:
            raise ValueError("gradient_accumulation_steps must be positive")
        if not self.gradient_checkpointing or self.use_cache:
            raise ValueError("training requires checkpointing and disabled cache")
        if self.optimizer != "adamw_torch_fused":
            raise ValueError("unsupported Issue 013 optimizer")
        if not isfinite(self.learning_rate) or self.learning_rate <= 0:
            raise ValueError("learning_rate must be finite and positive")
        if not isfinite(self.max_grad_norm) or self.max_grad_norm <= 0:
            raise ValueError("max_grad_norm must be finite and positive")
        if self.logging_steps <= 0:
            raise ValueError("logging_steps must be positive")
        if not self.completion_only_loss:
            raise ValueError("Issue 013 requires completion-only loss")
        if not self.save_adapter_only:
            raise ValueError("Issue 013 saves reversible adapters only")
        if self.push_to_hub:
            raise ValueError("Issue 013 cannot push adapters to a public hub")
        if not self.deterministic_algorithms:
            raise ValueError("Issue 013 smoke profiles require deterministic seeds")


_ROOT_KEYS_V1 = {
    "schema_version",
    "training_id",
    "training_version",
    "method",
    "model_config_path",
    "compiler_config_path",
    "expected_compiler_config_sha256",
    "expected_dataset_id",
    "expected_dataset_version",
    "expected_records_sha256",
    "expected_training_dataset_sha256",
    "allowed_split",
    "allowed_record_type",
    "expected_record_count",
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
    "completion_only_loss",
    "save_adapter_only",
    "push_to_hub",
    "deterministic_algorithms",
    "lora",
}
_ROOT_KEYS_V2 = _ROOT_KEYS_V1 | {
    "train_artifact_path",
    "expected_train_artifact_sha256",
    "expected_operational_projection_id",
    "expected_operational_projection_records_sha256",
    "expected_evaluator_contract_id",
    "expected_evaluator_contract_records_sha256",
}
_LORA_KEYS = {
    "rank",
    "alpha",
    "dropout",
    "bias",
    "task_type",
    "use_model_family_defaults",
    "train_embeddings",
    "train_lm_head",
}


def load_sft_training_config(
    path: Path = DEFAULT_E4B_SFT_CONFIG,
) -> SFTTrainingConfig:
    """Load one strict SFT profile and its pinned model profile."""
    try:
        data = path.read_bytes()
    except FileNotFoundError as error:
        raise SFTConfigurationError(
            f"SFT configuration does not exist: {path}"
        ) from error
    except OSError as error:
        raise SFTConfigurationError(f"cannot read {path}: {error}") from error
    try:
        decoded = tomllib.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise SFTConfigurationError(f"invalid SFT TOML: {error}") from error
    raw = _mapping(decoded, location="root")
    model_path = Path(_string(raw, "model_config_path", location="root"))
    try:
        model = load_gemma4_model_config(model_path)
    except ValueError as error:
        raise SFTConfigurationError(f"invalid SFT model profile: {error}") from error
    return parse_sft_training_config(data, model=model)


def parse_sft_training_config(
    data: bytes,
    *,
    model: Gemma4ModelConfig,
) -> SFTTrainingConfig:
    """Parse and hash one SFT profile against an already validated model."""
    try:
        decoded = tomllib.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise SFTConfigurationError(f"invalid SFT TOML: {error}") from error
    root = _mapping(decoded, location="root")
    schema_version = _integer(root, "schema_version", location="root")
    root_keys = _ROOT_KEYS_V2 if schema_version == 2 else _ROOT_KEYS_V1
    _keys(root, root_keys, location="root")
    lora = _mapping(root["lora"], location="lora")
    _keys(lora, _LORA_KEYS, location="lora")
    resolved: dict[str, object] = {
        key: root[key] for key in sorted(root_keys - {"lora"})
    }
    resolved["model_config_sha256"] = model.config_sha256
    resolved["lora"] = {key: lora[key] for key in sorted(_LORA_KEYS)}
    config_hash = hashlib.sha256(_canonical_json_bytes(resolved)).hexdigest()
    try:
        return SFTTrainingConfig(
            schema_version=schema_version,
            training_id=_string(root, "training_id", location="root"),
            training_version=_integer(root, "training_version", location="root"),
            method=_string(root, "method", location="root"),
            model_config_path=Path(_string(root, "model_config_path", location="root")),
            model=model,
            compiler_config_path=Path(
                _string(root, "compiler_config_path", location="root")
            ),
            expected_compiler_config_sha256=_string(
                root, "expected_compiler_config_sha256", location="root"
            ),
            train_artifact_path=(
                None
                if schema_version == 1
                else Path(_string(root, "train_artifact_path", location="root"))
            ),
            expected_train_artifact_sha256=(
                None
                if schema_version == 1
                else _string(
                    root,
                    "expected_train_artifact_sha256",
                    location="root",
                )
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
            expected_dataset_id=_string(root, "expected_dataset_id", location="root"),
            expected_dataset_version=_integer(
                root, "expected_dataset_version", location="root"
            ),
            expected_records_sha256=_string(
                root, "expected_records_sha256", location="root"
            ),
            expected_training_dataset_sha256=_string(
                root, "expected_training_dataset_sha256", location="root"
            ),
            allowed_split=DatasetSplit(_string(root, "allowed_split", location="root")),
            allowed_record_type=CompiledRecordType(
                _string(root, "allowed_record_type", location="root")
            ),
            expected_record_count=_integer(
                root, "expected_record_count", location="root"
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
            completion_only_loss=_boolean(
                root, "completion_only_loss", location="root"
            ),
            save_adapter_only=_boolean(root, "save_adapter_only", location="root"),
            push_to_hub=_boolean(root, "push_to_hub", location="root"),
            deterministic_algorithms=_boolean(
                root, "deterministic_algorithms", location="root"
            ),
            lora=LoRAConfig(
                rank=_integer(lora, "rank", location="lora"),
                alpha=_integer(lora, "alpha", location="lora"),
                dropout=_number(lora, "dropout", location="lora"),
                bias=_string(lora, "bias", location="lora"),
                task_type=_string(lora, "task_type", location="lora"),
                use_model_family_defaults=_boolean(
                    lora, "use_model_family_defaults", location="lora"
                ),
                train_embeddings=_boolean(lora, "train_embeddings", location="lora"),
                train_lm_head=_boolean(lora, "train_lm_head", location="lora"),
            ),
            config_sha256=config_hash,
        )
    except ValueError as error:
        raise SFTConfigurationError(f"invalid SFT configuration: {error}") from error


def resolved_sft_run_sha256(
    config: SFTTrainingConfig,
    *,
    max_steps: int | None = None,
) -> str:
    """Hash the committed profile plus an explicit bounded smoke-step override."""
    effective_steps = config.max_steps if max_steps is None else max_steps
    if effective_steps <= 0 or effective_steps > config.max_steps:
        raise SFTConfigurationError(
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
        raise SFTConfigurationError(f"{location} must be a TOML table")
    return cast(Mapping[str, object], value)


def _keys(raw: Mapping[str, object], expected: set[str], *, location: str) -> None:
    if set(raw) != expected:
        missing = sorted(expected - set(raw))
        extra = sorted(set(raw) - expected)
        raise SFTConfigurationError(
            f"{location} keys differ: missing={missing}, extra={extra}"
        )


def _string(raw: Mapping[str, object], key: str, *, location: str) -> str:
    value = raw[key]
    if not isinstance(value, str) or not value.strip():
        raise SFTConfigurationError(f"{location}.{key} must be non-empty text")
    return value


def _integer(raw: Mapping[str, object], key: str, *, location: str) -> int:
    value = raw[key]
    if isinstance(value, bool) or not isinstance(value, int):
        raise SFTConfigurationError(f"{location}.{key} must be an integer")
    return value


def _number(raw: Mapping[str, object], key: str, *, location: str) -> float:
    value = raw[key]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise SFTConfigurationError(f"{location}.{key} must be numeric")
    return float(value)


def _boolean(raw: Mapping[str, object], key: str, *, location: str) -> bool:
    value = raw[key]
    if not isinstance(value, bool):
        raise SFTConfigurationError(f"{location}.{key} must be a boolean")
    return value


def _require_digest(value: str, *, field_name: str) -> None:
    if len(value) != 64 or any(
        character not in "0123456789abcdef" for character in value
    ):
        raise ValueError(f"{field_name} must be a lowercase SHA-256 digest")


def _require_relative(path: Path, *, field_name: str) -> None:
    if path.is_absolute() or ".." in path.parts:
        raise ValueError(f"{field_name} must be repository-relative")
