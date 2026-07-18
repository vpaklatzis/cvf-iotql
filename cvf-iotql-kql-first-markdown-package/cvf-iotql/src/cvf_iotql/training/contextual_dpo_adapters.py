"""Raw-first reload verification for a contextual-preservation adapter."""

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
from cvf_iotql.training.contextual_dpo_config import ContextualDPOTrainingConfig
from cvf_iotql.training.contextual_preference_datasets import (
    build_contextual_preference_dataset,
)
from cvf_iotql.training.manifests import (
    WrittenRecord,
    hash_directory,
    hash_python_source_tree,
    safe_run_directory,
    utc_now_text,
    write_canonical_record,
)
from cvf_iotql.training.models import (
    ContextualPreferencePair,
    PreferencePairType,
    TrainingRole,
)


def verify_contextual_dpo_adapter(
    config: ContextualDPOTrainingConfig,
    *,
    adapter_path: Path,
    run_id: str,
    provider: ModelProvider | None = None,
    output_root: Path = Path("experiments/outputs/verification"),
) -> AdapterVerificationOutcome:
    """Reload one contextual adapter and preserve one raw generation before parse."""
    if not config.contextual_enabled:
        raise ValueError(
            "contextual adapter verification requires contextual_enabled=true"
        )
    code_hash = hash_python_source_tree()
    if code_hash != config.expected_code_sha256:
        raise ValueError(
            "Python source tree hash differs from contextual profile: "
            f"observed={code_hash}"
        )
    adapter_hash = hash_directory(adapter_path)
    dataset = build_contextual_preference_dataset(config)
    source = next(
        pair
        for pair in dataset.pairs
        if pair.pair_type is PreferencePairType.NON_APPLICABLE_PRESERVATION
    )
    system, user = source.prompt
    if system.role is not TrainingRole.SYSTEM or user.role is not TrainingRole.USER:
        raise ValueError("contextual source prompt roles are invalid")
    baseline_policy = load_baseline_config()
    if (
        baseline_policy.candidate_count,
        baseline_policy.provider_retry_count,
        baseline_policy.syntax_repair_attempts,
    ) != (1, 0, 0):
        raise ValueError(
            "contextual verification requires the frozen sole-candidate budget"
        )
    request = GenerationRequest(
        request_id=(
            f"{run_id}:contextual-dpo-adapter-verification:{source.record_id}:c0:r0"
        ),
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
    raw_written: WrittenRecord | None = None
    processor_identity: Gemma4ProcessorIdentity | None = None
    try:
        active_provider = provider or Gemma4Provider.load(
            config.ordinary_dpo_config.model,
            adapter_path=adapter_path,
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
                source=source,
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
            source=source,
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
            source=source,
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
    config: ContextualDPOTrainingConfig,
    run_id: str,
    adapter_path: Path,
    adapter_hash: str,
    source: ContextualPreferencePair,
    dataset_hash: str,
    request: GenerationRequest,
    result: GenerationResult,
    processor_identity: Gemma4ProcessorIdentity,
) -> Mapping[str, object]:
    response_text = result.raw_response_text
    return {
        "schema_version": 1,
        "artifact_kind": "contextual_dpo_adapter_raw_model_output",
        "recorded_at_utc": utc_now_text(),
        "run_id": run_id,
        "adapter_path": adapter_path.as_posix(),
        "adapter_sha256": adapter_hash,
        "model": _descriptor_payload(config),
        "model_config_sha256": config.ordinary_dpo_config.model.config_sha256,
        "contextual_profile_config_sha256": config.config_sha256,
        "code_sha256": config.expected_code_sha256,
        "ordinary_profile_config_sha256": (config.ordinary_dpo_config.config_sha256),
        "processor_identity": _processor_identity_payload(processor_identity),
        "contextual_preference_dataset_sha256": dataset_hash,
        "ordinary_baseline_preference_dataset_sha256": (
            config.expected_ordinary_dataset_sha256
        ),
        "objective_id": config.objective_id,
        "source_record_id": source.record_id,
        "source_feedback_episode_id": source.source_feedback_episode_id,
        "source_mutation_code": source.mutation_code,
        "source_split": DatasetSplit.TRAIN.value,
        "pair_type": source.pair_type.value,
        "context_role": source.context_role.value,
        "context_case_id": source.context_case_id,
        "context_sha256": source.context_sha256,
        "pair_orientation": source.orientation.value,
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
    config: ContextualDPOTrainingConfig,
    run_id: str,
    adapter_path: Path,
    adapter_hash: str,
    source: ContextualPreferencePair,
    dataset_hash: str,
    status: AdapterVerificationStatus,
    raw_output: WrittenRecord | None,
    parse_error: str | None,
    query_sha256: str | None,
    processor_identity: Gemma4ProcessorIdentity | None,
) -> Mapping[str, object]:
    return {
        "schema_version": 1,
        "artifact_kind": "contextual_dpo_adapter_verification",
        "recorded_at_utc": utc_now_text(),
        "run_id": run_id,
        "status": status.value,
        "adapter_path": adapter_path.as_posix(),
        "adapter_sha256": adapter_hash,
        "model": _descriptor_payload(config),
        "model_config_sha256": config.ordinary_dpo_config.model.config_sha256,
        "contextual_profile_config_sha256": config.config_sha256,
        "code_sha256": config.expected_code_sha256,
        "ordinary_profile_config_sha256": (config.ordinary_dpo_config.config_sha256),
        "processor_identity": (
            None
            if processor_identity is None
            else _processor_identity_payload(processor_identity)
        ),
        "contextual_preference_dataset_sha256": dataset_hash,
        "ordinary_baseline_preference_dataset_sha256": (
            config.expected_ordinary_dataset_sha256
        ),
        "objective_id": config.objective_id,
        "source_record_id": source.record_id,
        "source_feedback_episode_id": source.source_feedback_episode_id,
        "source_mutation_code": source.mutation_code,
        "source_split": DatasetSplit.TRAIN.value,
        "pair_type": source.pair_type.value,
        "context_role": source.context_role.value,
        "context_case_id": source.context_case_id,
        "context_sha256": source.context_sha256,
        "pair_orientation": source.orientation.value,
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
        raise ValueError("contextual adapter provider must expose processor_identity()")
    identity = identity_method()
    if not isinstance(identity, Gemma4ProcessorIdentity):
        raise ValueError(
            "contextual adapter provider returned an invalid processor identity"
        )
    return identity


def _processor_identity_payload(
    identity: Gemma4ProcessorIdentity,
) -> Mapping[str, object]:
    return {
        "chat_template_sha256": identity.chat_template_sha256,
        "vocabulary_size": identity.vocabulary_size,
    }


def _descriptor_payload(
    config: ContextualDPOTrainingConfig,
) -> Mapping[str, object]:
    descriptor = config.ordinary_dpo_config.model.descriptor
    return {
        "provider_id": descriptor.provider_id,
        "model_id": descriptor.model_id,
        "model_revision": descriptor.model_revision,
        "tokenizer_id": descriptor.tokenizer_id,
        "tokenizer_revision": descriptor.tokenizer_revision,
        "context_window_tokens": descriptor.context_window_tokens,
        "thinking_enabled": descriptor.thinking_enabled,
    }
