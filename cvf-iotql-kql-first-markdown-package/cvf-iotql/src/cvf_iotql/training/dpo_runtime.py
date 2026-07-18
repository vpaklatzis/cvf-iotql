"""Fixed-SFT-reference runtime mechanics for ordinary Gemma 4 DPO."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from importlib import import_module
from math import isfinite
from typing import Any

from cvf_iotql.models import Gemma4LoadedComponents, load_gemma4_components
from cvf_iotql.training.dpo_artifacts import (
    DPOArtifactError,
    ReferenceLogProbabilityArtifact,
    reference_logps_from_rows,
)
from cvf_iotql.training.dpo_config import DPOTrainingConfig
from cvf_iotql.training.manifests import hash_directory
from cvf_iotql.training.runtime import (
    FrameworkStack,
    PreparedGemma4,
    TrainingDependencyError,
    inspect_trainable_parameters,
)


class DPOReferenceError(ValueError):
    """Raised when the train/reference adapters are absent, mutable, or unequal."""


@dataclass(frozen=True, slots=True)
class ReferenceAdapterInspection:
    """Measured tensor identity and frozen-state proof for TRL's reference copy."""

    train_adapter_name: str
    reference_adapter_name: str
    parameter_count: int
    train_tensor_sha256: str
    reference_tensor_sha256: str
    tensors_equal: bool
    reference_parameters_frozen: bool

    def __post_init__(self) -> None:
        if self.parameter_count <= 0:
            raise ValueError("reference adapter must contain parameters")
        for field_name in ("train_tensor_sha256", "reference_tensor_sha256"):
            _require_digest(getattr(self, field_name), field_name=field_name)
        if not self.tensors_equal or not self.reference_parameters_frozen:
            raise ValueError("fixed reference adapter is not an equal frozen copy")
        if self.train_tensor_sha256 != self.reference_tensor_sha256:
            raise ValueError("equal adapters must have the same normalized tensor hash")


@dataclass(frozen=True, slots=True)
class PolicyPreferenceMargin:
    """Completion-only policy log probabilities for one ordered pair."""

    record_id: str
    chosen_logp: float
    rejected_logp: float
    chosen_minus_rejected_margin: float

    def __post_init__(self) -> None:
        if not self.record_id:
            raise ValueError("policy-margin record_id must be non-empty")
        if not all(
            isfinite(value)
            for value in (
                self.chosen_logp,
                self.rejected_logp,
                self.chosen_minus_rejected_margin,
            )
        ):
            raise ValueError("policy preference margins must be finite")
        if (
            abs(
                self.chosen_minus_rejected_margin
                - (self.chosen_logp - self.rejected_logp)
            )
            > 1e-9
        ):
            raise ValueError("policy preference margin is inconsistent")


def load_and_prepare_dpo_gemma4(
    config: DPOTrainingConfig,
    *,
    stack: FrameworkStack,
) -> PreparedGemma4:
    """Load the pinned base and frozen SFT adapter as trainable policy `default`."""
    checkpoint = config.frozen_sft_checkpoint
    observed_adapter_hash = hash_directory(checkpoint.adapter_path)
    if observed_adapter_hash != config.expected_sft_adapter_sha256:
        raise DPOReferenceError("local frozen SFT adapter tree hash differs")
    try:
        components = load_gemma4_components(config.model)
    except RuntimeError as error:
        raise TrainingDependencyError(str(error)) from error
    model = stack.peft.prepare_model_for_kbit_training(
        components.model,
        use_gradient_checkpointing=config.gradient_checkpointing,
    )
    model.config.use_cache = False
    model = stack.peft.PeftModel.from_pretrained(
        model,
        str(checkpoint.adapter_path),
        adapter_name=config.train_adapter_name,
        is_trainable=True,
        autocast_adapter_dtype=False,
    )
    peft_config = model.peft_config.get(config.train_adapter_name)
    target_modules = getattr(peft_config, "target_modules", None)
    resolved_targets: tuple[str, ...]
    if isinstance(target_modules, str):
        resolved_targets = (target_modules,)
    elif isinstance(target_modules, (set, list, tuple)):
        resolved_targets = tuple(sorted(str(item) for item in target_modules))
    else:
        raise DPOReferenceError("loaded SFT adapter has no target-module identity")
    inspection = inspect_trainable_parameters(
        model,
        target_module_policy="frozen-issue-013-sft-adapter-v1",
        resolved_target_modules=resolved_targets,
    )
    model.train()
    return PreparedGemma4(
        components=Gemma4LoadedComponents(
            torch=components.torch,
            processor=components.processor,
            model=model,
            compute_dtype_name=components.compute_dtype_name,
        ),
        model=model,
        inspection=inspection,
    )


