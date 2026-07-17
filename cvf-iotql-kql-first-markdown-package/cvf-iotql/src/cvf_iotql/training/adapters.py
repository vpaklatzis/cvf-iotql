"""Raw-first adapter reload and generation verification."""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from math import isfinite
from pathlib import Path
from typing import Protocol

from cvf_iotql.backends.kql.validation import validate_kql
from cvf_iotql.baselines import load_baseline_config
from cvf_iotql.baselines.models import (
    CandidateExecutionResult,
    NativeEvaluationContext,
)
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
from cvf_iotql.training.config import SFTTrainingConfig
from cvf_iotql.training.datasets import build_sft_dataset
from cvf_iotql.training.manifests import (
    WrittenRecord,
    hash_directory,
    safe_run_directory,
    utc_now_text,
    write_canonical_record,
)
from cvf_iotql.training.models import TrainingRole


class AdapterVerificationStatus(StrEnum):
    """Visible reload/generation/parser/native-execution dispositions."""

    PROVIDER_ERROR = "provider_error"
    PARSE_ERROR = "parse_error"
    ABSTAINED = "abstained"
    STATIC_INVALID = "static_invalid"
    STATIC_VALID_NOT_EXECUTED = "static_valid_not_executed"
    EXECUTION_ERROR = "execution_error"
    EXECUTED = "executed"


class CandidateEvaluatorProtocol(Protocol):
    """Structural protocol kept concrete-free to avoid a Kusto dependency."""

    def describe(self) -> NativeEvaluationContext:
        """Return the immutable causal execution context."""

    def execute(
        self, query: str, *, timeout_seconds: float
    ) -> CandidateExecutionResult:
        """Execute one candidate under an externally configured causal context."""


@dataclass(frozen=True, slots=True)
class AdapterVerificationOutcome:
    """One exact reload and generation disposition."""

    status: AdapterVerificationStatus
    run_id: str
    adapter_sha256: str
    source_record_id: str
    raw_output: WrittenRecord | None
    verification: WrittenRecord


