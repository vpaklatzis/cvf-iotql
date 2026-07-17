"""Strict canonical serialization for baseline raw artifacts and run records."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import fields, is_dataclass
from enum import Enum
from pathlib import PurePosixPath
from typing import cast

from cvf_iotql.baselines.models import (
    AttemptStatus,
    BaselineAttempt,
    BaselineMethod,
    BaselineRunRecord,
    CandidateExecutionResult,
    NativeEvaluationContext,
    RawGenerationArtifact,
    RawOutputReference,
)
from cvf_iotql.compiler import DatasetSplit
from cvf_iotql.models import (
    ChatMessage,
    ChatRole,
    DecodingConfig,
    GenerationRequest,
    GenerationResult,
    ModelDescriptor,
    StructuredModelOutput,
)
from cvf_iotql.retrieval import RetrievalTrace, retrieval_trace_from_payload


class BaselineSerializationError(ValueError):
    """Raised when a baseline machine record differs from its strict schema."""


def raw_artifact_to_payload(artifact: RawGenerationArtifact) -> dict[str, object]:
    """Return a JSON-compatible raw-output artifact payload."""
    payload = cast(dict[str, object], _machine_value(artifact))
    if artifact.schema_version == 1:
        del payload["retrieval"]
        del payload["native_evaluation"]
        del payload["dataset_id"]
        del payload["dataset_version"]
        del payload["dataset_records_sha256"]
    return payload


def baseline_run_to_payload(record: BaselineRunRecord) -> dict[str, object]:
    """Return a JSON-compatible baseline run payload."""
    payload = cast(dict[str, object], _machine_value(record))
    if record.schema_version == 1:
        del payload["retrieval"]
        del payload["native_evaluation"]
        del payload["dataset_records_sha256"]
    return payload


def raw_artifact_json_bytes(artifact: RawGenerationArtifact) -> bytes:
    """Serialize one raw-output artifact canonically with a trailing newline."""
    return _canonical_json_bytes(raw_artifact_to_payload(artifact)) + b"\n"


def baseline_run_json_bytes(record: BaselineRunRecord) -> bytes:
    """Serialize one run record canonically with a trailing newline."""
    return _canonical_json_bytes(baseline_run_to_payload(record)) + b"\n"


def raw_artifact_from_payload(value: object) -> RawGenerationArtifact:
    """Parse one strict raw-output artifact payload."""
    raw = _mapping(value, location="raw_artifact")
    schema_version = _integer(raw, "schema_version", location="raw_artifact")
    expected_keys = {
        "schema_version",
        "artifact_kind",
        "recorded_at_utc",
        "run_id",
        "method",
        "case_id",
        "source_record_id",
        "source_feedback_episode_id",
        "split",
        "protected_group_ids",
        "generation_policy_id",
        "generation_policy_version",
        "generation_config_sha256",
        "model",
        "request",
        "result",
        "raw_response_sha256",
    }
    if schema_version == 2:
        expected_keys.add("retrieval")
        expected_keys.add("native_evaluation")
        expected_keys.update(
            {"dataset_id", "dataset_version", "dataset_records_sha256"}
        )
    _keys(
        raw,
        expected_keys,
        location="raw_artifact",
    )
    try:
        return RawGenerationArtifact(
            schema_version=schema_version,
            artifact_kind=_string(raw, "artifact_kind", location="raw_artifact"),
            recorded_at_utc=_string(raw, "recorded_at_utc", location="raw_artifact"),
            run_id=_string(raw, "run_id", location="raw_artifact"),
            method=BaselineMethod(_string(raw, "method", location="raw_artifact")),
            case_id=_string(raw, "case_id", location="raw_artifact"),
            source_record_id=_string(raw, "source_record_id", location="raw_artifact"),
            source_feedback_episode_id=_string(
                raw, "source_feedback_episode_id", location="raw_artifact"
            ),
            split=DatasetSplit(_string(raw, "split", location="raw_artifact")),
            protected_group_ids=_strings(
                raw["protected_group_ids"],
                location="raw_artifact.protected_group_ids",
            ),
            generation_policy_id=_string(
                raw, "generation_policy_id", location="raw_artifact"
            ),
            generation_policy_version=_integer(
                raw, "generation_policy_version", location="raw_artifact"
            ),
            generation_config_sha256=_string(
                raw, "generation_config_sha256", location="raw_artifact"
            ),
            model=_model(raw["model"]),
            request=_request(raw["request"]),
            result=_result(raw["result"]),
            raw_response_sha256=_string(
                raw, "raw_response_sha256", location="raw_artifact"
            ),
            retrieval=(
                RetrievalTrace.disabled()
                if schema_version == 1
                else retrieval_trace_from_payload(raw["retrieval"])
            ),
            native_evaluation=(
                None
                if schema_version == 1 or raw["native_evaluation"] is None
                else _native_evaluation(raw["native_evaluation"])
            ),
            dataset_id=(
                None
                if schema_version == 1
                else _string(raw, "dataset_id", location="raw_artifact")
            ),
            dataset_version=(
                None
                if schema_version == 1
                else _integer(raw, "dataset_version", location="raw_artifact")
            ),
            dataset_records_sha256=(
                None
                if schema_version == 1
                else _string(raw, "dataset_records_sha256", location="raw_artifact")
            ),
        )
    except ValueError as error:
        raise BaselineSerializationError(
            f"invalid raw generation artifact: {error}"
        ) from error


def baseline_run_from_payload(value: object) -> BaselineRunRecord:
    """Parse one strict baseline run record payload."""
    raw = _mapping(value, location="baseline_run")
    schema_version = _integer(raw, "schema_version", location="baseline_run")
    expected_keys = {
        "schema_version",
        "run_id",
        "method",
        "case_id",
        "source_record_id",
        "source_feedback_episode_id",
        "dataset_id",
        "dataset_version",
        "split",
        "source_scenario_family",
        "mutation_code",
        "protected_group_ids",
        "generation_policy_id",
        "generation_policy_version",
        "generation_config_sha256",
        "response_schema_id",
        "generation_seed",
        "candidate_count",
        "provider_retry_count",
        "syntax_repair_attempts",
        "temperature",
        "top_p",
        "do_sample",
        "max_input_tokens",
        "max_output_tokens",
        "thinking_enabled",
        "execution_timeout_seconds",
        "selection_policy_id",
        "selection_order",
        "model",
        "attempts",
    }
    if schema_version == 2:
        expected_keys.add("retrieval")
        expected_keys.add("native_evaluation")
        expected_keys.add("dataset_records_sha256")
    _keys(
        raw,
        expected_keys,
        location="baseline_run",
    )
    try:
        return BaselineRunRecord(
            schema_version=schema_version,
            run_id=_string(raw, "run_id", location="baseline_run"),
            method=BaselineMethod(_string(raw, "method", location="baseline_run")),
            case_id=_string(raw, "case_id", location="baseline_run"),
            source_record_id=_string(raw, "source_record_id", location="baseline_run"),
            source_feedback_episode_id=_string(
                raw, "source_feedback_episode_id", location="baseline_run"
            ),
            dataset_id=_string(raw, "dataset_id", location="baseline_run"),
            dataset_version=_integer(raw, "dataset_version", location="baseline_run"),
            split=DatasetSplit(_string(raw, "split", location="baseline_run")),
            source_scenario_family=_string(
                raw, "source_scenario_family", location="baseline_run"
            ),
            mutation_code=_string(raw, "mutation_code", location="baseline_run"),
            protected_group_ids=_strings(
                raw["protected_group_ids"],
                location="baseline_run.protected_group_ids",
            ),
            generation_policy_id=_string(
                raw, "generation_policy_id", location="baseline_run"
            ),
            generation_policy_version=_integer(
                raw, "generation_policy_version", location="baseline_run"
            ),
            generation_config_sha256=_string(
                raw, "generation_config_sha256", location="baseline_run"
            ),
            response_schema_id=_string(
                raw, "response_schema_id", location="baseline_run"
            ),
            generation_seed=_integer(raw, "generation_seed", location="baseline_run"),
            candidate_count=_integer(raw, "candidate_count", location="baseline_run"),
            provider_retry_count=_integer(
                raw, "provider_retry_count", location="baseline_run"
            ),
            syntax_repair_attempts=_integer(
                raw, "syntax_repair_attempts", location="baseline_run"
            ),
            temperature=_number(raw, "temperature", location="baseline_run"),
            top_p=_number(raw, "top_p", location="baseline_run"),
            do_sample=_boolean(raw, "do_sample", location="baseline_run"),
            max_input_tokens=_integer(raw, "max_input_tokens", location="baseline_run"),
            max_output_tokens=_integer(
                raw, "max_output_tokens", location="baseline_run"
            ),
            thinking_enabled=_boolean(raw, "thinking_enabled", location="baseline_run"),
            execution_timeout_seconds=_number(
                raw, "execution_timeout_seconds", location="baseline_run"
            ),
            selection_policy_id=_string(
                raw, "selection_policy_id", location="baseline_run"
            ),
            selection_order=_strings(
                raw["selection_order"], location="baseline_run.selection_order"
            ),
            model=_model(raw["model"]),
            attempts=tuple(
                _attempt(item, location=f"baseline_run.attempts[{index}]")
                for index, item in enumerate(
                    _list(raw["attempts"], location="baseline_run.attempts")
                )
            ),
            retrieval=(
                RetrievalTrace.disabled()
                if schema_version == 1
                else retrieval_trace_from_payload(raw["retrieval"])
            ),
            native_evaluation=(
                None
                if schema_version == 1 or raw["native_evaluation"] is None
                else _native_evaluation(raw["native_evaluation"])
            ),
            dataset_records_sha256=(
                None
                if schema_version == 1
                else _string(raw, "dataset_records_sha256", location="baseline_run")
            ),
        )
    except ValueError as error:
        raise BaselineSerializationError(f"invalid baseline run: {error}") from error


def load_raw_artifact_json(data: bytes) -> RawGenerationArtifact:
    """Load a newline-terminated raw artifact from exact JSON bytes."""
    if not data.endswith(b"\n"):
        raise BaselineSerializationError("raw artifact JSON must be newline terminated")
    try:
        decoded = json.loads(data)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise BaselineSerializationError(
            f"invalid raw artifact JSON: {error}"
        ) from error
    return raw_artifact_from_payload(decoded)


def load_baseline_run_json(data: bytes) -> BaselineRunRecord:
    """Load a newline-terminated run record from exact JSON bytes."""
    if not data.endswith(b"\n"):
        raise BaselineSerializationError("baseline run JSON must be newline terminated")
    try:
        decoded = json.loads(data)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise BaselineSerializationError(
            f"invalid baseline run JSON: {error}"
        ) from error
    return baseline_run_from_payload(decoded)


def _model(value: object) -> ModelDescriptor:
    location = "model"
    raw = _mapping(value, location=location)
    _keys(
        raw,
        {
            "provider_id",
            "model_id",
            "model_revision",
            "tokenizer_id",
            "tokenizer_revision",
            "context_window_tokens",
            "thinking_enabled",
        },
        location=location,
    )
    return ModelDescriptor(
        provider_id=_string(raw, "provider_id", location=location),
        model_id=_string(raw, "model_id", location=location),
        model_revision=_string(raw, "model_revision", location=location),
        tokenizer_id=_string(raw, "tokenizer_id", location=location),
        tokenizer_revision=_string(raw, "tokenizer_revision", location=location),
        context_window_tokens=_integer(raw, "context_window_tokens", location=location),
        thinking_enabled=_boolean(raw, "thinking_enabled", location=location),
    )


def _native_evaluation(value: object) -> NativeEvaluationContext:
    location = "native_evaluation"
    raw = _mapping(value, location=location)
    _keys(
        raw,
        {
            "evaluator_id",
            "evaluator_version",
            "backend_id",
            "database",
            "analysis_start_utc",
            "analysis_end_utc",
            "causal_time_policy_id",
            "performance_benchmark",
            "hidden_labels_available_to_model",
        },
        location=location,
    )
    return NativeEvaluationContext(
        evaluator_id=_string(raw, "evaluator_id", location=location),
        evaluator_version=_integer(raw, "evaluator_version", location=location),
        backend_id=_string(raw, "backend_id", location=location),
        database=_string(raw, "database", location=location),
        analysis_start_utc=_string(raw, "analysis_start_utc", location=location),
        analysis_end_utc=_string(raw, "analysis_end_utc", location=location),
        causal_time_policy_id=_string(raw, "causal_time_policy_id", location=location),
        performance_benchmark=_boolean(raw, "performance_benchmark", location=location),
        hidden_labels_available_to_model=_boolean(
            raw, "hidden_labels_available_to_model", location=location
        ),
    )


def _decoding(value: object) -> DecodingConfig:
    location = "decoding"
    raw = _mapping(value, location=location)
    _keys(
        raw,
        {"temperature", "top_p", "do_sample", "max_output_tokens"},
        location=location,
    )
    return DecodingConfig(
        temperature=_number(raw, "temperature", location=location),
        top_p=_number(raw, "top_p", location=location),
        do_sample=_boolean(raw, "do_sample", location=location),
        max_output_tokens=_integer(raw, "max_output_tokens", location=location),
    )


def _request(value: object) -> GenerationRequest:
    location = "request"
    raw = _mapping(value, location=location)
    _keys(
        raw,
        {
            "request_id",
            "messages",
            "response_schema_id",
            "seed",
            "candidate_number",
            "retry_number",
            "decoding",
        },
        location=location,
    )
    messages: list[ChatMessage] = []
    for index, item in enumerate(_list(raw["messages"], location="request.messages")):
        message_location = f"request.messages[{index}]"
        message = _mapping(item, location=message_location)
        _keys(message, {"role", "content"}, location=message_location)
        messages.append(
            ChatMessage(
                role=ChatRole(_string(message, "role", location=message_location)),
                content=_string(message, "content", location=message_location),
            )
        )
    return GenerationRequest(
        request_id=_string(raw, "request_id", location=location),
        messages=tuple(messages),
        response_schema_id=_string(raw, "response_schema_id", location=location),
        seed=_integer(raw, "seed", location=location),
        candidate_number=_integer(raw, "candidate_number", location=location),
        retry_number=_integer(raw, "retry_number", location=location),
        decoding=_decoding(raw["decoding"]),
    )


def _result(value: object) -> GenerationResult:
    location = "result"
    raw = _mapping(value, location=location)
    _keys(
        raw,
        {
            "request_id",
            "provider_request_id",
            "raw_response_text",
            "final_answer_text",
            "thinking_text",
            "input_token_count",
            "output_token_count",
            "stop_reason",
            "seed",
            "candidate_number",
            "retry_number",
            "decoding",
            "latency_seconds",
            "peak_inference_memory_bytes",
        },
        location=location,
    )
    return GenerationResult(
        request_id=_string(raw, "request_id", location=location),
        provider_request_id=_nullable_string(
            raw, "provider_request_id", location=location
        ),
        raw_response_text=_any_string(raw, "raw_response_text", location=location),
        final_answer_text=_any_string(raw, "final_answer_text", location=location),
        thinking_text=_nullable_string(raw, "thinking_text", location=location),
        input_token_count=_integer(raw, "input_token_count", location=location),
        output_token_count=_integer(raw, "output_token_count", location=location),
        stop_reason=_string(raw, "stop_reason", location=location),
        seed=_integer(raw, "seed", location=location),
        candidate_number=_integer(raw, "candidate_number", location=location),
        retry_number=_integer(raw, "retry_number", location=location),
        decoding=_decoding(raw["decoding"]),
        latency_seconds=_nullable_number(raw, "latency_seconds", location=location),
        peak_inference_memory_bytes=_nullable_integer(
            raw, "peak_inference_memory_bytes", location=location
        ),
    )


def _structured_output(value: object) -> StructuredModelOutput:
    location = "parsed_output"
    raw = _mapping(value, location=location)
    _keys(
        raw,
        {
            "revised_query",
            "revised_query_sha256",
            "change_summary",
            "applicability_rationale",
            "abstain",
            "abstain_reason",
        },
        location=location,
    )
    return StructuredModelOutput(
        revised_query=_nullable_string(raw, "revised_query", location=location),
        revised_query_sha256=_nullable_string(
            raw, "revised_query_sha256", location=location
        ),
        change_summary=_strings(
            raw["change_summary"], location="parsed_output.change_summary"
        ),
        applicability_rationale=_string(
            raw, "applicability_rationale", location=location
        ),
        abstain=_boolean(raw, "abstain", location=location),
        abstain_reason=_nullable_string(raw, "abstain_reason", location=location),
    )


def _raw_reference(value: object) -> RawOutputReference:
    location = "raw_output"
    raw = _mapping(value, location=location)
    _keys(
        raw,
        {
            "artifact_id",
            "relative_path",
            "artifact_sha256",
            "raw_response_sha256",
        },
        location=location,
    )
    return RawOutputReference(
        artifact_id=_string(raw, "artifact_id", location=location),
        relative_path=PurePosixPath(_string(raw, "relative_path", location=location)),
        artifact_sha256=_string(raw, "artifact_sha256", location=location),
        raw_response_sha256=_string(raw, "raw_response_sha256", location=location),
    )


def _execution(value: object) -> CandidateExecutionResult:
    location = "execution"
    raw = _mapping(value, location=location)
    _keys(
        raw,
        {
            "query_sha256",
            "static_valid",
            "executed",
            "backend_request_id",
            "error_code",
            "error_message",
        },
        location=location,
    )
    return CandidateExecutionResult(
        query_sha256=_string(raw, "query_sha256", location=location),
        static_valid=_boolean(raw, "static_valid", location=location),
        executed=_boolean(raw, "executed", location=location),
        backend_request_id=_nullable_string(
            raw, "backend_request_id", location=location
        ),
        error_code=_nullable_string(raw, "error_code", location=location),
        error_message=_nullable_string(raw, "error_message", location=location),
    )


def _attempt(value: object, *, location: str) -> BaselineAttempt:
    raw = _mapping(value, location=location)
    _keys(
        raw,
        {
            "candidate_number",
            "retry_number",
            "generation_seed",
            "status",
            "input_token_count",
            "raw_output",
            "parsed_output",
            "parse_error_code",
            "parse_error_message",
            "provider_error_code",
            "provider_error_message",
            "execution",
        },
        location=location,
    )
    return BaselineAttempt(
        candidate_number=_integer(raw, "candidate_number", location=location),
        retry_number=_integer(raw, "retry_number", location=location),
        generation_seed=_integer(raw, "generation_seed", location=location),
        status=AttemptStatus(_string(raw, "status", location=location)),
        input_token_count=_nullable_integer(
            raw, "input_token_count", location=location
        ),
        raw_output=(
            None if raw["raw_output"] is None else _raw_reference(raw["raw_output"])
        ),
        parsed_output=(
            None
            if raw["parsed_output"] is None
            else _structured_output(raw["parsed_output"])
        ),
        parse_error_code=_nullable_string(raw, "parse_error_code", location=location),
        parse_error_message=_nullable_string(
            raw, "parse_error_message", location=location
        ),
        provider_error_code=_nullable_string(
            raw, "provider_error_code", location=location
        ),
        provider_error_message=_nullable_string(
            raw, "provider_error_message", location=location
        ),
        execution=(None if raw["execution"] is None else _execution(raw["execution"])),
    )


def _machine_value(value: object) -> object:
    if is_dataclass(value) and not isinstance(value, type):
        return {
            field.name: _machine_value(getattr(value, field.name))
            for field in fields(value)
        }
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, PurePosixPath):
        return value.as_posix()
    if isinstance(value, tuple):
        return [_machine_value(item) for item in value]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    raise TypeError(f"unsupported baseline serialization value: {type(value).__name__}")


def _canonical_json_bytes(value: object) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


def _mapping(value: object, *, location: str) -> Mapping[str, object]:
    if not isinstance(value, dict) or any(not isinstance(key, str) for key in value):
        raise BaselineSerializationError(f"{location} must be a JSON object")
    return cast(Mapping[str, object], value)


def _list(value: object, *, location: str) -> Sequence[object]:
    if not isinstance(value, list):
        raise BaselineSerializationError(f"{location} must be a JSON array")
    return cast(Sequence[object], value)


def _keys(raw: Mapping[str, object], expected: set[str], *, location: str) -> None:
    if set(raw) != expected:
        missing = sorted(expected - set(raw))
        extra = sorted(set(raw) - expected)
        raise BaselineSerializationError(
            f"{location} keys differ: missing={missing}, extra={extra}"
        )


def _string(raw: Mapping[str, object], key: str, *, location: str) -> str:
    value = raw[key]
    if not isinstance(value, str) or not value.strip():
        raise BaselineSerializationError(f"{location}.{key} must be non-empty text")
    return value


def _any_string(raw: Mapping[str, object], key: str, *, location: str) -> str:
    value = raw[key]
    if not isinstance(value, str):
        raise BaselineSerializationError(f"{location}.{key} must be text")
    return value


def _nullable_string(
    raw: Mapping[str, object], key: str, *, location: str
) -> str | None:
    value = raw[key]
    if value is None:
        return None
    return _string(raw, key, location=location)


def _integer(raw: Mapping[str, object], key: str, *, location: str) -> int:
    value = raw[key]
    if isinstance(value, bool) or not isinstance(value, int):
        raise BaselineSerializationError(f"{location}.{key} must be an integer")
    return value


def _nullable_integer(
    raw: Mapping[str, object], key: str, *, location: str
) -> int | None:
    if raw[key] is None:
        return None
    return _integer(raw, key, location=location)


def _number(raw: Mapping[str, object], key: str, *, location: str) -> float:
    value = raw[key]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise BaselineSerializationError(f"{location}.{key} must be numeric")
    return float(value)


def _nullable_number(
    raw: Mapping[str, object], key: str, *, location: str
) -> float | None:
    if raw[key] is None:
        return None
    return _number(raw, key, location=location)


def _boolean(raw: Mapping[str, object], key: str, *, location: str) -> bool:
    value = raw[key]
    if not isinstance(value, bool):
        raise BaselineSerializationError(f"{location}.{key} must be a boolean")
    return value


def _strings(value: object, *, location: str) -> tuple[str, ...]:
    items = _list(value, location=location)
    if any(not isinstance(item, str) or not item.strip() for item in items):
        raise BaselineSerializationError(f"{location} must contain non-empty text")
    return tuple(cast(Sequence[str], items))