def inspect_fixed_reference_adapters(
    model: Any,
    *,
    train_adapter_name: str,
    reference_adapter_name: str,
    torch: Any,
) -> ReferenceAdapterInspection:
    """Require exact tensor equality and a wholly frozen TRL reference adapter."""
    train = _adapter_parameters(model, train_adapter_name)
    reference = _adapter_parameters(model, reference_adapter_name)
    if not train or not reference:
        raise DPOReferenceError("train or reference adapter parameters are missing")
    if set(train) != set(reference):
        raise DPOReferenceError("train/reference adapter parameter names differ")
    equal = all(torch.equal(train[name], reference[name]) for name in sorted(train))
    frozen = all(not bool(parameter.requires_grad) for parameter in reference.values())
    if not equal:
        raise DPOReferenceError("TRL reference adapter differs from initial SFT policy")
    if not frozen:
        raise DPOReferenceError("TRL reference adapter contains trainable parameters")
    train_hash = _parameter_mapping_sha256(train, torch=torch)
    reference_hash = _parameter_mapping_sha256(reference, torch=torch)
    return ReferenceAdapterInspection(
        train_adapter_name=train_adapter_name,
        reference_adapter_name=reference_adapter_name,
        parameter_count=len(reference),
        train_tensor_sha256=train_hash,
        reference_tensor_sha256=reference_hash,
        tensors_equal=equal,
        reference_parameters_frozen=frozen,
    )


def synchronize_reference_adapter_storage(
    model: Any,
    *,
    train_adapter_name: str,
    reference_adapter_name: str,
    torch: Any,
) -> None:
    """Make PEFT's new reference parameters exact frozen storage copies."""
    train = _adapter_parameters(model, train_adapter_name)
    reference = _adapter_parameters(model, reference_adapter_name)
    if not train or not reference or set(train) != set(reference):
        raise DPOReferenceError(
            "train/reference adapters cannot be synchronized by exact name"
        )
    with torch.no_grad():
        for name in sorted(train):
            reference_parameter = reference[name]
            reference_parameter.data = train[name].detach().clone()
            reference_parameter.requires_grad_(False)


def adapter_tensor_sha256(model: Any, *, adapter_name: str, torch: Any) -> str:
    """Hash one adapter's normalized names, shapes, dtypes, and exact tensor bytes."""
    parameters = _adapter_parameters(model, adapter_name)
    if not parameters:
        raise DPOReferenceError(f"adapter parameters are missing: {adapter_name}")
    return _parameter_mapping_sha256(parameters, torch=torch)


def reattach_reloaded_reference_logps(
    dataset: Any,
    artifact: ReferenceLogProbabilityArtifact,
) -> Any:
    """Replace framework-cached values with strict values reloaded from disk."""
    expected_ids = tuple(item.record_id for item in artifact.values)
    observed_ids = tuple(str(item) for item in dataset["record_id"])
    if observed_ids != expected_ids:
        raise DPOArtifactError(
            "framework dataset order differs from reloaded reference logps"
        )
    columns = set(str(item) for item in dataset.column_names)
    removable = [
        name for name in ("ref_chosen_logps", "ref_rejected_logps") if name in columns
    ]
    updated = dataset.remove_columns(removable) if removable else dataset
    updated = updated.add_column(
        "ref_chosen_logps", [item.chosen_logp for item in artifact.values]
    )
    updated = updated.add_column(
        "ref_rejected_logps", [item.rejected_logp for item in artifact.values]
    )
    round_trip = reference_logps_from_rows(updated, expected_record_ids=expected_ids)
    if round_trip != artifact.values:
        raise DPOArtifactError("reloaded reference logps changed during reattachment")
    return updated


