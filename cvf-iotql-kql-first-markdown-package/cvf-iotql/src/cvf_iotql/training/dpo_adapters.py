"""Raw-first reload verification for an ordinary-DPO adapter."""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from pathlib import Path

from cvf_iotql.backends.kql.validation import validate_kql
from cvf_iotql.baselines import load_baseline_config
from cvf_iotql.compiler import DatasetSplit
from cvf_iotql.models import (
    ChatMessage,
    ChatRole,
    Gemma4ProcessorIdentity,
    Gemma4Provider,
    GenerationRequest,
    GenerationResult,
    ModelProvider,
    parse_structured_output,
)
from cvf_iotql.training.adapters import (
    AdapterVerificationOutcome,
    AdapterVerificationStatus,
)
from cvf_iotql.training.dpo_config import DPOTrainingConfig
from cvf_iotql.training.manifests import (
    WrittenRecord,
    hash_directory,
    safe_run_directory,
    utc_now_text,
    write_canonical_record,
)
from cvf_iotql.training.models import TrainingRole
from cvf_iotql.training.preference_datasets import build_preference_dataset


def verify_dpo_adapter(
    config: DPOTrainingConfig,
    *,
    adapter_path: Path,
    run_id: str,
    provider: ModelProvider | None = None,
    output_root: Path = Path("experiments/outputs/verification"),
) -> AdapterVerificationOutcome:
    """Reload DPO adapter, write one raw candidate, then parse and validate it."""
    adapter_hash = hash_directory(adapter_path)
    dataset = build_preference_dataset(config)
    source = dataset.pairs[0]
    system, user = source.prompt
    if system.role is not TrainingRole.SYSTEM or user.role is not TrainingRole.USER:
        raise ValueError("DPO source prompt roles are invalid")
    baseline_policy = load_baseline_config()
    if (
        baseline_policy.candidate_count,
        baseline_policy.provider_retry_count,
        baseline_policy.syntax_repair_attempts,
    ) != (1, 0, 0):
        raise ValueError("DPO verification requires the frozen sole-candidate budget")
    request = GenerationRequest(
        request_id=f"{run_id}:dpo-adapter-verification:{source.record_id}:c0:r0",
        messages=(
            ChatMessage(role=ChatRole.SYSTEM, content=system.content),
            ChatMessage(role=ChatRole.USER, content=user.content),
        ),
        response_schema_id=baseline_policy.response_schema_id,
        seed=baseline_policy.generation_seed,
        candidate_number=0,
        retry_number=0,
        decoding=baseline_policy.decoding,
    )
    run_directory = safe_run_directory(output_root, run_id)
    active_provider = provider
    raw_written: WrittenRecord | None = None
    processor_identity: Gemma4ProcessorIdentity | None = None
    try:
        active_provider = active_provider or Gemma4Provider.load(
            config.model, adapter_path=adapter_path
        )
        processor_identity = _provider_processor_identity(active_provider)
        result = active_provider.generate(request)
    except Exception as error:
        status = AdapterVerificationStatus.PROVIDER_ERROR
        verification = write_canonical_record(
            run_directory / "verification.json",
            _verification_payload(
                config=config,
                run_id=run_id,
                adapter_path=adapter_path,
                adapter_hash=adapter_hash,
                source_record_id=source.record_id,
                dataset_hash=dataset.preference_dataset_sha256,
                status=status,
                raw_output=None,
                parse_error=f"{type(error).__name__}: {error}",
                query_sha256=None,
                processor_identity=processor_identity,
            ),
        )
        return AdapterVerificationOutcome(
            status=status,
            run_id=run_id,
            adapter_sha256=adapter_hash,
            source_record_id=source.record_id,
            raw_output=None,
            verification=verification,
        )

    assert processor_identity is not None
    raw_written = write_canonical_record(
        run_directory / "raw-output.json",
        _raw_payload(
            config=config,
            run_id=run_id,
            adapter_path=adapter_path,
            adapter_hash=adapter_hash,
            source_record_id=source.record_id,
            source_mutation_code=source.mutation_code,
            dataset_hash=dataset.preference_dataset_sha256,
            request=request,
            result=result,
            processor_identity=processor_identity,
        ),
    )
    parse_error: str | None = None
    query_hash: str | None = None
    try:
        parsed = parse_structured_output(result.final_answer_text)
    except ValueError as error:
        status = AdapterVerificationStatus.PARSE_ERROR
        parse_error = f"{type(error).__name__}: {error}"
    else:
        if parsed.abstain:
            status = AdapterVerificationStatus.ABSTAINED
        else:
            assert parsed.revised_query is not None
            assert parsed.revised_query_sha256 is not None
            query_hash = parsed.revised_query_sha256
            static = validate_kql(parsed.revised_query)
            if static.valid:
                status = AdapterVerificationStatus.STATIC_VALID_NOT_EXECUTED
            else:
                status = AdapterVerificationStatus.STATIC_INVALID
                parse_error = "; ".join(
                    f"{issue.code}: {issue.message}" for issue in static.issues
                )
    verification = write_canonical_record(
        run_directory / "verification.json",
        _verification_payload(
            config=config,
            run_id=run_id,
            adapter_path=adapter_path,
            adapter_hash=adapter_hash,
            source_record_id=source.record_id,
            dataset_hash=dataset.preference_dataset_sha256,
            status=status,
            raw_output=raw_written,
            parse_error=parse_error,
            query_sha256=query_hash,
            processor_identity=processor_identity,
        ),
    )
    return AdapterVerificationOutcome(
        status=status,
        run_id=run_id,
        adapter_sha256=adapter_hash,
        source_record_id=source.record_id,
        raw_output=raw_written,
        verification=verification,
    )


