"""Lazy optional-framework runtime for Gemma 4 QLoRA mechanics."""

from __future__ import annotations

import importlib.metadata
import os
import platform
import sys
from dataclasses import dataclass
from importlib import import_module
from typing import Any

from cvf_iotql.models import Gemma4LoadedComponents, Gemma4ModelConfig
from cvf_iotql.models.gemma4 import load_gemma4_components
from cvf_iotql.training.config import LoRAConfig


class TrainingDependencyError(RuntimeError):
    """Raised when the exact optional training stack is unavailable."""


class TrainableParameterError(ValueError):
    """Raised when PEFT exposes an unintended trainable parameter."""


@dataclass(frozen=True, slots=True)
class FrameworkStack:
    """Opaque imported modules required only by real local model commands."""

    torch: Any
    transformers: Any
    peft: Any
    trl: Any
    datasets: Any


@dataclass(frozen=True, slots=True)
class ParameterInspection:
    """Exact trainable names and parameter counts after PEFT attachment."""

    target_module_policy: str
    resolved_target_modules: tuple[str, ...]
    trainable_parameter_names: tuple[str, ...]
    trainable_parameter_count: int
    total_parameter_count: int

    def __post_init__(self) -> None:
        if not self.target_module_policy.strip() or not self.resolved_target_modules:
            raise ValueError("resolved LoRA target identity is required")
        if not self.trainable_parameter_names:
            raise ValueError("at least one trainable LoRA parameter is required")
        if self.trainable_parameter_count <= 0 or self.total_parameter_count <= 0:
            raise ValueError("parameter counts must be positive")
        if self.trainable_parameter_count >= self.total_parameter_count:
            raise ValueError("QLoRA must train fewer parameters than the base model")


@dataclass(frozen=True, slots=True)
class PreparedGemma4:
    """Prepared processor/model pair plus measured adapter parameter scope."""

    components: Gemma4LoadedComponents
    model: Any
    inspection: ParameterInspection


@dataclass(frozen=True, slots=True)
class LoRATargetResolution:
    """Pinned PEFT Gemma 4 default plus an audited model-type compatibility path."""

    peft_value: str
    policy: str


@dataclass(frozen=True, slots=True)
class RuntimeEnvironment:
    """Reproducibility identity for one imported local training stack."""

    python_version: str
    platform: str
    architecture: str
    dependency_versions: tuple[tuple[str, str], ...]
    cuda_runtime: str | None
    cuda_driver: str | None
    gpu_name: str | None
    gpu_total_memory_bytes: int | None


@dataclass(frozen=True, slots=True)
class CudaMemory:
    """Measured CUDA allocation diagnostics; never a performance benchmark."""

    peak_allocated_bytes: int | None
    peak_reserved_bytes: int | None


_REQUIRED_DISTRIBUTIONS = (
    "accelerate",
    "bitsandbytes",
    "datasets",
    "evaluate",
    "huggingface-hub",
    "numpy",
    "peft",
    "pillow",
    "protobuf",
    "safetensors",
    "sentencepiece",
    "torch",
    "torchvision",
    "transformers",
    "trl",
)


def load_framework_stack() -> FrameworkStack:
    """Import the optional stack only when an explicit model command runs."""
    try:
        return FrameworkStack(
            torch=import_module("torch"),
            transformers=import_module("transformers"),
            peft=import_module("peft"),
            trl=import_module("trl"),
            datasets=import_module("datasets"),
        )
    except ImportError as error:
        raise TrainingDependencyError(
            "model training dependencies are missing; install the exact "
            "project 'training' optional dependency group"
        ) from error


def load_and_prepare_gemma4(
    model_config: Gemma4ModelConfig,
    lora: LoRAConfig,
    *,
    gradient_checkpointing: bool,
    stack: FrameworkStack | None = None,
) -> PreparedGemma4:
    """Load the quantized target, prepare k-bit training, and attach LoRA."""
    active_stack = stack or load_framework_stack()
    try:
        components = load_gemma4_components(model_config)
    except RuntimeError as error:
        raise TrainingDependencyError(str(error)) from error
    model = active_stack.peft.prepare_model_for_kbit_training(
        components.model,
        use_gradient_checkpointing=gradient_checkpointing,
    )
    model.config.use_cache = False
    targets = resolve_lora_targets(model, active_stack.peft)
    peft_config = active_stack.peft.LoraConfig(
        r=lora.rank,
        lora_alpha=lora.alpha,
        lora_dropout=lora.dropout,
        bias=lora.bias,
        task_type=lora.task_type,
        target_modules=targets.peft_value,
    )
    model = active_stack.peft.get_peft_model(model, peft_config)
    inspection = inspect_trainable_parameters(
        model,
        target_module_policy=targets.policy,
        resolved_target_modules=(targets.peft_value,),
    )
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


