"""Record-first orchestration for all parameter-frozen baseline attempts."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable
from datetime import UTC, datetime

from cvf_iotql.baselines.artifacts import (
    BaselineManifestRecorder,
    RawOutputRecorder,
)
from cvf_iotql.baselines.config import BaselineGenerationConfig
from cvf_iotql.baselines.models import (
    AttemptStatus,
    BaselineAttempt,
    BaselineCase,
    BaselineMethod,
    BaselineRunRecord,
    BaselineSuiteOutput,
    CandidateExecutionError,
    CandidateExecutionResult,
    CandidateExecutor,
    NativeEvaluationContext,
    RawGenerationArtifact,
    RawOutputReference,
)
from cvf_iotql.baselines.prompts import build_generation_request
from cvf_iotql.baselines.retrieval import retrieve_for_case
from cvf_iotql.domain._validation import require_utc
from cvf_iotql.models import (
    GenerationRequest,
    ModelDescriptor,
    ModelProvider,
    ModelProviderError,
    ModelProviderErrorCode,
    StructuredModelOutput,
    StructuredOutputError,
    parse_structured_output,
    require_generation_matches_request,
)
from cvf_iotql.retrieval import FeedbackIndex, RetrievalPolicy, RetrievalTrace

Parser = Callable[[str], StructuredModelOutput]
Clock = Callable[[], datetime]


class BaselineRunError(RuntimeError):
    """Raised when orchestration cannot preserve its research invariants."""


def run_baseline_case(
    *,
    run_id: str,
    method: BaselineMethod,
    case: BaselineCase,
    config: BaselineGenerationConfig,
    provider: ModelProvider,
    recorder: RawOutputRecorder,
    executor: CandidateExecutor | None = None,
    retrieval: RetrievalTrace | None = None,
    model_descriptor: ModelDescriptor | None = None,
    native_evaluation_context: NativeEvaluationContext | None = None,
    parser: Parser = parse_structured_output,
    clock: Clock = lambda: datetime.now(UTC),
) -> BaselineRunRecord:
    """Run every configured candidate while recording before parse/execute."""
    retrieval_trace = RetrievalTrace.disabled() if retrieval is None else retrieval
    if method is BaselineMethod.RAG:
        if not retrieval_trace.enabled:
            raise BaselineRunError("RAG baseline requires an enabled retrieval trace")
    elif retrieval_trace.enabled:
        raise BaselineRunError("non-RAG baseline cannot receive retrieved feedback")
    if executor is None and native_evaluation_context is not None:
        raise BaselineRunError("native evaluation context requires an executor")
    native_evaluation = (
        None if executor is None else native_evaluation_context or executor.describe()
    )
    if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", run_id) is None:
        raise BaselineRunError("run_id must be a path-safe identifier")
    model = provider.describe() if model_descriptor is None else model_descriptor
    if model.thinking_enabled != config.thinking_enabled:
        raise BaselineRunError(
            "provider thinking mode differs from the frozen generation policy"
        )
    if config.max_input_tokens + config.max_output_tokens > model.context_window_tokens:
        raise BaselineRunError(
            "configured input and output ceilings exceed the model context window"
        )

    attempts: list[BaselineAttempt] = []
    for candidate_number in range(config.candidate_count):
        for retry_number in range(config.provider_retry_count + 1):
            request = build_generation_request(
                run_id=run_id,
                method=method,
                case=case,
                candidate_number=candidate_number,
                retry_number=retry_number,
                config=config,
                retrieval=retrieval_trace,
            )
            try:
                counted = provider.count_tokens(request)
            except ModelProviderError as error:
                attempts.append(
                    _provider_failure_attempt(request, error, input_token_count=None)
                )
                if error.retryable and retry_number < config.provider_retry_count:
                    continue
                break
            if counted.input_tokens > config.max_input_tokens or (
                counted.input_tokens + config.max_output_tokens
                > model.context_window_tokens
            ):
                attempts.append(
                    BaselineAttempt(
                        candidate_number=candidate_number,
                        retry_number=retry_number,
                        generation_seed=request.seed,
                        status=AttemptStatus.PREFLIGHT_ERROR,
                        input_token_count=counted.input_tokens,
                        raw_output=None,
                        parsed_output=None,
                        parse_error_code=None,
                        parse_error_message=None,
                        provider_error_code="input_budget_exceeded",
                        provider_error_message=(
                            "provider token count exceeds the frozen input or context "
                            "window budget"
                        ),
                        execution=None,
                    )
                )
                break
            try:
                result = provider.generate(request)
            except ModelProviderError as error:
                attempts.append(
                    _provider_failure_attempt(
                        request, error, input_token_count=counted.input_tokens
                    )
                )
                if error.retryable and retry_number < config.provider_retry_count:
                    continue
                break

            recorded_at = clock()
            require_utc(recorded_at, field_name="recorded_at_utc")
            raw_hash = hashlib.sha256(
                result.raw_response_text.encode("utf-8")
            ).hexdigest()
            artifact = RawGenerationArtifact(
                schema_version=2,
                artifact_kind="raw_model_output",
                recorded_at_utc=recorded_at.isoformat().replace("+00:00", "Z"),
                run_id=run_id,
                method=method,
                case_id=case.case_id,
                source_record_id=case.source_record_id,
                source_feedback_episode_id=case.source_feedback_episode_id,
                split=case.split,
                protected_group_ids=case.protected_group_ids,
                generation_policy_id=config.policy_id,
                generation_policy_version=config.policy_version,
                generation_config_sha256=config.config_sha256,
                model=model,
                request=request,
                result=result,
                raw_response_sha256=raw_hash,
                retrieval=retrieval_trace,
                native_evaluation=native_evaluation,
                dataset_id=case.dataset_id,
                dataset_version=case.dataset_version,
                dataset_records_sha256=case.dataset_records_sha256,
            )
            raw_reference = recorder.record(artifact)

            try:
                require_generation_matches_request(result, request)
                _validate_generation_result(
                    result_input_tokens=result.input_token_count,
                    counted_input_tokens=counted.input_tokens,
                    result_output_tokens=result.output_token_count,
                    max_output_tokens=config.max_output_tokens,
                    result_has_thinking=result.thinking_text is not None,
                    thinking_enabled=config.thinking_enabled,
                )
            except ModelProviderError as error:
                attempts.append(
                    BaselineAttempt(
                        candidate_number=candidate_number,
                        retry_number=retry_number,
                        generation_seed=request.seed,
                        status=AttemptStatus.PROVIDER_ERROR,
                        input_token_count=counted.input_tokens,
                        raw_output=raw_reference,
                        parsed_output=None,
                        parse_error_code=None,
                        parse_error_message=None,
                        provider_error_code=error.code.value,
                        provider_error_message=str(error),
                        execution=None,
                    )
                )
                break

            try:
                parsed = parser(result.raw_response_text)
            except StructuredOutputError as error:
                attempts.append(
                    BaselineAttempt(
                        candidate_number=candidate_number,
                        retry_number=retry_number,
                        generation_seed=request.seed,
                        status=AttemptStatus.PARSE_ERROR,
                        input_token_count=counted.input_tokens,
                        raw_output=raw_reference,
                        parsed_output=None,
                        parse_error_code=error.code.value,
                        parse_error_message=str(error),
                        provider_error_code=None,
                        provider_error_message=None,
                        execution=None,
                    )
                )
                break

            if parsed.abstain:
                attempts.append(
                    _parsed_attempt(
                        request=request,
                        input_token_count=counted.input_tokens,
                        status=AttemptStatus.ABSTAINED,
                        raw_reference=raw_reference,
                        parsed=parsed,
                        execution=None,
                    )
                )
                break
            if executor is None:
                attempts.append(
                    _parsed_attempt(
                        request=request,
                        input_token_count=counted.input_tokens,
                        status=AttemptStatus.PARSED_NOT_EXECUTED,
                        raw_reference=raw_reference,
                        parsed=parsed,
                        execution=None,
                    )
                )
                break
            query = parsed.revised_query
            query_hash = parsed.revised_query_sha256
            if query is None or query_hash is None:
                raise AssertionError("non-abstention parser result lacks KQL")
            try:
                execution = executor.execute(
                    query, timeout_seconds=config.execution_timeout_seconds
                )
            except CandidateExecutionError as error:
                execution = CandidateExecutionResult(
                    query_sha256=query_hash,
                    static_valid=error.static_valid,
                    executed=False,
                    backend_request_id=None,
                    error_code=error.code,
                    error_message=str(error),
                )
            if execution.query_sha256 != query_hash:
                raise BaselineRunError(
                    "candidate executor returned a mismatched query SHA-256"
                )
            status = (
                AttemptStatus.EXECUTED
                if execution.executed
                else AttemptStatus.EXECUTION_ERROR
            )
            attempts.append(
                _parsed_attempt(
                    request=request,
                    input_token_count=counted.input_tokens,
                    status=status,
                    raw_reference=raw_reference,
                    parsed=parsed,
                    execution=execution,
                )
            )
            break

    return BaselineRunRecord(
        schema_version=2,
        run_id=run_id,
        method=method,
        case_id=case.case_id,
        source_record_id=case.source_record_id,
        source_feedback_episode_id=case.source_feedback_episode_id,
        dataset_id=case.dataset_id,
        dataset_version=case.dataset_version,
        split=case.split,
        source_scenario_family=case.source_scenario_family,
        mutation_code=case.mutation_code,
        protected_group_ids=case.protected_group_ids,
        generation_policy_id=config.policy_id,
        generation_policy_version=config.policy_version,
        generation_config_sha256=config.config_sha256,
        response_schema_id=config.response_schema_id,
        generation_seed=config.generation_seed,
        candidate_count=config.candidate_count,
        provider_retry_count=config.provider_retry_count,
        syntax_repair_attempts=config.syntax_repair_attempts,
        temperature=config.temperature,
        top_p=config.top_p,
        do_sample=config.do_sample,
        max_input_tokens=config.max_input_tokens,
        max_output_tokens=config.max_output_tokens,
        thinking_enabled=config.thinking_enabled,
        execution_timeout_seconds=config.execution_timeout_seconds,
        selection_policy_id=config.selection_policy_id,
        selection_order=config.selection_order,
        model=model,
        attempts=tuple(attempts),
        retrieval=retrieval_trace,
        native_evaluation=native_evaluation,
        dataset_records_sha256=case.dataset_records_sha256,
    )


def run_paired_baselines(
    *,
    run_id: str,
    case: BaselineCase,
    config: BaselineGenerationConfig,
    provider: ModelProvider,
    recorder: RawOutputRecorder,
    executor: CandidateExecutor | None = None,
    parser: Parser = parse_structured_output,
    clock: Clock = lambda: datetime.now(UTC),
) -> tuple[BaselineRunRecord, BaselineRunRecord]:
    """Run both methods under exactly one provider and generation policy."""
    model_descriptor = provider.describe()
    native_evaluation_context = None if executor is None else executor.describe()
    records = tuple(
        run_baseline_case(
            run_id=run_id,
            method=method,
            case=case,
            config=config,
            provider=provider,
            recorder=recorder,
            executor=executor,
            model_descriptor=model_descriptor,
            native_evaluation_context=native_evaluation_context,
            parser=parser,
            clock=clock,
        )
        for method in (BaselineMethod.FROZEN, BaselineMethod.PROMPT_ONLY)
    )
    _require_shared_budget(records)
    frozen, prompt_only = records
    return frozen, prompt_only


def run_baseline_suite(
    *,
    run_id: str,
    case: BaselineCase,
    config: BaselineGenerationConfig,
    retrieval_index: FeedbackIndex,
    retrieval_policy: RetrievalPolicy,
    provider: ModelProvider,
    raw_recorder: RawOutputRecorder,
    manifest_recorder: BaselineManifestRecorder,
    executor: CandidateExecutor | None = None,
    parser: Parser = parse_structured_output,
    clock: Clock = lambda: datetime.now(UTC),
) -> tuple[BaselineSuiteOutput, BaselineSuiteOutput, BaselineSuiteOutput]:
    """Run and persist all three controls through one provider and evaluator."""
    model_descriptor = provider.describe()
    native_evaluation_context = None if executor is None else executor.describe()
    rag_trace = retrieve_for_case(case, index=retrieval_index, policy=retrieval_policy)
    records = tuple(
        run_baseline_case(
            run_id=run_id,
            method=method,
            case=case,
            config=config,
            provider=provider,
            recorder=raw_recorder,
            executor=executor,
            retrieval=(rag_trace if method is BaselineMethod.RAG else None),
            model_descriptor=model_descriptor,
            native_evaluation_context=native_evaluation_context,
            parser=parser,
            clock=clock,
        )
        for method in (
            BaselineMethod.FROZEN,
            BaselineMethod.PROMPT_ONLY,
            BaselineMethod.RAG,
        )
    )
    _require_shared_budget(records)
    outputs = tuple(
        BaselineSuiteOutput(
            record=record,
            manifest=manifest_recorder.record(record),
        )
        for record in records
    )
    frozen, prompt_only, rag = outputs
    return frozen, prompt_only, rag


def _require_shared_budget(records: tuple[BaselineRunRecord, ...]) -> None:
    if len(records) < 2:
        raise BaselineRunError("budget comparison requires at least two methods")
    budget_fields = (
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
        "native_evaluation",
    )
    reference = records[0]
    if any(
        getattr(reference, field) != getattr(record, field)
        for record in records[1:]
        for field in budget_fields
    ):
        raise BaselineRunError("baseline methods do not share one generation budget")


def _provider_failure_attempt(
    request: GenerationRequest,
    error: ModelProviderError,
    *,
    input_token_count: int | None,
) -> BaselineAttempt:
    return BaselineAttempt(
        candidate_number=request.candidate_number,
        retry_number=request.retry_number,
        generation_seed=request.seed,
        status=AttemptStatus.PROVIDER_ERROR,
        input_token_count=input_token_count,
        raw_output=None,
        parsed_output=None,
        parse_error_code=None,
        parse_error_message=None,
        provider_error_code=error.code.value,
        provider_error_message=str(error),
        execution=None,
    )


def _parsed_attempt(
    *,
    request: GenerationRequest,
    input_token_count: int,
    status: AttemptStatus,
    raw_reference: RawOutputReference,
    parsed: StructuredModelOutput,
    execution: CandidateExecutionResult | None,
) -> BaselineAttempt:
    return BaselineAttempt(
        candidate_number=request.candidate_number,
        retry_number=request.retry_number,
        generation_seed=request.seed,
        status=status,
        input_token_count=input_token_count,
        raw_output=raw_reference,
        parsed_output=parsed,
        parse_error_code=None,
        parse_error_message=None,
        provider_error_code=None,
        provider_error_message=None,
        execution=execution,
    )


def _validate_generation_result(
    *,
    result_input_tokens: int,
    counted_input_tokens: int,
    result_output_tokens: int,
    max_output_tokens: int,
    result_has_thinking: bool,
    thinking_enabled: bool,
) -> None:
    if result_input_tokens != counted_input_tokens:
        raise ModelProviderError(
            ModelProviderErrorCode.INVALID_RESPONSE,
            "provider result input token count differs from preflight count",
        )
    if result_output_tokens > max_output_tokens:
        raise ModelProviderError(
            ModelProviderErrorCode.INVALID_RESPONSE,
            "provider result exceeds the frozen output-token budget",
        )
    if result_has_thinking and not thinking_enabled:
        raise ModelProviderError(
            ModelProviderErrorCode.INVALID_RESPONSE,
            "provider returned thinking text while thinking is disabled",
        )