def _raw_payload(
    *,
    config: DPOTrainingConfig,
    run_id: str,
    adapter_path: Path,
    adapter_hash: str,
    source_record_id: str,
    source_mutation_code: str,
    dataset_hash: str,
    request: GenerationRequest,
    result: GenerationResult,
    processor_identity: Gemma4ProcessorIdentity,
) -> Mapping[str, object]:
    response_text = result.raw_response_text
    return {
        "schema_version": 1,
        "artifact_kind": "dpo_adapter_raw_model_output",
        "recorded_at_utc": utc_now_text(),
        "run_id": run_id,
        "adapter_path": adapter_path.as_posix(),
        "adapter_sha256": adapter_hash,
        "model": _descriptor_payload(config),
        "model_config_sha256": config.model.config_sha256,
        "processor_identity": _processor_identity_payload(processor_identity),
        "preference_dataset_sha256": dataset_hash,
        "source_record_id": source_record_id,
        "source_mutation_code": source_mutation_code,
        "source_split": DatasetSplit.TRAIN.value,
        "pair_type": config.pair_type,
        "request": {
            "request_id": request.request_id,
            "messages": [
                {"role": item.role.value, "content": item.content}
                for item in request.messages
            ],
            "response_schema_id": request.response_schema_id,
            "seed": request.seed,
            "candidate_number": request.candidate_number,
            "retry_number": request.retry_number,
            "decoding": {
                "temperature": request.decoding.temperature,
                "top_p": request.decoding.top_p,
                "do_sample": request.decoding.do_sample,
                "max_output_tokens": request.decoding.max_output_tokens,
            },
        },
        "result": {
            "request_id": result.request_id,
            "provider_request_id": result.provider_request_id,
            "raw_response_text": response_text,
            "final_answer_text": result.final_answer_text,
            "thinking_text": result.thinking_text,
            "input_token_count": result.input_token_count,
            "output_token_count": result.output_token_count,
            "stop_reason": result.stop_reason,
            "peak_inference_memory_bytes": result.peak_inference_memory_bytes,
        },
        "raw_response_sha256": hashlib.sha256(
            str(response_text).encode("utf-8")
        ).hexdigest(),
        "candidate_count": 1,
        "provider_retry_count": 0,
        "syntax_repair_attempts": 0,
        "parsed": False,
        "executed": False,
        "final_test_records_used": False,
        "hidden_labels_available_to_model": False,
        "research_result": False,
        "performance_benchmark": False,
    }


def _verification_payload(
    *,
    config: DPOTrainingConfig,
    run_id: str,
    adapter_path: Path,
    adapter_hash: str,
    source_record_id: str,
    dataset_hash: str,
    status: AdapterVerificationStatus,
    raw_output: WrittenRecord | None,
    parse_error: str | None,
    query_sha256: str | None,
    processor_identity: Gemma4ProcessorIdentity | None,
) -> Mapping[str, object]:
    return {
        "schema_version": 1,
        "artifact_kind": "dpo_adapter_verification",
        "recorded_at_utc": utc_now_text(),
        "run_id": run_id,
        "status": status.value,
        "adapter_path": adapter_path.as_posix(),
        "adapter_sha256": adapter_hash,
        "model": _descriptor_payload(config),
        "model_config_sha256": config.model.config_sha256,
        "processor_identity": (
            None
            if processor_identity is None
            else _processor_identity_payload(processor_identity)
        ),
        "preference_dataset_sha256": dataset_hash,
        "source_record_id": source_record_id,
        "source_split": DatasetSplit.TRAIN.value,
        "pair_type": config.pair_type,
        "raw_output": (
            None
            if raw_output is None
            else {"path": raw_output.path.as_posix(), "sha256": raw_output.sha256}
        ),
        "parse_error": parse_error,
        "query_sha256": query_sha256,
        "native_execution_requested": False,
        "raw_recorded_before_parse": raw_output is not None,
        "raw_recorded_before_execution": raw_output is not None,
        "candidate_count": 1,
        "provider_retry_count": 0,
        "syntax_repair_attempts": 0,
        "final_test_records_used": False,
        "hidden_labels_available_to_model": False,
        "research_result": False,
        "performance_benchmark": False,
    }


def _provider_processor_identity(
    provider: ModelProvider,
) -> Gemma4ProcessorIdentity:
    identity_method = getattr(provider, "processor_identity", None)
    if not callable(identity_method):
        raise ValueError("DPO adapter provider must expose processor_identity()")
    identity = identity_method()
    if not isinstance(identity, Gemma4ProcessorIdentity):
        raise ValueError("DPO adapter provider returned an invalid processor identity")
    return identity


def _processor_identity_payload(
    identity: Gemma4ProcessorIdentity,
) -> Mapping[str, object]:
    return {
        "chat_template_sha256": identity.chat_template_sha256,
        "vocabulary_size": identity.vocabulary_size,
    }


def _descriptor_payload(config: DPOTrainingConfig) -> Mapping[str, object]:
    descriptor = config.model.descriptor
    return {
        "provider_id": descriptor.provider_id,
        "model_id": descriptor.model_id,
        "model_revision": descriptor.model_revision,
        "tokenizer_id": descriptor.tokenizer_id,
        "tokenizer_revision": descriptor.tokenizer_revision,
        "context_window_tokens": descriptor.context_window_tokens,
        "thinking_enabled": descriptor.thinking_enabled,
    }
