"""Adapter-only Gemma 4 QLoRA SFT smoke pipeline."""

from __future__ import annotations

from pathlib import Path, PurePosixPath
from typing import Any, cast

from cvf_iotql.models import chat_template_sha256, tokenizer_vocabulary_size
from cvf_iotql.training.collator import Gemma4CompletionCollator
from cvf_iotql.training.config import (
    SFTTrainingConfig,
    resolved_sft_run_sha256,
)
from cvf_iotql.training.datasets import build_sft_dataset, conversations_for_framework
from cvf_iotql.training.manifests import (
    FailureRecord,
    ModelInspection,
    RunStatus,
    SFTManifest,
    WrittenRecord,
    collect_repository_identity,
    explicit_train_data_custody,
    hash_directory,
    safe_run_directory,
    utc_now_text,
    write_manifest,
)
from cvf_iotql.training.models import SFTDataset
from cvf_iotql.training.runtime import (
    CudaMemory,
    FrameworkStack,
    cuda_memory,
    load_and_prepare_gemma4,
    load_framework_stack,
    reset_cuda_memory,
    runtime_environment,
    set_reproducible_seed,
)


def run_sft_smoke(
    config: SFTTrainingConfig,
    *,
    run_id: str,
    max_steps: int | None = None,
    stack: FrameworkStack | None = None,
) -> tuple[SFTManifest, WrittenRecord]:
    """Run bounded QLoRA SFT and preserve immutable success or failure evidence."""
    repository = collect_repository_identity(require_clean=True)
    effective_steps = config.max_steps if max_steps is None else max_steps
    run_config_hash = resolved_sft_run_sha256(config, max_steps=max_steps)
    run_directory = safe_run_directory(config.output_root, run_id)
    created = utc_now_text()
    dataset: SFTDataset | None = None
    active_stack: FrameworkStack | None = stack
    environment = None
    inspection = None
    memory = CudaMemory(None, None)
    adapter_path: PurePosixPath | None = None
    adapter_hash: str | None = None
    optimizer_steps = 0
    final_loss: float | None = None
    failure = None
    status = RunStatus.FAILED
    stage = "dataset"
    try:
        dataset = build_sft_dataset(config)
        stage = "dependencies"
        active_stack = active_stack or load_framework_stack()
        environment = runtime_environment(active_stack)
        set_reproducible_seed(active_stack, config.seed)
        reset_cuda_memory(active_stack)
        stage = "model_load_and_peft"
        prepared = load_and_prepare_gemma4(
            config.model,
            config.lora,
            gradient_checkpointing=config.gradient_checkpointing,
            stack=active_stack,
        )
        processor = prepared.components.processor
        vocabulary_before = tokenizer_vocabulary_size(processor)
        template_hash = chat_template_sha256(processor)
        inspection = ModelInspection(
            chat_template_sha256=template_hash,
            vocabulary_size_before=vocabulary_before,
            vocabulary_size_after=vocabulary_before,
            compute_dtype=prepared.components.compute_dtype_name,
            parameters=prepared.inspection,
        )
        stage = "trainer_setup"
        rows = conversations_for_framework(dataset)
        framework_dataset = active_stack.datasets.Dataset.from_list(rows)
        collator = Gemma4CompletionCollator(
            processor,
            max_length=config.max_length,
        )
        trainer_output = run_framework_sft(
            stack=active_stack,
            model=prepared.model,
            processor=processor,
            dataset=framework_dataset,
            collator=collator,
            config=config,
            max_steps=effective_steps,
            trainer_output_directory=run_directory / "trainer",
        )
        optimizer_steps = cast(int, trainer_output["optimizer_steps"])
        final_loss = cast(float | None, trainer_output["training_loss"])
        if optimizer_steps <= 0:
            raise RuntimeError("SFT trainer completed without an optimizer step")
        if tokenizer_vocabulary_size(processor) != vocabulary_before:
            raise RuntimeError("tokenizer vocabulary changed during SFT")
        stage = "adapter_save"
        adapter_directory = run_directory / "adapter"
        prepared.model.save_pretrained(
            str(adapter_directory),
            safe_serialization=True,
        )
        adapter_hash = hash_directory(adapter_directory)
        adapter_path = PurePosixPath(adapter_directory.as_posix())
        memory = cuda_memory(active_stack)
        status = RunStatus.COMPLETED
    except Exception as error:
        if active_stack is not None:
            memory = cuda_memory(active_stack)
        failure = FailureRecord(
            stage=stage,
            error_type=type(error).__name__,
            message=str(error),
        )

    source_record_ids = (
        ()
        if dataset is None
        else tuple(item.record_id for item in dataset.conversations)
    )
    protected_group_ids = (
        ()
        if dataset is None
        else tuple(
            sorted(
                {
                    group
                    for conversation in dataset.conversations
                    for group in conversation.protected_group_ids
                }
            )
        )
    )
    manifest = SFTManifest(
        schema_version=config.schema_version,
        artifact_kind="sft_training",
        run_id=run_id,
        created_at_utc=created,
        completed_at_utc=utc_now_text(),
        status=status,
        smoke_only=True,
        research_result=False,
        final_test_records_used=False,
        model=config.model.descriptor,
        model_config_sha256=config.model.config_sha256,
        training_config_sha256=run_config_hash,
        repository=repository,
        data_custody=explicit_train_data_custody(
            train_artifact_path=config.train_artifact_path,
            train_artifact_sha256=config.expected_train_artifact_sha256,
            train_records_sha256=config.expected_records_sha256,
            operational_projection_id=config.expected_operational_projection_id,
            operational_projection_records_sha256=(
                config.expected_operational_projection_records_sha256
            ),
            evaluator_contract_id=config.expected_evaluator_contract_id,
            evaluator_contract_records_sha256=(
                config.expected_evaluator_contract_records_sha256
            ),
        ),
        environment=environment,
        inspection=inspection,
        memory=memory,
        dataset_id=(
            config.expected_dataset_id if dataset is None else dataset.dataset_id
        ),
        dataset_version=(
            config.expected_dataset_version
            if dataset is None
            else dataset.dataset_version
        ),
        source_records_sha256=(
            config.expected_records_sha256
            if dataset is None
            else dataset.source_records_sha256
        ),
        training_dataset_sha256=(
            None if dataset is None else dataset.training_dataset_sha256
        ),
        compiler_config_sha256=config.expected_compiler_config_sha256,
        source_record_ids=source_record_ids,
        protected_group_ids=protected_group_ids,
        training_seed=config.seed,
        configured_max_steps=effective_steps,
        completed_optimizer_steps=optimizer_steps,
        max_length=config.max_length,
        per_device_train_batch_size=config.per_device_train_batch_size,
        gradient_accumulation_steps=config.gradient_accumulation_steps,
        learning_rate=config.learning_rate,
        lora_rank=config.lora.rank,
        lora_alpha=config.lora.alpha,
        lora_dropout=config.lora.dropout,
        adapter_path=adapter_path,
        adapter_sha256=adapter_hash,
        final_training_loss=final_loss,
        failure=failure,
    )
    written = write_manifest(run_directory / "manifest.json", manifest)
    return manifest, written


