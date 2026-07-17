"""Typed baseline cases, artifacts, execution outcomes, and run records."""

from __future__ import annotations

import re
from dataclasses import dataclass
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


class BaselineMethod(StrEnum):
    """The two parameter-frozen Issue 011 research controls."""

    FROZEN = "frozen"
    PROMPT_ONLY = "prompt_only"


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

    def __post_init__(self) -> None:
        if self.schema_version != 1 or self.artifact_kind != "raw_model_output":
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


class CandidateExecutor(Protocol):
    """Narrow evaluator boundary invoked only after raw output persistence."""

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
    """Complete paired-method run record for one public baseline case."""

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

    def __post_init__(self) -> None:
        if self.schema_version != 1:
            raise ValueError("baseline run schema_version must be 1")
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
            retries = tuple(
                attempt.retry_number
                for attempt in self.attempts
                if attempt.candidate_number == candidate
            )
            if retries != tuple(range(len(retries))):
                raise ValueError("candidate retries must be contiguous from zero")
            if retries[-1] > self.provider_retry_count:
                raise ValueError("attempt exceeds configured provider retry budget")


def _require_digest(value: str, *, field_name: str) -> None:
    if len(value) != 64 or any(
        character not in "0123456789abcdef" for character in value
    ):
        raise ValueError(f"{field_name} must be a lowercase SHA-256 digest")
