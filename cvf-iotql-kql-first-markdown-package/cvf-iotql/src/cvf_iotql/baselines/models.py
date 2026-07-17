"""Typed baseline cases, artifacts, execution outcomes, and run records."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from pathlib import PurePosixPath
from typing import Protocol

from cvf_iotql.compiler import DatasetSplit, ModelPrompt, PromptMode
from cvf_iotql.domain._validation import (
    require_non_empty,
    require_non_empty_items,
    require_utc,
)
from cvf_iotql.models import (
    DecodingConfig,
    GenerationRequest,
    GenerationResult,
    ModelDescriptor,
    StructuredModelOutput,
)
from cvf_iotql.retrieval import RetrievalTrace


class BaselineMethod(StrEnum):
    """The three parameter-frozen non-training research controls."""

    FROZEN = "frozen"
    PROMPT_ONLY = "prompt_only"
    RAG = "rag"


class AttemptStatus(StrEnum):
    """Observable terminal state of one provider invocation attempt."""

    PREFLIGHT_ERROR = "preflight_error"
    PROVIDER_ERROR = "provider_error"
    PARSE_ERROR = "parse_error"
    ABSTAINED = "abstained"
    PARSED_NOT_EXECUTED = "parsed_not_executed"
    EXECUTED = "executed"
    EXECUTION_ERROR = "execution_error"


@dataclass(frozen=True, slots=True)
class BaselineCase:
    """One public paired case derived from an approved SFT prompt only."""

    schema_version: int
    case_id: str
    source_record_id: str
    source_feedback_episode_id: str
    dataset_id: str
    dataset_version: int
    dataset_records_sha256: str
    split: DatasetSplit
    source_scenario_family: str
    mutation_code: str
    protected_group_ids: tuple[str, ...]
    prompt: ModelPrompt

    def __post_init__(self) -> None:
        if self.schema_version != 1:
            raise ValueError("baseline case schema_version must be 1")
        for field_name in (
            "case_id",
            "source_record_id",
            "source_feedback_episode_id",
            "dataset_id",
            "source_scenario_family",
            "mutation_code",
        ):
            value = getattr(self, field_name)
            require_non_empty(value, field_name=field_name)
            if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]*", value) is None:
                raise ValueError(f"{field_name} contains unsafe characters")
        if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", self.case_id) is None:
            raise ValueError("case_id must be path-safe")
        if self.dataset_version <= 0:
            raise ValueError("dataset_version must be positive")
        _require_digest(
            self.dataset_records_sha256, field_name="dataset_records_sha256"
        )
        require_non_empty_items(
            self.protected_group_ids, field_name="protected_group_ids"
        )
        if len(set(self.protected_group_ids)) != len(self.protected_group_ids):
            raise ValueError("protected_group_ids must be unique")
        if self.prompt.mode is not PromptMode.APPLY_FEEDBACK:
            raise ValueError("baseline case must derive from an apply-feedback prompt")
        if self.prompt.analyst_feedback is None:
            raise ValueError("baseline case requires reviewed current feedback")


@dataclass(frozen=True, slots=True)
class RawGenerationArtifact:
    """Exact provider response committed before parsing or execution."""

    schema_version: int
    artifact_kind: str
    recorded_at_utc: str
    run_id: str
    method: BaselineMethod
    case_id: str
    source_record_id: str
    source_feedback_episode_id: str
    split: DatasetSplit
    protected_group_ids: tuple[str, ...]
    generation_policy_id: str
    generation_policy_version: int
    generation_config_sha256: str
    model: ModelDescriptor
    request: GenerationRequest
    result: GenerationResult
    raw_response_sha256: str
    retrieval: RetrievalTrace = field(default_factory=RetrievalTrace.disabled)
    native_evaluation: NativeEvaluationContext | None = None
    dataset_id: str | None = None
    dataset_version: int | None = None
    dataset_records_sha256: str | None = None

    def __post_init__(self) -> None:
        if (
            self.schema_version not in {1, 2}
            or self.artifact_kind != "raw_model_output"
        ):
            raise ValueError("raw generation artifact identity is unsupported")
        for field_name in (
            "recorded_at_utc",
            "run_id",
            "case_id",
            "source_record_id",
            "source_feedback_episode_id",
            "generation_policy_id",
        ):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        try:
            recorded_at = datetime.fromisoformat(
                self.recorded_at_utc.replace("Z", "+00:00")
            )
            require_utc(recorded_at, field_name="recorded_at_utc")
        except ValueError as error:
            raise ValueError(f"invalid recorded_at_utc: {error}") from error
        require_non_empty_items(
            self.protected_group_ids, field_name="protected_group_ids"
        )
        if self.generation_policy_version <= 0:
            raise ValueError("generation_policy_version must be positive")
        _require_digest(
            self.generation_config_sha256, field_name="generation_config_sha256"
        )
        _require_digest(self.raw_response_sha256, field_name="raw_response_sha256")
        _validate_retrieval_disposition(
            schema_version=self.schema_version,
            method=self.method,
            retrieval=self.retrieval,
        )
        if self.schema_version == 1 and self.native_evaluation is not None:
            raise ValueError("legacy raw schema cannot contain native evaluation")
        dataset_values = (
            self.dataset_id,
            self.dataset_version,
            self.dataset_records_sha256,
        )
        if self.schema_version == 1:
            if any(value is not None for value in dataset_values):
                raise ValueError("legacy raw schema cannot contain dataset manifest")
        else:
            if any(value is None for value in dataset_values):
                raise ValueError("v2 raw schema requires complete dataset manifest")
            if not isinstance(self.dataset_id, str):
                raise ValueError("dataset_id must be present")
            require_non_empty(self.dataset_id, field_name="dataset_id")
            if not isinstance(self.dataset_version, int) or self.dataset_version <= 0:
                raise ValueError("dataset_version must be positive")
            if not isinstance(self.dataset_records_sha256, str):
                raise ValueError("dataset_records_sha256 must be present")
            _require_digest(
                self.dataset_records_sha256, field_name="dataset_records_sha256"
            )


@dataclass(frozen=True, slots=True)
class RawOutputReference:
    """Verified immutable location of one recorded provider output."""

    artifact_id: str
    relative_path: PurePosixPath
    artifact_sha256: str
    raw_response_sha256: str

    def __post_init__(self) -> None:
        require_non_empty(self.artifact_id, field_name="artifact_id")
        if self.relative_path.is_absolute() or ".." in self.relative_path.parts:
            raise ValueError("relative_path must remain inside the output root")
        if not self.relative_path.parts or self.relative_path == PurePosixPath("."):
            raise ValueError("relative_path must identify an artifact")
        _require_digest(self.artifact_sha256, field_name="artifact_sha256")
        _require_digest(self.raw_response_sha256, field_name="raw_response_sha256")


@dataclass(frozen=True, slots=True)
class BaselineManifestReference:
    """Verified immutable location of one complete baseline run manifest."""

    manifest_id: str
    relative_path: PurePosixPath
    manifest_sha256: str

    def __post_init__(self) -> None:
        require_non_empty(self.manifest_id, field_name="manifest_id")
        if self.relative_path.is_absolute() or ".." in self.relative_path.parts:
            raise ValueError("relative_path must remain inside the output root")
        if not self.relative_path.parts or self.relative_path == PurePosixPath("."):
            raise ValueError("relative_path must identify a manifest")
        _require_digest(self.manifest_sha256, field_name="manifest_sha256")


@dataclass(frozen=True, slots=True)
class CandidateExecutionResult:
    """Normalized execution disposition without private labels or result rows."""

    query_sha256: str
    static_valid: bool
    executed: bool
    backend_request_id: str | None
    error_code: str | None
    error_message: str | None

    def __post_init__(self) -> None:
        _require_digest(self.query_sha256, field_name="query_sha256")
        if self.backend_request_id is not None:
            require_non_empty(self.backend_request_id, field_name="backend_request_id")
        errors = (self.error_code, self.error_message)
        if self.executed:
            if not self.static_valid or any(item is not None for item in errors):
                raise ValueError(
                    "successful execution cannot contain validation errors"
                )
        elif all(item is None for item in errors):
            raise ValueError("non-execution requires an error code and message")
        elif any(item is None for item in errors):
            raise ValueError("execution error code and message must appear together")


class CandidateExecutionError(RuntimeError):
    """Normalized exception for an injected candidate executor."""

    code: str
    static_valid: bool

    def __init__(self, code: str, message: str, *, static_valid: bool) -> None:
        require_non_empty(code, field_name="code")
        require_non_empty(message, field_name="message")
        super().__init__(message)
        self.code = code
        self.static_valid = static_valid


@dataclass(frozen=True, slots=True)
class NativeEvaluationContext:
    """Public causal native-execution settings shared across baseline methods."""

    evaluator_id: str
    evaluator_version: int
    backend_id: str
    database: str
    analysis_start_utc: str
    analysis_end_utc: str
    causal_time_policy_id: str
    performance_benchmark: bool
    hidden_labels_available_to_model: bool

    def __post_init__(self) -> None:
        for field_name in (
            "evaluator_id",
            "backend_id",
            "database",
            "causal_time_policy_id",
        ):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        if self.evaluator_version <= 0:
            raise ValueError("evaluator_version must be positive")
        try:
            analysis_start = datetime.fromisoformat(
                self.analysis_start_utc.replace("Z", "+00:00")
            )
            analysis_end = datetime.fromisoformat(
                self.analysis_end_utc.replace("Z", "+00:00")
            )
            require_utc(analysis_start, field_name="analysis_start_utc")
            require_utc(analysis_end, field_name="analysis_end_utc")
        except ValueError as error:
            raise ValueError(f"invalid native evaluation time: {error}") from error
        if analysis_start >= analysis_end:
            raise ValueError("native evaluation interval must be non-empty half-open")
        if self.causal_time_policy_id != "event-time-half-open-ingestion-cutoff-v1":
            raise ValueError("native causal-time policy is unsupported")
        if self.performance_benchmark:
            raise ValueError("native candidate evaluation is correctness-only")
        if self.hidden_labels_available_to_model:
            raise ValueError("hidden labels cannot be available to the model")


class CandidateExecutor(Protocol):
    """Narrow evaluator boundary invoked only after raw output persistence."""

    def describe(self) -> NativeEvaluationContext:
        """Return immutable public execution context for the run manifest."""

    def execute(
        self, query: str, *, timeout_seconds: float
    ) -> CandidateExecutionResult:
        """Validate and execute one extracted candidate with a fixed timeout."""


@dataclass(frozen=True, slots=True)
class BaselineAttempt:
    """Machine-readable outcome for one candidate/retry invocation."""

    candidate_number: int
    retry_number: int
    generation_seed: int
    status: AttemptStatus
    input_token_count: int | None
    raw_output: RawOutputReference | None
    parsed_output: StructuredModelOutput | None
    parse_error_code: str | None
    parse_error_message: str | None
    provider_error_code: str | None
    provider_error_message: str | None
    execution: CandidateExecutionResult | None

    def __post_init__(self) -> None:
        if min(self.candidate_number, self.retry_number, self.generation_seed) < 0:
            raise ValueError("attempt ordinals and seed must be non-negative")
        if self.input_token_count is not None and self.input_token_count < 0:
            raise ValueError("input_token_count must be non-negative")
        parse_error = (self.parse_error_code, self.parse_error_message)
        provider_error = (self.provider_error_code, self.provider_error_message)
        if any(item is None for item in parse_error) and any(
            item is not None for item in parse_error
        ):
            raise ValueError("parse error code and message must appear together")
        if any(item is None for item in provider_error) and any(
            item is not None for item in provider_error
        ):
            raise ValueError("provider error code and message must appear together")
        if self.status is AttemptStatus.PREFLIGHT_ERROR:
            if self.raw_output is not None or self.parsed_output is not None:
                raise ValueError("preflight failures cannot contain model output")
            if all(item is None for item in provider_error):
                raise ValueError("preflight failures require normalized error details")
            if any(item is not None for item in parse_error):
                raise ValueError("preflight failures cannot contain parse errors")
            if self.execution is not None:
                raise ValueError("preflight failures cannot contain execution")
        elif self.status is AttemptStatus.PROVIDER_ERROR:
            if self.parsed_output is not None:
                raise ValueError("provider failures cannot contain parsed output")
            if all(item is None for item in provider_error):
                raise ValueError("provider failures require normalized error details")
            if any(item is not None for item in parse_error):
                raise ValueError("provider failures cannot contain parse errors")
            if self.execution is not None:
                raise ValueError("provider failures cannot contain execution")
        elif self.status is AttemptStatus.PARSE_ERROR:
            if self.raw_output is None or all(item is None for item in parse_error):
                raise ValueError("parse failure requires raw output and parse error")
            if self.parsed_output is not None or self.execution is not None:
                raise ValueError("parse failure cannot contain parsed execution")
            if any(item is not None for item in provider_error):
                raise ValueError("parse failures cannot contain provider errors")
        else:
            if self.raw_output is None or self.parsed_output is None:
                raise ValueError("parsed attempts require raw and structured output")
            if any(item is not None for item in (*parse_error, *provider_error)):
                raise ValueError("successful parse cannot retain parse/provider errors")
            if self.status in {
                AttemptStatus.ABSTAINED,
                AttemptStatus.PARSED_NOT_EXECUTED,
            }:
                if self.execution is not None:
                    raise ValueError("non-executed status cannot contain execution")
            elif self.execution is None:
                raise ValueError("execution statuses require an execution result")
            execution = self.execution
            if execution is not None:
                if execution.query_sha256 != self.parsed_output.revised_query_sha256:
                    raise ValueError("execution query hash differs from parsed output")
                if self.status is AttemptStatus.EXECUTED and not execution.executed:
                    raise ValueError("executed status requires successful execution")
                if self.status is AttemptStatus.EXECUTION_ERROR and execution.executed:
                    raise ValueError("execution_error status requires failed execution")
        if self.parsed_output is not None:
            if (
                self.status is AttemptStatus.ABSTAINED
                and not self.parsed_output.abstain
            ):
                raise ValueError("abstained status requires an abstention output")
            if (
                self.status is not AttemptStatus.ABSTAINED
                and self.parsed_output.abstain
            ):
                raise ValueError("only abstained status may contain abstention output")


@dataclass(frozen=True, slots=True)
class BaselineRunRecord:
    """Complete per-method run manifest for one public baseline case."""

    schema_version: int
    run_id: str
    method: BaselineMethod
    case_id: str
    source_record_id: str
    source_feedback_episode_id: str
    dataset_id: str
    dataset_version: int
    split: DatasetSplit
    source_scenario_family: str
    mutation_code: str
    protected_group_ids: tuple[str, ...]
    generation_policy_id: str
    generation_policy_version: int
    generation_config_sha256: str
    response_schema_id: str
    generation_seed: int
    candidate_count: int
    provider_retry_count: int
    syntax_repair_attempts: int
    temperature: float
    top_p: float
    do_sample: bool
    max_input_tokens: int
    max_output_tokens: int
    thinking_enabled: bool
    execution_timeout_seconds: float
    selection_policy_id: str
    selection_order: tuple[str, ...]
    model: ModelDescriptor
    attempts: tuple[BaselineAttempt, ...]
    retrieval: RetrievalTrace = field(default_factory=RetrievalTrace.disabled)
    native_evaluation: NativeEvaluationContext | None = None
    dataset_records_sha256: str | None = None

    def __post_init__(self) -> None:
        if self.schema_version not in {1, 2}:
            raise ValueError("baseline run schema_version must be 1 or 2")
        for field_name in (
            "run_id",
            "case_id",
            "source_record_id",
            "source_feedback_episode_id",
            "dataset_id",
            "source_scenario_family",
            "mutation_code",
            "generation_policy_id",
            "response_schema_id",
            "selection_policy_id",
        ):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        if (
            min(
                self.dataset_version,
                self.generation_policy_version,
                self.candidate_count,
                self.max_input_tokens,
                self.max_output_tokens,
            )
            <= 0
        ):
            raise ValueError(
                "run versions, candidates, and token budget must be positive"
            )
        if self.provider_retry_count < 0 or self.syntax_repair_attempts != 0:
            raise ValueError("run retry or repair budget is unsupported")
        if self.response_schema_id != "cvf-iotql-model-output-v1":
            raise ValueError("baseline run response schema is unsupported")
        if self.generation_seed < 0:
            raise ValueError("generation_seed must be non-negative")
        DecodingConfig(
            temperature=self.temperature,
            top_p=self.top_p,
            do_sample=self.do_sample,
            max_output_tokens=self.max_output_tokens,
        )
        if self.thinking_enabled:
            raise ValueError("baseline run cannot enable thinking")
        if self.execution_timeout_seconds <= 0:
            raise ValueError("execution_timeout_seconds must be positive")
        require_non_empty_items(self.selection_order, field_name="selection_order")
        if len(set(self.selection_order)) != len(self.selection_order):
            raise ValueError("selection_order must be unique")
        _require_digest(
            self.generation_config_sha256, field_name="generation_config_sha256"
        )
        require_non_empty_items(
            self.protected_group_ids, field_name="protected_group_ids"
        )
        if not self.attempts:
            raise ValueError("baseline run must retain at least one attempt")
        candidates = {attempt.candidate_number for attempt in self.attempts}
        if candidates != set(range(self.candidate_count)):
            raise ValueError("attempts must cover every configured candidate")
        for candidate in candidates:
            candidate_attempts = tuple(
                attempt
                for attempt in self.attempts
                if attempt.candidate_number == candidate
            )
            retries = tuple(attempt.retry_number for attempt in candidate_attempts)
            if retries != tuple(range(len(retries))):
                raise ValueError("candidate retries must be contiguous from zero")
            if retries[-1] > self.provider_retry_count:
                raise ValueError("attempt exceeds configured provider retry budget")
            if any(
                attempt.generation_seed != self.generation_seed + candidate
                for attempt in candidate_attempts
            ):
                raise ValueError("attempt seed differs from frozen candidate seed")
        _validate_retrieval_disposition(
            schema_version=self.schema_version,
            method=self.method,
            retrieval=self.retrieval,
        )
        if self.schema_version == 1 and self.native_evaluation is not None:
            raise ValueError("legacy run schema cannot contain native evaluation")
        if self.schema_version == 1:
            if self.dataset_records_sha256 is not None:
                raise ValueError(
                    "legacy run schema cannot contain dataset records hash"
                )
        else:
            if self.dataset_records_sha256 is None:
                raise ValueError("v2 run schema requires dataset records hash")
            _require_digest(
                self.dataset_records_sha256, field_name="dataset_records_sha256"
            )
        if (
            self.schema_version == 2
            and any(attempt.execution is not None for attempt in self.attempts)
            and self.native_evaluation is None
        ):
            raise ValueError("executed attempts require native evaluation context")


@dataclass(frozen=True, slots=True)
class BaselineSuiteOutput:
    """One method result paired with its immutable complete manifest."""

    record: BaselineRunRecord
    manifest: BaselineManifestReference

    def __post_init__(self) -> None:
        expected_id = (
            f"manifest-{self.record.run_id}-{self.record.method.value}-"
            f"{self.record.case_id}"
        )
        if self.manifest.manifest_id != expected_id:
            raise ValueError("manifest reference identity differs from run record")


def _validate_retrieval_disposition(
    *,
    schema_version: int,
    method: BaselineMethod,
    retrieval: RetrievalTrace,
) -> None:
    if schema_version == 1:
        if method is BaselineMethod.RAG or retrieval.enabled:
            raise ValueError("legacy baseline schema cannot contain RAG retrieval")
        return
    if method is BaselineMethod.RAG:
        if not retrieval.enabled:
            raise ValueError("RAG baseline records require enabled retrieval")
    elif retrieval.enabled:
        raise ValueError("non-RAG baseline records cannot contain retrieval hits")


def _require_digest(value: str, *, field_name: str) -> None:
    if len(value) != 64 or any(
        character not in "0123456789abcdef" for character in value
    ):
        raise ValueError(f"{field_name} must be a lowercase SHA-256 digest")