def run_framework_sft(
    *,
    stack: FrameworkStack,
    model: Any,
    processor: Any,
    dataset: Any,
    collator: Gemma4CompletionCollator,
    config: SFTTrainingConfig,
    max_steps: int,
    trainer_output_directory: Path,
) -> dict[str, int | float | None]:
    """Invoke the pinned TRL trainer behind one narrow testable function."""
    compute_dtype = (
        stack.torch.bfloat16
        if stack.torch.cuda.is_bf16_supported()
        else stack.torch.float16
    )
    arguments = stack.trl.SFTConfig(
        output_dir=str(trainer_output_directory),
        max_length=config.max_length,
        max_steps=max_steps,
        per_device_train_batch_size=config.per_device_train_batch_size,
        gradient_accumulation_steps=config.gradient_accumulation_steps,
        gradient_checkpointing=config.gradient_checkpointing,
        optim=config.optimizer,
        learning_rate=config.learning_rate,
        max_grad_norm=config.max_grad_norm,
        logging_steps=config.logging_steps,
        save_strategy="no",
        eval_strategy="no",
        report_to="none",
        lr_scheduler_type="constant",
        bf16=compute_dtype == stack.torch.bfloat16,
        fp16=compute_dtype == stack.torch.float16,
        seed=config.seed,
        data_seed=config.seed,
        full_determinism=config.deterministic_algorithms,
        do_train=True,
        use_cache=False,
        push_to_hub=False,
        save_only_model=True,
        remove_unused_columns=False,
        dataset_kwargs={"skip_prepare_dataset": True},
        completion_only_loss=True,
        shuffle_dataset=False,
        dataloader_num_workers=0,
    )
    trainer = stack.trl.SFTTrainer(
        model=model,
        args=arguments,
        train_dataset=dataset,
        processing_class=processor,
        data_collator=collator,
    )
    result = trainer.train()
    training_loss = getattr(result, "training_loss", None)
    return {
        "optimizer_steps": int(trainer.state.global_step),
        "training_loss": (None if training_loss is None else float(training_loss)),
    }
