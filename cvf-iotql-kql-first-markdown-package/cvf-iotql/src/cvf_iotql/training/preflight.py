"""Measured Gemma 4 QLoRA preflight with immutable success/failure evidence."""

from __future__ import annotations

from pathlib import Path

from cvf_iotql.models import chat_template_sha256, tokenizer_vocabulary_size
from cvf_iotql.training.config import SFTTrainingConfig
from cvf_iotql.training.manifests import (
    FailureRecord,
    ModelInspection,
    PreflightManifest,
    RunStatus,
    WrittenRecord,
    collect_repository_identity,
    safe_run_directory,
    utc_now_text,
    write_manifest,
)
from cvf_iotql.training.runtime import (
    CudaMemory,
    FrameworkStack,
    cuda_memory,
    load_and_prepare_gemma4,
    load_framework_stack,
    reset_cuda_memory,
    runtime_environment,
)


def run_gemma4_preflight(
    config: SFTTrainingConfig,
    *,
    run_id: str,
    output_root: Path = Path("experiments/outputs/preflight"),
    stack: FrameworkStack | None = None,
) -> tuple[PreflightManifest, WrittenRecord]:
    """Load, inspect, and record the exact QLoRA target without an optimizer step."""
    repository = collect_repository_identity(require_clean=True)
    created = utc_now_text()
    run_directory = safe_run_directory(output_root, run_id)
    active_stack: FrameworkStack | None = stack
    environment = None
    inspection = None
    memory = CudaMemory(None, None)
    failure = None
    status = RunStatus.FAILED
    try:
        active_stack = active_stack or load_framework_stack()
        environment = runtime_environment(active_stack)
        reset_cuda_memory(active_stack)
        prepared = load_and_prepare_gemma4(
            config.model,
            config.lora,
            gradient_checkpointing=config.gradient_checkpointing,
            stack=active_stack,
        )
        processor = prepared.components.processor
        vocabulary_before = tokenizer_vocabulary_size(processor)
        vocabulary_after = tokenizer_vocabulary_size(processor)
        inspection = ModelInspection(
            chat_template_sha256=chat_template_sha256(processor),
            vocabulary_size_before=vocabulary_before,
            vocabulary_size_after=vocabulary_after,
            compute_dtype=prepared.components.compute_dtype_name,
            parameters=prepared.inspection,
        )
        memory = cuda_memory(active_stack)
        status = RunStatus.COMPLETED
    except Exception as error:
        if active_stack is not None:
            memory = cuda_memory(active_stack)
        failure = FailureRecord(
            stage="model_preflight",
            error_type=type(error).__name__,
            message=str(error),
        )
    manifest = PreflightManifest(
        schema_version=1,
        artifact_kind="gemma4_preflight",
        run_id=run_id,
        created_at_utc=created,
        completed_at_utc=utc_now_text(),
        status=status,
        smoke_only=True,
        research_result=False,
        final_test_records_used=False,
        model=config.model.descriptor,
        model_config_sha256=config.model.config_sha256,
        repository=repository,
        environment=environment,
        inspection=inspection,
        memory=memory,
        failure=failure,
    )
    written = write_manifest(run_directory / "manifest.json", manifest)
    return manifest, written
