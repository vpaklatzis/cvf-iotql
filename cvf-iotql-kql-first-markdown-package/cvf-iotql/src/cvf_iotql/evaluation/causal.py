"""Validity-first causal execution and post-cutoff perturbation auditing."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Protocol

from cvf_iotql.backends.base import (
    BackendError,
    BackendErrorCode,
    QueryResult,
    ValidationResult,
)
from cvf_iotql.domain import QueryArtifact
from cvf_iotql.domain._validation import require_half_open_interval
from cvf_iotql.evaluation.models import CausalAuditRecord
from cvf_iotql.evaluation.policy import EvaluationPolicy


class CausalBackend(Protocol):
    """Backend behavior required by validity-first causal replay."""

    def validate(self, query: str) -> ValidationResult: ...

    def execute(
        self,
        query: str,
        *,
        database: str | None = None,
        timeout_seconds: float | None = None,
        analysis_start: datetime | None = None,
        analysis_end: datetime | None = None,
    ) -> QueryResult: ...


@dataclass(frozen=True, slots=True)
class QueryOutputEnvelope:
    """Provider-neutral structured-output gate without model integration."""

    artifacts: tuple[QueryArtifact, ...]
    structured_output_valid: bool = True
    required_fields_present: bool = True
    issues: tuple[str, ...] = ()

    @property
    def valid(self) -> bool:
        """Require valid structure, required fields, and exactly one artifact."""
        return (
            self.structured_output_valid
            and self.required_fields_present
            and len(self.artifacts) == 1
            and not self.issues
        )


@dataclass(frozen=True, slots=True)
class ExecutionAttempt:
    """Normalized result of output, static, native, and causal execution gates."""

    query_artifact_id: str | None
    query_sha256: str | None
    output_envelope_valid: bool
    static_policy_valid: bool
    query_valid: bool
    execution_valid: bool
    causal_bounds_valid: bool
    analysis_start: datetime | None
    analysis_end: datetime | None
    result: QueryResult | None
    error_category: str | None
    issues: tuple[str, ...]

    def __post_init__(self) -> None:
        if self.execution_valid and not self.query_valid:
            raise ValueError("execution_valid requires query_valid")
        if self.execution_valid is not (self.result is not None):
            raise ValueError("result presence must equal execution_valid")
        if self.query_artifact_id is None and self.query_sha256 is not None:
            raise ValueError("query_sha256 requires a query artifact")


def execute_causal_replay(
    backend: CausalBackend,
    envelope: QueryOutputEnvelope,
    *,
    database: str,
    analysis_start: datetime | None,
    analysis_end: datetime | None,
    policy: EvaluationPolicy,
) -> ExecutionAttempt:
    """Run one candidate through envelope, static, native, and cutoff gates."""
    issues = list(envelope.issues)
    if len(envelope.artifacts) != 1:
        issues.append("output envelope must contain exactly one query artifact")
    if not envelope.structured_output_valid:
        issues.append("output envelope is not valid structured output")
    if not envelope.required_fields_present:
        issues.append("output envelope is missing required fields")
    if not envelope.valid:
        return ExecutionAttempt(
            query_artifact_id=None,
            query_sha256=None,
            output_envelope_valid=False,
            static_policy_valid=False,
            query_valid=False,
            execution_valid=False,
            causal_bounds_valid=False,
            analysis_start=analysis_start,
            analysis_end=analysis_end,
            result=None,
            error_category="output_envelope",
            issues=tuple(dict.fromkeys(issues)),
        )

    artifact = envelope.artifacts[0]
    query_sha256 = hashlib.sha256(artifact.query_text.encode("utf-8")).hexdigest()
    bounds_valid, bounds_issue = _validate_bounds(analysis_start, analysis_end)
    if not bounds_valid:
        return ExecutionAttempt(
            query_artifact_id=artifact.artifact_id,
            query_sha256=query_sha256,
            output_envelope_valid=True,
            static_policy_valid=False,
            query_valid=False,
            execution_valid=False,
            causal_bounds_valid=False,
            analysis_start=analysis_start,
            analysis_end=analysis_end,
            result=None,
            error_category="causal_bounds",
            issues=(bounds_issue,),
        )

    validation = backend.validate(artifact.query_text)
    if not validation.valid:
        return ExecutionAttempt(
            query_artifact_id=artifact.artifact_id,
            query_sha256=query_sha256,
            output_envelope_valid=True,
            static_policy_valid=False,
            query_valid=False,
            execution_valid=False,
            causal_bounds_valid=True,
            analysis_start=analysis_start,
            analysis_end=analysis_end,
            result=None,
            error_category="static_policy",
            issues=tuple(issue.message for issue in validation.issues),
        )
    try:
        result = backend.execute(
            artifact.query_text,
            database=database,
            timeout_seconds=policy.execution_timeout_seconds,
            analysis_start=analysis_start,
            analysis_end=analysis_end,
        )
    except BackendError as error:
        native_query_valid = error.code not in {
            BackendErrorCode.QUERY_ERROR,
            BackendErrorCode.VALIDATION,
        }
        return ExecutionAttempt(
            query_artifact_id=artifact.artifact_id,
            query_sha256=query_sha256,
            output_envelope_valid=True,
            static_policy_valid=True,
            query_valid=native_query_valid,
            execution_valid=False,
            causal_bounds_valid=True,
            analysis_start=analysis_start,
            analysis_end=analysis_end,
            result=None,
            error_category=error.code.value,
            issues=(str(error),),
        )
    return ExecutionAttempt(
        query_artifact_id=artifact.artifact_id,
        query_sha256=query_sha256,
        output_envelope_valid=True,
        static_policy_valid=True,
        query_valid=True,
        execution_valid=True,
        causal_bounds_valid=True,
        analysis_start=analysis_start,
        analysis_end=analysis_end,
        result=result,
        error_category=None,
        issues=(),
    )


def run_post_cutoff_perturbation_audit(
    *,
    execute_causal: Callable[[], QueryResult],
    execute_retrospective_control: Callable[[], QueryResult],
    apply_perturbation: Callable[[], None],
    perturbation_event_times: tuple[datetime, ...],
    analysis_start: datetime,
    analysis_end: datetime,
) -> CausalAuditRecord:
    """Require causal invariance and a changing retrospective control."""
    require_half_open_interval(
        analysis_start,
        analysis_end,
        start_name="analysis_start",
        end_name="analysis_end",
    )
    if not perturbation_event_times:
        raise ValueError("post-cutoff perturbation must contain at least one event")
    earliest = min(perturbation_event_times)
    if earliest <= analysis_end:
        raise ValueError("every perturbation event must be strictly post-cutoff")
    if any(timestamp <= analysis_end for timestamp in perturbation_event_times):
        raise ValueError("every perturbation event must be strictly post-cutoff")

    baseline_causal = canonical_result_sha256(execute_causal())
    baseline_retrospective = canonical_result_sha256(execute_retrospective_control())
    apply_perturbation()
    perturbed_causal = canonical_result_sha256(execute_causal())
    perturbed_retrospective = canonical_result_sha256(execute_retrospective_control())
    causal_unchanged = baseline_causal == perturbed_causal
    control_changed = baseline_retrospective != perturbed_retrospective
    return CausalAuditRecord(
        analysis_start=analysis_start,
        analysis_end=analysis_end,
        earliest_perturbation_time=earliest,
        baseline_causal_sha256=baseline_causal,
        perturbed_causal_sha256=perturbed_causal,
        baseline_retrospective_sha256=baseline_retrospective,
        perturbed_retrospective_sha256=perturbed_retrospective,
        causal_result_unchanged=causal_unchanged,
        retrospective_control_changed=control_changed,
        passed=causal_unchanged and control_changed,
    )


def canonical_result_sha256(result: QueryResult) -> str:
    """Hash semantic columns and rows while ignoring backend request identity."""
    row_payloads = [
        json.dumps(
            _json_value(dict(row)),
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        )
        for row in result.rows
    ]
    payload = {
        "columns": list(result.columns),
        "rows": [json.loads(value) for value in sorted(row_payloads)],
    }
    encoded = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _validate_bounds(
    analysis_start: datetime | None, analysis_end: datetime | None
) -> tuple[bool, str]:
    if analysis_start is None or analysis_end is None:
        return False, "causal replay requires analysis_start and analysis_end"
    try:
        require_half_open_interval(
            analysis_start,
            analysis_end,
            start_name="analysis_start",
            end_name="analysis_end",
        )
    except ValueError as error:
        return False, str(error)
    return True, ""


def _json_value(value: object) -> object:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, datetime):
        return value.isoformat(timespec="microseconds").replace("+00:00", "Z")
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Mapping):
        return {str(key): _json_value(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_json_value(item) for item in value]
    raise TypeError(f"query result contains unsupported value {type(value).__name__}")