def measure_policy_preference_margins(
    trainer: Any,
    rows: Any,
) -> tuple[PolicyPreferenceMargin, ...]:
    """Measure TRL-equivalent completion log probabilities without gradients."""
    try:
        from trl.trainer.utils import selective_log_softmax
    except ImportError as error:
        raise DPOReferenceError(
            "pinned TRL selective log-softmax helper is unavailable"
        ) from error
    torch = import_module("torch")
    model = trainer.model
    was_training = bool(model.training)
    model.eval()
    measured: list[PolicyPreferenceMargin] = []
    try:
        for row in rows:
            record_id = row.get("record_id")
            if not isinstance(record_id, str) or not record_id:
                raise DPOReferenceError("policy-margin row lacks record_id")
            batch = trainer.data_collator([dict(row)])
            batch = trainer._prepare_inputs(batch)
            model_kwargs = {
                key: value
                for key, value in batch.items()
                if key
                not in {
                    "completion_mask",
                    "ref_chosen_logps",
                    "ref_rejected_logps",
                }
            }
            model_kwargs["use_cache"] = False
            # This mirrors pinned TRL's completion-only policy-logp branch.
            with torch.no_grad(), trainer.accelerator.autocast():
                outputs = model(**model_kwargs)
            input_ids = batch["input_ids"]
            completion_mask = batch["completion_mask"]
            shift_logits = outputs.logits[..., :-1, :]
            shift_labels = input_ids[..., 1:]
            shift_completion_mask = completion_mask[..., 1:]
            per_token_logps = selective_log_softmax(shift_logits, shift_labels)
            per_token_logps[shift_completion_mask == 0] = 0.0
            logps = per_token_logps.sum(dim=1)
            chosen, rejected = logps.chunk(2, dim=0)
            chosen_value = float(chosen[0].detach().cpu().item())
            rejected_value = float(rejected[0].detach().cpu().item())
            measured.append(
                PolicyPreferenceMargin(
                    record_id=record_id,
                    chosen_logp=chosen_value,
                    rejected_logp=rejected_value,
                    chosen_minus_rejected_margin=chosen_value - rejected_value,
                )
            )
    finally:
        if was_training:
            model.train()
    return tuple(measured)


def _adapter_parameters(model: Any, adapter_name: str) -> dict[str, Any]:
    marker = f".{adapter_name}."
    result: dict[str, Any] = {}
    for name, parameter in model.named_parameters():
        name = str(name)
        if marker not in name:
            continue
        normalized = name.replace(marker, ".adapter.")
        if normalized in result:
            raise DPOReferenceError("normalized adapter parameter names collide")
        result[normalized] = parameter
    return result


def _parameter_mapping_sha256(parameters: dict[str, Any], *, torch: Any) -> str:
    hasher = hashlib.sha256()
    for name in sorted(parameters):
        tensor = parameters[name].detach().cpu().contiguous()
        metadata = json.dumps(
            {
                "name": name,
                "shape": [int(value) for value in tensor.shape],
                "dtype": str(tensor.dtype),
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        raw = tensor.view(torch.uint8).numpy().tobytes()
        hasher.update(len(metadata).to_bytes(8, "big"))
        hasher.update(metadata)
        hasher.update(len(raw).to_bytes(8, "big"))
        hasher.update(raw)
    return hasher.hexdigest()


def _require_digest(value: str, *, field_name: str) -> None:
    if len(value) != 64 or any(
        character not in "0123456789abcdef" for character in value
    ):
        raise ValueError(f"{field_name} must be a lowercase SHA-256 digest")
