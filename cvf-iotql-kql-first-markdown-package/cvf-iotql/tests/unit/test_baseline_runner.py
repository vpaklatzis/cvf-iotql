"""Record-before-parse/execute and equal-budget baseline runner tests."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

import pytest

from cvf_iotql.baselines import (
    AttemptStatus,
    BaselineArtifactError,
    BaselineCase,
    BaselineMethod,
    CandidateExecutionError,
    CandidateExecutionResult,
    NativeEvaluationContext,
    RawGenerationArtifact,
    RawOutputReference,
    baseline_run_from_payload,
    baseline_run_to_payload,
    build_baseline_cases,
    load_baseline_config,
    parse_baseline_config,
    raw_artifact_json_bytes,
    retrieve_for_case,
    run_baseline_case,
    run_paired_baselines,
)
from cvf_iotql.compiler import compile_feedback_dataset, load_compiler_config
from cvf_iotql.models import (
    GenerationRequest,
    GenerationResult,
    ModelProviderError,
    ModelProviderErrorCode,
    StructuredModelOutput,
    parse_structured_output,
)
from cvf_iotql.retrieval import build_feedback_index, load_retrieval_policy
from tests.unit._baseline_fakes import (
    ABSTENTION_OUTPUT,
    VALID_OUTPUT,
    VALID_QUERY,
    ScriptedProvider,
    scripted_outputs,
)

FIXED_NOW = datetime(2026, 7, 17, 10, 30, tzinfo=UTC)


def _case() -> BaselineCase:
    return build_baseline_cases(compile_feedback_dataset(load_compiler_config()))[0]


@dataclass
class MemoryRecorder:
    events: list[str]
    artifacts: list[RawGenerationArtifact] = field(default_factory=list)

    def record(self, artifact: RawGenerationArtifact) -> RawOutputReference:
        self.events.append("record")
        self.artifacts.append(artifact)
        data = raw_artifact_json_bytes(artifact)
        return RawOutputReference(
            artifact_id=f"memory-{len(self.artifacts)}",
            relative_path=PurePosixPath(
                artifact.run_id,
                artifact.method.value,
                f"candidate-{artifact.request.candidate_number}.json",
            ),
            artifact_sha256=hashlib.sha256(data).hexdigest(),
            raw_response_sha256=artifact.raw_response_sha256,
        )


@dataclass
class SpyExecutor:
    events: list[str]
    fail: bool = False
    timeouts: list[float] = field(default_factory=list)

    def describe(self) -> NativeEvaluationContext:
        return NativeEvaluationContext(
            evaluator_id="deterministic-test-native-evaluator",
            evaluator_version=1,
            backend_id="synthetic-kql-backend",
            database="SyntheticTest",
            analysis_start_utc="2026-01-01T00:00:00Z",
            analysis_end_utc="2026-01-01T01:00:00Z",
            causal_time_policy_id="event-time-half-open-ingestion-cutoff-v1",
            performance_benchmark=False,
            hidden_labels_available_to_model=False,
        )

    def execute(
        self, query: str, *, timeout_seconds: float
    ) -> CandidateExecutionResult:
        self.events.append("execute")
        self.timeouts.append(timeout_seconds)
        if self.fail:
            raise CandidateExecutionError(
                "query_error", "synthetic execution failure", static_valid=True
            )
        return CandidateExecutionResult(
            query_sha256=hashlib.sha256(query.encode("utf-8")).hexdigest(),
            static_valid=True,
            executed=True,
            backend_request_id="backend-request-1",
            error_code=None,
            error_message=None,
        )


def _recording_parser(events: list[str], text: str) -> StructuredModelOutput:
    events.append("parse")
    return parse_structured_output(text)


@pytest.mark.parametrize("method", [BaselineMethod.FROZEN, BaselineMethod.RAG])
def test_runner_records_raw_output_before_parser_and_executor(
    method: BaselineMethod,
) -> None:
    events: list[str] = []
    provider = ScriptedProvider(scripted_outputs([VALID_OUTPUT]), events=events)
    recorder = MemoryRecorder(events)
    executor = SpyExecutor(events)
    config = load_baseline_config()

    record = run_baseline_case(
        run_id="run-order-011",
        method=method,
        case=_case(),
        config=config,
        provider=provider,
        recorder=recorder,
        executor=executor,
        retrieval=(
            retrieve_for_case(
                _case(),
                index=build_feedback_index(
                    compile_feedback_dataset(load_compiler_config()),
                    load_retrieval_policy(),
                ),
                policy=load_retrieval_policy(),
            )
            if method is BaselineMethod.RAG
            else None
        ),
        parser=lambda text: _recording_parser(events, text),
        clock=lambda: FIXED_NOW,
    )

    assert events == ["describe", "count", "generate", "record", "parse", "execute"]
    assert record.attempts[0].status is AttemptStatus.EXECUTED
    assert record.attempts[0].raw_output is not None
    assert record.attempts[0].parsed_output is not None
    assert executor.timeouts == [config.execution_timeout_seconds]
    assert baseline_run_from_payload(baseline_run_to_payload(record)) == record


def test_recorder_failure_prevents_parser_and_execution() -> None:
    events: list[str] = []
    provider = ScriptedProvider(scripted_outputs([VALID_OUTPUT]), events=events)
    executor = SpyExecutor(events)

    class FailingRecorder:
        def record(self, artifact: RawGenerationArtifact) -> RawOutputReference:
            events.append("record_failed")
            raise BaselineArtifactError("synthetic disk failure")

    with pytest.raises(BaselineArtifactError, match="disk failure"):
        run_baseline_case(
            run_id="run-record-failure-011",
            method=BaselineMethod.FROZEN,
            case=_case(),
            config=load_baseline_config(),
            provider=provider,
            recorder=FailingRecorder(),
            executor=executor,
            parser=lambda text: _recording_parser(events, text),
            clock=lambda: FIXED_NOW,
        )

    assert events == ["describe", "count", "generate", "record_failed"]


def test_parse_failure_remains_visible_and_does_not_execute_or_retry() -> None:
    events: list[str] = []
    provider = ScriptedProvider(scripted_outputs(["not json"]), events=events)
    recorder = MemoryRecorder(events)
    retry_config = parse_baseline_config(
        Path("configs/baselines/pilot.toml")
        .read_bytes()
        .replace(
            b'policy_id = "pilot-baseline-generation-v1"',
            b'policy_id = "parse-retry-bound-test-v1"',
        )
        .replace(b"provider_retry_count = 0", b"provider_retry_count = 1")
    )

    record = run_baseline_case(
        run_id="run-parse-failure-011",
        method=BaselineMethod.PROMPT_ONLY,
        case=_case(),
        config=retry_config,
        provider=provider,
        recorder=recorder,
        executor=SpyExecutor(events),
        parser=lambda text: _recording_parser(events, text),
        clock=lambda: FIXED_NOW,
    )

    assert events == ["describe", "count", "generate", "record", "parse"]
    assert len(record.attempts) == 1
    assert record.attempts[0].status is AttemptStatus.PARSE_ERROR
    assert record.attempts[0].parse_error_code == "json_decode"
    assert len(recorder.artifacts) == 1


def test_primary_parser_uses_exact_raw_response_not_provider_cleaned_text() -> None:
    events: list[str] = []

    class CleanedFinalAnswerProvider(ScriptedProvider):
        def generate(self, request: GenerationRequest) -> GenerationResult:
            result = super().generate(request)
            return replace(
                result,
                raw_response_text=f"```json\n{VALID_OUTPUT}\n```",
                final_answer_text=VALID_OUTPUT,
            )

    provider = CleanedFinalAnswerProvider(
        scripted_outputs([VALID_OUTPUT]), events=events
    )
    recorder = MemoryRecorder(events)
    record = run_baseline_case(
        run_id="run-first-pass-011",
        method=BaselineMethod.FROZEN,
        case=_case(),
        config=load_baseline_config(),
        provider=provider,
        recorder=recorder,
        executor=SpyExecutor(events),
        parser=lambda text: _recording_parser(events, text),
        clock=lambda: FIXED_NOW,
    )

    assert record.attempts[0].status is AttemptStatus.PARSE_ERROR
    assert events == ["describe", "count", "generate", "record", "parse"]
    assert recorder.artifacts[0].result.final_answer_text == VALID_OUTPUT
    assert recorder.artifacts[0].result.raw_response_text.startswith("```json")


def test_abstention_is_recorded_and_parsed_but_never_executed() -> None:
    events: list[str] = []
    provider = ScriptedProvider(scripted_outputs([ABSTENTION_OUTPUT]), events=events)
    recorder = MemoryRecorder(events)

    record = run_baseline_case(
        run_id="run-abstention-011",
        method=BaselineMethod.PROMPT_ONLY,
        case=_case(),
        config=load_baseline_config(),
        provider=provider,
        recorder=recorder,
        executor=SpyExecutor(events),
        parser=lambda text: _recording_parser(events, text),
        clock=lambda: FIXED_NOW,
    )

    assert record.attempts[0].status is AttemptStatus.ABSTAINED
    assert record.attempts[0].parsed_output is not None
    assert record.attempts[0].parsed_output.abstain is True
    assert events == ["describe", "count", "generate", "record", "parse"]


def test_invalid_provider_metadata_is_recorded_before_rejection() -> None:
    events: list[str] = []

    class MismatchedMetadataProvider(ScriptedProvider):
        def generate(self, request: GenerationRequest) -> GenerationResult:
            result = super().generate(request)
            return replace(result, seed=result.seed + 1)

    provider = MismatchedMetadataProvider(
        scripted_outputs([VALID_OUTPUT]), events=events
    )
    recorder = MemoryRecorder(events)
    record = run_baseline_case(
        run_id="run-provider-metadata-011",
        method=BaselineMethod.FROZEN,
        case=_case(),
        config=load_baseline_config(),
        provider=provider,
        recorder=recorder,
        executor=SpyExecutor(events),
        parser=lambda text: _recording_parser(events, text),
        clock=lambda: FIXED_NOW,
    )

    attempt = record.attempts[0]
    assert attempt.status is AttemptStatus.PROVIDER_ERROR
    assert attempt.provider_error_code == "invalid_response"
    assert attempt.raw_output is not None
    assert events == ["describe", "count", "generate", "record"]


def test_execution_failure_keeps_recorded_and_parsed_output_visible() -> None:
    events: list[str] = []
    provider = ScriptedProvider(scripted_outputs([VALID_OUTPUT]), events=events)
    recorder = MemoryRecorder(events)

    record = run_baseline_case(
        run_id="run-execution-failure-011",
        method=BaselineMethod.FROZEN,
        case=_case(),
        config=load_baseline_config(),
        provider=provider,
        recorder=recorder,
        executor=SpyExecutor(events, fail=True),
        clock=lambda: FIXED_NOW,
    )

    attempt = record.attempts[0]
    assert attempt.status is AttemptStatus.EXECUTION_ERROR
    assert attempt.raw_output is not None
    assert attempt.parsed_output is not None
    assert attempt.execution is not None
    assert attempt.execution.error_code == "query_error"
    assert attempt.execution.executed is False


def test_retryable_provider_error_stops_at_fixed_configured_bound() -> None:
    events: list[str] = []
    retry_error = ModelProviderError(
        ModelProviderErrorCode.TIMEOUT,
        "synthetic timeout",
        retryable=True,
    )
    provider = ScriptedProvider(
        [retry_error, VALID_OUTPUT],
        events=events,
    )
    recorder = MemoryRecorder(events)
    config = parse_baseline_config(
        Path("configs/baselines/pilot.toml")
        .read_bytes()
        .replace(
            b'policy_id = "pilot-baseline-generation-v1"',
            b'policy_id = "provider-retry-bound-test-v1"',
        )
        .replace(b"provider_retry_count = 0", b"provider_retry_count = 1")
    )

    record = run_baseline_case(
        run_id="run-provider-retry-011",
        method=BaselineMethod.FROZEN,
        case=_case(),
        config=config,
        provider=provider,
        recorder=recorder,
        clock=lambda: FIXED_NOW,
    )

    assert [attempt.retry_number for attempt in record.attempts] == [0, 1]
    assert [attempt.status for attempt in record.attempts] == [
        AttemptStatus.PROVIDER_ERROR,
        AttemptStatus.PARSED_NOT_EXECUTED,
    ]
    assert len(recorder.artifacts) == 1
    assert [request.retry_number for request in provider.requests] == [0, 1]


def test_paired_baselines_use_equal_generation_budgets_and_seeds() -> None:
    events: list[str] = []
    provider = ScriptedProvider(
        scripted_outputs([VALID_OUTPUT, VALID_OUTPUT]), events=events
    )
    recorder = MemoryRecorder(events)
    config = load_baseline_config()

    frozen, prompt_only = run_paired_baselines(
        run_id="run-paired-011",
        case=_case(),
        config=config,
        provider=provider,
        recorder=recorder,
        clock=lambda: FIXED_NOW,
    )

    assert frozen.method is BaselineMethod.FROZEN
    assert prompt_only.method is BaselineMethod.PROMPT_ONLY
    assert frozen.generation_config_sha256 == prompt_only.generation_config_sha256
    assert frozen.response_schema_id == prompt_only.response_schema_id
    assert frozen.generation_seed == prompt_only.generation_seed == 11001
    assert frozen.candidate_count == prompt_only.candidate_count == 1
    assert frozen.provider_retry_count == prompt_only.provider_retry_count == 0
    assert frozen.max_output_tokens == prompt_only.max_output_tokens == 768
    assert frozen.max_input_tokens == prompt_only.max_input_tokens == 4096
    assert frozen.selection_order == prompt_only.selection_order == ("sole_candidate",)
    assert [attempt.generation_seed for attempt in frozen.attempts] == [
        attempt.generation_seed for attempt in prompt_only.attempts
    ]
    assert len(provider.requests) == 2
    assert provider.requests[0].decoding == provider.requests[1].decoding
    assert provider.requests[0].seed == provider.requests[1].seed
    assert provider.requests[0].messages[0] == provider.requests[1].messages[0]
    assert provider.requests[0].messages[1] != provider.requests[1].messages[1]
    assert len(recorder.artifacts) == 2


def test_input_budget_failure_generates_no_output_and_never_executes() -> None:
    events: list[str] = []
    provider = ScriptedProvider(
        scripted_outputs([VALID_OUTPUT]), events=events, input_tokens=5000
    )
    recorder = MemoryRecorder(events)

    record = run_baseline_case(
        run_id="run-input-budget-011",
        method=BaselineMethod.FROZEN,
        case=_case(),
        config=load_baseline_config(),
        provider=provider,
        recorder=recorder,
        executor=SpyExecutor(events),
        clock=lambda: FIXED_NOW,
    )

    assert events == ["describe", "count"]
    assert record.attempts[0].status is AttemptStatus.PREFLIGHT_ERROR
    assert not recorder.artifacts
    assert provider.scripted == [VALID_OUTPUT]
    assert VALID_QUERY not in "".join(events)
