"""Bounded fixed-reference ordinary DPO from the frozen Issue 013 adapter."""

from __future__ import annotations

from collections.abc import Mapping
from math import isfinite
from pathlib import Path, PurePosixPath
from typing import Any

from cvf_iotql.models import chat_template_sha256, tokenizer_vocabulary_size
from cvf_iotql.training.dpo_artifacts import (
    ReferenceLogProbabilityArtifact,
    audit_tokenized_preference_rows,
    load_reference_logps_artifact,
    reference_logps_from_rows,
    require_prepared_tokens_match,
    require_truncation_audit,
    tokenize_rendered_preference_rows,
    truncation_audit_payload,
    write_reference_logps_artifact,
)
from cvf_iotql.training.dpo_config import (
    DPOTrainingConfig,
    resolved_dpo_run_sha256,
)
from cvf_iotql.training.dpo_runtime import (
    adapter_tensor_sha256,
    inspect_fixed_reference_adapters,
    load_and_prepare_dpo_gemma4,
    reattach_reloaded_reference_logps,
    synchronize_reference_adapter_storage,
)
from cvf_iotql.training.frozen import validate_frozen_sft_checkpoint_artifacts
from cvf_iotql.training.manifests import (
    DPOManifest,
    FailureRecord,
    ModelInspection,
    RepositoryIdentity,
    RunStatus,
    WrittenRecord,
    collect_repository_identity,
    explicit_train_data_custody,
    hash_directory,
    safe_run_directory,
    utc_now_text,
    write_canonical_record,
    write_manifest,
)
from cvf_iotql.training.models import PreferenceDataset, RenderedPreferenceDataset
from cvf_iotql.training.preference_datasets import (
    build_preference_dataset,
    render_preference_dataset,
    rendered_preference_pairs_for_framework,
)
from cvf_iotql.training.runtime import (
    CudaMemory,
    FrameworkStack,
    cuda_memory,
    load_framework_stack,
    reset_cuda_memory,
    runtime_environment,
    set_reproducible_seed,
)