def verify_adapter(
    config: SFTTrainingConfig,
    *,
    adapter_path: Path,
    run_id: str,
    provider: ModelProvider | None = None,
    evaluator: CandidateEvaluatorProtocol | None = None,
    execution_timeout_seconds: float = 30.0,
    output_root: Path = Path("experiments/outputs/verification"),
) -> AdapterVerificationOutcome:
    """Reload an adapter, record raw output, then parse and optionally execute."""
    if not isfinite(execution_timeout_seconds) or execution_timeout_seconds <= 0:
        raise ValueError("execution_timeout_seconds must be finite and positive")
    adapter_hash = hash_directory(adapter_path)
    dataset = build_sft_dataset(config)
    evaluation_context = None if evaluator is None else evaluator.describe()
    source = dataset.conversations[0]
    system, user, _ = source.messages
    if system.role is not TrainingRole.SYSTEM or user.role is not TrainingRole.USER:
        raise ValueError("SFT source conversation roles are invalid")
    baseline_policy = load_baseline_config()
    request = GenerationRequest(
        request_id=f"{run_id}:adapter-verification:{source.record_id}:c0:r0",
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
        payload = _verification_payload(
            config=config,
            run_id=run_id,
            adapter_path=adapter_path,
            adapter_hash=adapter_hash,
            source_record_id=source.record_id,
            dataset_hash=dataset.training_dataset_sha256,
            status=status,
            raw_output=None,
            parse_error=f"{type(error).__name__}: {error}",
            query_sha256=None,
            execution=None,
            evaluation_context=evaluation_context,
            execution_timeout_seconds=execution_timeout_seconds,
            processor_identity=processor_identity,
        )
        verification = write_canonical_record(
            run_directory / "verification.json", payload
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
    raw_payload = _raw_payload(
        config=config,
        run_id=run_id,
        adapter_path=adapter_path,
        adapter_hash=adapter_hash,
        source_record_id=source.record_id,
        dataset_hash=dataset.training_dataset_sha256,
        request=request,
        result=result,
        evaluation_context=evaluation_context,
        execution_timeout_seconds=execution_timeout_seconds,
        processor_identity=processor_identity,
    )
    raw_written = write_canonical_record(run_directory / "raw-output.json", raw_payload)
    parse_error: str | None = None
    query_hash: str | None = None
    execution: CandidateExecutionResult | None = None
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
            if not static.valid:
                status = AdapterVerificationStatus.STATIC_INVALID
                parse_error = "; ".join(
                    f"{issue.code}: {issue.message}" for issue in static.issues
                )
            elif evaluator is None:
                status = AdapterVerificationStatus.STATIC_VALID_NOT_EXECUTED
            else:
                execution = evaluator.execute(
                    parsed.revised_query,
                    timeout_seconds=execution_timeout_seconds,
                )
                status = (
                    AdapterVerificationStatus.EXECUTED
                    if execution.executed
                    else AdapterVerificationStatus.EXECUTION_ERROR
                )
    verification_payload = _verification_payload(
        config=config,
        run_id=run_id,
        adapter_path=adapter_path,
        adapter_hash=adapter_hash,
        source_record_id=source.record_id,
        dataset_hash=dataset.training_dataset_sha256,
        status=status,
        raw_output=raw_written,
        parse_error=parse_error,
        query_sha256=query_hash,
        execution=execution,
        evaluation_context=evaluation_context,
        execution_timeout_seconds=execution_timeout_seconds,
        processor_identity=processor_identity,
    )
    verification = write_canonical_record(
        run_directory / "verification.json", verification_payload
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
    config: SFTTrainingConfig,
    run_id: str,
    adapter_path: Path,
    adapter_hash: str,
    source_record_id: str,
    dataset_hash: str,
    request: GenerationRequest,
    result: GenerationResult,
    evaluation_context: NativeEvaluationContext | None,
    execution_timeout_seconds: float,
    processor_identity: Gemma4ProcessorIdentity,
) -> Mapping[str, object]:
    response_text = result.raw_response_text
    return {
        "schema_version": 1,
        "artifact_kind": "adapter_raw_model_output",
        "recorded_at_utc": utc_now_text(),
        "run_id": run_id,
        "adapter_path": adapter_path.as_posix(),
        "adapter_sha256": adapter_hash,
        "model": _descriptor_payload(config),
        "model_config_sha256": config.model.config_sha256,
        "processor_identity": _processor_identity_payload(processor_identity),
        "training_dataset_sha256": dataset_hash,
        "source_record_id": source_record_id,
        "source_split": DatasetSplit.TRAIN.value,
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
            "latency_seconds": result.latency_seconds,
            "peak_inference_memory_bytes": result.peak_inference_memory_bytes,
        },
        "raw_response_sha256": hashlib.sha256(
            str(response_text).encode("utf-8")
        ).hexdigest(),
        "planned_native_evaluation": _evaluation_context_payload(
            evaluation_context,
            execution_timeout_seconds=execution_timeout_seconds,
        ),
        "parsed": False,
        "executed": False,
    }


def _verification_payload(
    *,
    config: SFTTrainingConfig,
    run_id: str,
    adapter_path: Path,
    adapter_hash: str,
    source_record_id: str,
    dataset_hash: str,
    status: AdapterVerificationStatus,
    raw_output: WrittenRecord | None,
    parse_error: str | None,
    query_sha256: str | None,
    execution: CandidateExecutionResult | None,
    evaluation_context: NativeEvaluationContext | None,
    execution_timeout_seconds: float,
    processor_identity: Gemma4ProcessorIdentity | None,
) -> Mapping[str, object]:
    return {
        "schema_version": 1,
        "artifact_kind": "adapter_verification",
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
        "training_dataset_sha256": dataset_hash,
        "source_record_id": source_record_id,
        "source_split": DatasetSplit.TRAIN.value,
        "raw_output": (
            None
            if raw_output is None
            else {
                "path": raw_output.path.as_posix(),
                "sha256": raw_output.sha256,
            }
        ),
        "parse_error": parse_error,
        "query_sha256": query_sha256,
        "native_evaluation": _evaluation_context_payload(
            evaluation_context,
            execution_timeout_seconds=execution_timeout_seconds,
        ),
        "execution": (
            None
            if execution is None
            else {
                "query_sha256": execution.query_sha256,
                "static_valid": execution.static_valid,
                "executed": execution.executed,
                "backend_request_id": execution.backend_request_id,
                "error_code": execution.error_code,
                "error_message": execution.error_message,
            }
        ),
        "raw_recorded_before_parse": raw_output is not None,
        "raw_recorded_before_execution": raw_output is not None,
        "hidden_labels_available_to_model": False,
        "research_result": False,
    }


def _evaluation_context_payload(
    context: NativeEvaluationContext | None,
    *,
    execution_timeout_seconds: float,
) -> Mapping[str, object] | None:
    if context is None:
        return None
    return {
        "evaluator_id": context.evaluator_id,
        "evaluator_version": context.evaluator_version,
        "backend_id": context.backend_id,
        "database": context.database,
        "analysis_start_utc": context.analysis_start_utc,
        "analysis_end_utc": context.analysis_end_utc,
        "causal_time_policy_id": context.causal_time_policy_id,
        "execution_timeout_seconds": execution_timeout_seconds,
        "performance_benchmark": context.performance_benchmark,
        "hidden_labels_available_to_model": context.hidden_labels_available_to_model,
    }


def _provider_processor_identity(
    provider: ModelProvider,
) -> Gemma4ProcessorIdentity:
    identity_method = getattr(provider, "processor_identity", None)
    if not callable(identity_method):
        raise ValueError(
            "adapter verification provider must expose processor_identity()"
        )
    identity = identity_method()
    if not isinstance(identity, Gemma4ProcessorIdentity):
        raise ValueError("adapter provider returned an invalid processor identity")
    return identity


def _processor_identity_payload(
    identity: Gemma4ProcessorIdentity,
) -> Mapping[str, object]:
    return {
        "chat_template_sha256": identity.chat_template_sha256,
        "vocabulary_size": identity.vocabulary_size,
    }


def _descriptor_payload(config: SFTTrainingConfig) -> Mapping[str, object]:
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