def resolve_lora_targets(model: Any, peft: Any) -> LoRATargetResolution:
    """Resolve only PEFT's pinned, language-scoped Gemma 4 default."""
    model_type = str(getattr(getattr(model, "config", None), "model_type", ""))
    mapping = peft.utils.constants.TRANSFORMERS_MODELS_TO_LORA_TARGET_MODULES_MAPPING
    target = mapping.get("gemma4")
    expected = r".*language_model\..*\.(q_proj|v_proj)"
    if target != expected:
        raise TrainableParameterError(
            "pinned PEFT Gemma 4 target default differs from the audited "
            "language-model q_proj/v_proj expression"
        )
    if model_type == "gemma4":
        policy = "peft-gemma4-default-v1"
    elif model_type == "gemma4_unified":
        policy = "peft-gemma4-default-for-gemma4-unified-v1"
    else:
        raise TrainableParameterError(
            f"unsupported Gemma 4 model_type for LoRA targets: {model_type or 'missing'}"
        )
    return LoRATargetResolution(peft_value=target, policy=policy)


def inspect_trainable_parameters(
    model: Any,
    *,
    target_module_policy: str,
    resolved_target_modules: tuple[str, ...],
) -> ParameterInspection:
    """Record and constrain every trainable parameter after PEFT attachment."""
    trainable: list[str] = []
    trainable_count = 0
    total_count = 0
    for name, parameter in model.named_parameters():
        count = int(parameter.numel())
        total_count += count
        if bool(parameter.requires_grad):
            trainable.append(str(name))
            trainable_count += count
    peft_counter = getattr(model, "get_nb_trainable_parameters", None)
    if callable(peft_counter):
        reported_trainable, reported_total = peft_counter()
        if int(reported_trainable) != trainable_count:
            raise TrainableParameterError(
                "PEFT and explicit trainable parameter counts differ"
            )
        total_count = int(reported_total)
    names = tuple(sorted(trainable))
    forbidden = tuple(
        name for name in names if "embed_tokens" in name or "lm_head" in name
    )
    if forbidden:
        raise TrainableParameterError(
            f"embeddings or lm_head became trainable: {forbidden}"
        )
    non_lora = tuple(name for name in names if "lora_" not in name)
    if non_lora:
        raise TrainableParameterError(
            f"non-LoRA parameters became trainable: {non_lora}"
        )
    non_language = tuple(name for name in names if "language_model" not in name)
    if non_language:
        raise TrainableParameterError(
            f"LoRA reached non-language-model modules: {non_language}"
        )
    return ParameterInspection(
        target_module_policy=target_module_policy,
        resolved_target_modules=resolved_target_modules,
        trainable_parameter_names=names,
        trainable_parameter_count=trainable_count,
        total_parameter_count=total_count,
    )


def set_reproducible_seed(stack: FrameworkStack, seed: int) -> None:
    """Seed supported frameworks and request deterministic CUDA algorithms."""
    os.environ.setdefault("CUBLAS_WORKSPACE_CONFIG", ":4096:8")
    stack.transformers.set_seed(seed)
    stack.torch.manual_seed(seed)
    if stack.torch.cuda.is_available():
        stack.torch.cuda.manual_seed_all(seed)
    stack.torch.use_deterministic_algorithms(True, warn_only=True)


def reset_cuda_memory(stack: FrameworkStack) -> None:
    """Reset peak-memory counters before the measured operation."""
    if stack.torch.cuda.is_available():
        stack.torch.cuda.empty_cache()
        stack.torch.cuda.reset_peak_memory_stats()


def cuda_memory(stack: FrameworkStack) -> CudaMemory:
    """Read actual allocated/reserved peaks when CUDA is available."""
    if not stack.torch.cuda.is_available():
        return CudaMemory(None, None)
    return CudaMemory(
        peak_allocated_bytes=int(stack.torch.cuda.max_memory_allocated()),
        peak_reserved_bytes=int(stack.torch.cuda.max_memory_reserved()),
    )


def runtime_environment(stack: FrameworkStack) -> RuntimeEnvironment:
    """Collect exact interpreter, package, CUDA, and GPU identity."""
    versions: list[tuple[str, str]] = []
    for distribution in _REQUIRED_DISTRIBUTIONS:
        try:
            version = importlib.metadata.version(distribution)
        except importlib.metadata.PackageNotFoundError:
            version = "missing"
        versions.append((distribution, version))
    torch = stack.torch
    if torch.cuda.is_available():
        properties = torch.cuda.get_device_properties(0)
        gpu_name = str(properties.name)
        gpu_total_memory = int(properties.total_memory)
        driver_getter = getattr(torch.cuda, "driver_version", None)
        cuda_driver = str(driver_getter()) if callable(driver_getter) else None
    else:
        gpu_name = None
        gpu_total_memory = None
        cuda_driver = None
    runtime = getattr(torch.version, "cuda", None)
    return RuntimeEnvironment(
        python_version=sys.version.split()[0],
        platform=platform.platform(),
        architecture=platform.machine(),
        dependency_versions=tuple(versions),
        cuda_runtime=None if runtime is None else str(runtime),
        cuda_driver=cuda_driver,
        gpu_name=gpu_name,
        gpu_total_memory_bytes=gpu_total_memory,
    )