def run_dpo_smoke(
    config: DPOTrainingConfig,
    *,
    run_id: str,
    max_steps: int | None = None,
    stack: FrameworkStack | None = None,
) -> tuple[DPOManifest, WrittenRecord]:
    """Run bounded standard DPO and preserve immutable success/failure evidence."""
    repository = collect_repository_identity(require_clean=True)
    effective_steps = config.max_steps if max_steps is None else max_steps
    run_config_hash = resolved_dpo_run_sha256(config, max_steps=max_steps)
    run_directory = safe_run_directory(config.output_root, run_id)
    created = utc_now_text()
    dataset: PreferenceDataset | None = None
    rendered_dataset: RenderedPreferenceDataset | None = None
    active_stack: FrameworkStack | None = stack
    environment = None
    inspection = None
    memory = CudaMemory(None, None)
    optimizer_steps = 0
    final_loss: float | None = None
    reference_before: str | None = None
    reference_after: str | None = None
    fixed_reference_unchanged = False
    reference_logps: WrittenRecord | None = None
    reference_logps_reloaded = False
    truncation_record: WrittenRecord | None = None
    truncation_passed = False
    diagnostics_record: WrittenRecord | None = None
    adapter_path: PurePosixPath | None = None
    adapter_hash: str | None = None
    failure = None
    status = RunStatus.FAILED
    stage = "dataset"
    try:
        dataset = build_preference_dataset(config)
        stage = "frozen_sft_artifacts"
        validate_frozen_sft_checkpoint_artifacts(config.frozen_sft_checkpoint)
        stage = "dependencies"
        active_stack = active_stack or load_framework_stack()
        environment = runtime_environment(active_stack)
        set_reproducible_seed(active_stack, config.seed)
        reset_cuda_memory(active_stack)
        stage = "model_load_and_sft_adapter"
        prepared = load_and_prepare_dpo_gemma4(config, stack=active_stack)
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
        stage = "render_and_truncation_audit"
        rendered_dataset = render_preference_dataset(
            dataset,
            processor=processor,
            expected_framework_dataset_sha256=(
                config.expected_framework_dataset_sha256
            ),
        )
        framework_rows = rendered_preference_pairs_for_framework(rendered_dataset)
        audited_token_rows, prefix_violations = tokenize_rendered_preference_rows(
            framework_rows,
            processor=processor,
        )
        expected_record_ids = tuple(pair.record_id for pair in dataset.pairs)
        audit = audit_tokenized_preference_rows(
            audited_token_rows,
            expected_record_ids=expected_record_ids,
            max_length=config.max_length,
            additional_violations=prefix_violations,
        )
        truncation_record = write_canonical_record(
            run_directory / "truncation-audit.json",
            truncation_audit_payload(audit),
        )
        truncation_passed = audit.passed
        require_truncation_audit(audit)
        stage = "framework_dataset_materialization"
        in_memory_dataset = active_stack.datasets.Dataset.from_list(framework_rows)
        materialized_path = run_directory / "trainer" / "input-dataset"
        in_memory_dataset.save_to_disk(str(materialized_path))
        framework_dataset = active_stack.datasets.load_from_disk(str(materialized_path))
        stage = "trainer_setup"
        trainer = create_dpo_trainer(
            stack=active_stack,
            model=prepared.model,
            processor=processor,
            dataset=framework_dataset,
            config=config,
            max_steps=effective_steps,
            trainer_output_directory=run_directory / "trainer",
        )
        require_prepared_tokens_match(
            trainer.train_dataset,
            expected_rows=audited_token_rows,
        )
        stage = "reference_storage_alignment"
        synchronize_reference_adapter_storage(
            prepared.model,
            train_adapter_name=config.train_adapter_name,
            reference_adapter_name=config.reference_adapter_name,
            torch=active_stack.torch,
        )
        reference_inspection = inspect_fixed_reference_adapters(
            prepared.model,
            train_adapter_name=config.train_adapter_name,
            reference_adapter_name=config.reference_adapter_name,
            torch=active_stack.torch,
        )
        reference_before = reference_inspection.reference_tensor_sha256
        stage = "reference_logps_precompute"
        trainer.train_dataset = precompute_fixed_reference_logps(
            trainer,
            batch_size=config.per_device_train_batch_size,
        )
        require_prepared_tokens_match(
            trainer.train_dataset,
            expected_rows=audited_token_rows,
        )
        stage = "reference_logps_write_reload"
        values = reference_logps_from_rows(
            trainer.train_dataset,
            expected_record_ids=expected_record_ids,
        )
        reference_artifact = ReferenceLogProbabilityArtifact(
            schema_version=1,
            artifact_kind="dpo_reference_logps",
            created_at_utc=utc_now_text(),
            reference_policy_id=config.reference_policy_id,
            reference_storage_policy_id=config.reference_storage_policy_id,
            training_config_sha256=run_config_hash,
            preference_dataset_sha256=dataset.preference_dataset_sha256,
            framework_dataset_sha256=rendered_dataset.framework_dataset_sha256,
            prompt_rendering_policy_id=config.prompt_rendering_policy_id,
            dataset_materialization_policy_id=(
                config.dataset_materialization_policy_id
            ),
            frozen_checkpoint_id=config.frozen_sft_checkpoint.checkpoint_id,
            frozen_checkpoint_config_sha256=(
                config.frozen_sft_checkpoint.config_sha256
            ),
            frozen_sft_adapter_sha256=config.expected_sft_adapter_sha256,
            reference_adapter_tensor_sha256=reference_before,
            chat_template_sha256=template_hash,
            values=values,
            final_test_records_used=False,
            hidden_labels_available_to_model=False,
        )
        reference_logps = write_reference_logps_artifact(
            run_directory / "reference-logps.json", reference_artifact
        )
        reloaded = load_reference_logps_artifact(reference_logps.path)
        if reloaded != reference_artifact:
            raise RuntimeError("reference logps changed during strict disk reload")
        trainer.train_dataset = reattach_reloaded_reference_logps(
            trainer.train_dataset, reloaded
        )
        reference_logps_reloaded = True
        stage = "optimization"
        result = trainer.train()
        optimizer_steps = int(trainer.state.global_step)
        training_loss = getattr(result, "training_loss", None)
        if training_loss is None or not isfinite(float(training_loss)):
            raise RuntimeError("DPO trainer returned no finite training loss")
        final_loss = float(training_loss)
        if optimizer_steps <= 0:
            raise RuntimeError("DPO trainer completed without an optimizer step")
        stage = "fixed_reference_postcheck"
        reference_after = adapter_tensor_sha256(
            prepared.model,
            adapter_name=config.reference_adapter_name,
            torch=active_stack.torch,
        )
        fixed_reference_unchanged = reference_after == reference_before
        if not fixed_reference_unchanged:
            raise RuntimeError("fixed reference adapter changed during DPO")
        if tokenizer_vocabulary_size(processor) != vocabulary_before:
            raise RuntimeError("tokenizer vocabulary changed during DPO")
        stage = "diagnostics"
        diagnostics = _diagnostics_payload(
            config=config,
            run_id=run_id,
            optimizer_steps=optimizer_steps,
            final_loss=final_loss,
            log_history=trainer.state.log_history,
            reference_unchanged=fixed_reference_unchanged,
        )
        diagnostics_record = write_canonical_record(
            run_directory / "training-diagnostics.json", diagnostics
        )
        stage = "adapter_save"
        adapter_directory = run_directory / "adapter"
        prepared.model.save_pretrained(
            str(adapter_directory),
            safe_serialization=True,
            selected_adapters=[config.train_adapter_name],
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

    manifest = _dpo_manifest(
        config=config,
        run_id=run_id,
        created=created,
        status=status,
        run_config_hash=run_config_hash,
        dataset=dataset,
        rendered_dataset=rendered_dataset,
        environment=environment,
        inspection=inspection,
        memory=memory,
        effective_steps=effective_steps,
        optimizer_steps=optimizer_steps,
        final_loss=final_loss,
        reference_before=reference_before,
        reference_after=reference_after,
        fixed_reference_unchanged=fixed_reference_unchanged,
        reference_logps=reference_logps,
        reference_logps_reloaded=reference_logps_reloaded,
        truncation_record=truncation_record,
        truncation_passed=truncation_passed,
        diagnostics_record=diagnostics_record,
        adapter_path=adapter_path,
        adapter_hash=adapter_hash,
        failure=failure,
        repository=repository,
    )
    written = write_manifest(run_directory / "manifest.json", manifest)
    return manifest, written


def create_dpo_trainer(
    *,
    stack: FrameworkStack,
    model: Any,
    processor: Any,
    dataset: Any,
    config: DPOTrainingConfig,
    max_steps: int,
    trainer_output_directory: Path,
) -> Any:
    """Create pinned TRL DPOTrainer with reference computation deliberately deferred."""
    compute_dtype = (
        stack.torch.bfloat16
        if stack.torch.cuda.is_bf16_supported()
        else stack.torch.float16
    )
    arguments = stack.trl.DPOConfig(
        output_dir=str(trainer_output_directory),
        max_length=config.max_length,
        truncation_mode="keep_start",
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
        dataloader_num_workers=0,
        train_sampling_strategy="sequential",
        loss_type=[config.loss_type],
        beta=config.beta,
        precompute_ref_log_probs=False,
        precompute_ref_batch_size=config.per_device_train_batch_size,
        padding_free=config.padding_free,
        activation_offloading=config.activation_offload,
        sync_ref_model=False,
        disable_dropout=True,
    )
    return stack.trl.DPOTrainer(
        model=model,
        ref_model=None,
        args=arguments,
        train_dataset=dataset,
        processing_class=processor,
    )


def precompute_fixed_reference_logps(trainer: Any, *, batch_size: int) -> Any:
    """Precompute only after exact reference storage and token audits pass."""
    if batch_size <= 0:
        raise ValueError("reference precompute batch size must be positive")
    method = getattr(trainer, "_precompute_ref_logps", None)
    if not callable(method):
        raise RuntimeError("pinned DPOTrainer reference-precompute method is missing")
    prepared = method(trainer.train_dataset, "train", batch_size)
    trainer.precompute_ref_logps = True
    trainer.args.precompute_ref_log_probs = True
    return prepared


def _dpo_manifest(
    *,
    config: DPOTrainingConfig,
    run_id: str,
    created: str,
    status: RunStatus,
    run_config_hash: str,
    dataset: PreferenceDataset | None,
    rendered_dataset: RenderedPreferenceDataset | None,
    environment: Any,
    inspection: ModelInspection | None,
    memory: CudaMemory,
    effective_steps: int,
    optimizer_steps: int,
    final_loss: float | None,
    reference_before: str | None,
    reference_after: str | None,
    fixed_reference_unchanged: bool,
    reference_logps: WrittenRecord | None,
    reference_logps_reloaded: bool,
    truncation_record: WrittenRecord | None,
    truncation_passed: bool,
    diagnostics_record: WrittenRecord | None,
    adapter_path: PurePosixPath | None,
    adapter_hash: str | None,
    failure: FailureRecord | None,
    repository: RepositoryIdentity,
) -> DPOManifest:
    pairs = () if dataset is None else dataset.pairs
    checkpoint = config.frozen_sft_checkpoint
    return DPOManifest(
        schema_version=config.schema_version,
        artifact_kind="dpo_training",
        run_id=run_id,
        created_at_utc=created,
        completed_at_utc=utc_now_text(),
        status=status,
        smoke_only=True,
        research_result=False,
        final_test_records_used=False,
        hidden_labels_available_to_model=False,
        model=config.model.descriptor,
        model_config_sha256=config.model.config_sha256,
        profile_config_sha256=config.config_sha256,
        resolved_training_config_sha256=run_config_hash,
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
        dataset_id=config.expected_dataset_id
        if dataset is None
        else dataset.dataset_id,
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
        preference_dataset_sha256=(
            None if dataset is None else dataset.preference_dataset_sha256
        ),
        framework_dataset_sha256=(
            None
            if rendered_dataset is None
            else rendered_dataset.framework_dataset_sha256
        ),
        compiler_config_sha256=config.expected_compiler_config_sha256,
        native_evidence_report_id=config.expected_native_evidence_report_id,
        native_evidence_report_sha256=config.expected_native_evidence_sha256,
        source_record_ids=tuple(pair.record_id for pair in pairs),
        source_feedback_episode_ids=tuple(
            sorted({pair.source_feedback_episode_id for pair in pairs})
        ),
        source_scenario_families=tuple(
            sorted({pair.source_scenario_family for pair in pairs})
        ),
        mutation_codes=tuple(sorted({pair.mutation_code for pair in pairs})),
        protected_group_ids=tuple(
            sorted({group for pair in pairs for group in pair.protected_group_ids})
        ),
        pair_types=tuple(sorted({pair.pair_type.value for pair in pairs})),
        selected_preference_count=len(pairs),
        selected_preservation_count=(
            0 if dataset is None else dataset.selected_preservation_count
        ),
        selected_transfer_count=(
            0 if dataset is None else dataset.selected_transfer_count
        ),
        prompt_rendering_policy_id=config.prompt_rendering_policy_id,
        dataset_materialization_policy_id=(config.dataset_materialization_policy_id),
        frozen_checkpoint_id=checkpoint.checkpoint_id,
        frozen_checkpoint_config_sha256=checkpoint.config_sha256,
        frozen_sft_adapter_path=PurePosixPath(checkpoint.adapter_path.as_posix()),
        frozen_sft_adapter_sha256=checkpoint.adapter_sha256,
        reference_policy_id=config.reference_policy_id,
        reference_storage_policy_id=config.reference_storage_policy_id,
        train_adapter_name=config.train_adapter_name,
        reference_adapter_name=config.reference_adapter_name,
        reference_adapter_tensor_sha256_before=reference_before,
        reference_adapter_tensor_sha256_after=reference_after,
        fixed_reference_unchanged=fixed_reference_unchanged,
        reference_logps_path=_record_path(reference_logps),
        reference_logps_sha256=_record_hash(reference_logps),
        reference_logps_reloaded=reference_logps_reloaded,
        truncation_audit_path=_record_path(truncation_record),
        truncation_audit_sha256=_record_hash(truncation_record),
        truncation_audit_passed=truncation_passed,
        diagnostics_path=_record_path(diagnostics_record),
        diagnostics_sha256=_record_hash(diagnostics_record),
        training_seed=config.seed,
        configured_max_steps=effective_steps,
        completed_optimizer_steps=optimizer_steps,
        max_length=config.max_length,
        per_device_train_batch_size=config.per_device_train_batch_size,
        gradient_accumulation_steps=config.gradient_accumulation_steps,
        learning_rate=config.learning_rate,
        loss_type=config.loss_type,
        beta=config.beta,
        adapter_path=adapter_path,
        adapter_sha256=adapter_hash,
        final_training_loss=final_loss,
        performance_benchmark=False,
        failure=failure,
    )


def _diagnostics_payload(
    *,
    config: DPOTrainingConfig,
    run_id: str,
    optimizer_steps: int,
    final_loss: float,
    log_history: list[Mapping[str, object]],
    reference_unchanged: bool,
) -> dict[str, object]:
    excluded_timing_keys: set[str] = set()
    cleaned: list[dict[str, object]] = []
    for record in log_history:
        item: dict[str, object] = {}
        for key, value in record.items():
            if key in {
                "train_runtime",
                "train_samples_per_second",
                "train_steps_per_second",
            }:
                excluded_timing_keys.add(key)
                continue
            if value is None or isinstance(value, (str, bool, int)):
                item[key] = value
            elif isinstance(value, float):
                if not isfinite(value):
                    raise RuntimeError(f"non-finite DPO diagnostic: {key}")
                item[key] = value
        if item:
            cleaned.append(item)
    if not isfinite(final_loss):
        raise RuntimeError("final DPO loss is non-finite")
    return {
        "schema_version": 1,
        "artifact_kind": "dpo_training_diagnostics",
        "created_at_utc": utc_now_text(),
        "run_id": run_id,
        "training_config_sha256": config.config_sha256,
        "training_seed": config.seed,
        "optimizer_steps": optimizer_steps,
        "final_training_loss": final_loss,
        "log_history": cleaned,
        "fixed_reference_unchanged": reference_unchanged,
        "excluded_timing_fields": sorted(excluded_timing_keys),
        "performance_benchmark": False,
        "research_result": False,
    }


def _record_path(record: WrittenRecord | None) -> PurePosixPath | None:
    return None if record is None else PurePosixPath(record.path.as_posix())


def _record_hash(record: WrittenRecord | None) -> str | None:
    return None if record is None else record.sha256
