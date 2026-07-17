"""Correctness-only native evaluator shared by all baseline methods."""

from __future__ import annotations

import hashlib
from datetime import datetime
from typing import Protocol

from cvf_iotql.backends.base import (
    BackendError,
    QueryResult,
    ValidationResult,
)
from cvf_iotql.baselines.models import (
    CandidateExecutionResult,
    NativeEvaluationContext,
)
from cvf_iotql.domain._validation import require_non_empty, require_utc


class NativeQueryExecutor(Protocol):
    """The read-only backend methods needed for candidate evaluation."""

    def validate(self, query: str) -> ValidationResult:
        """Apply native static query-policy validation."""

    def execute(
        self,
        query: str,
        *,
        database: str | None = None,
        timeout_seconds: float | None = None,
        analysis_start: datetime | None = None,
        analysis_end: datetime | None = None,
    ) -> QueryResult:
        """Execute one query under explicit causal bounds."""


class NativeCandidateEvaluator:
    """Normalize one backend's validation/execution without returning rows."""

    def __init__(
        self,
        backend: NativeQueryExecutor,
        *,
        backend_id: str,
        database: str,
        analysis_start: datetime,
        analysis_end: datetime,
    ) -> None:
        require_non_empty(backend_id, field_name="backend_id")
        require_non_empty(database, field_name="database")
        require_utc(analysis_start, field_name="analysis_start")
        require_utc(analysis_end, field_name="analysis_end")
        if analysis_start >= analysis_end:
            raise ValueError("analysis interval must be non-empty and half-open")
        self._backend = backend
        self._database = database
        self._analysis_start = analysis_start
        self._analysis_end = analysis_end
        self._context = NativeEvaluationContext(
            evaluator_id="native-candidate-evaluator-v1",
            evaluator_version=1,
            backend_id=backend_id,
            database=database,
            analysis_start_utc=_utc_text(analysis_start),
            analysis_end_utc=_utc_text(analysis_end),
            causal_time_policy_id="event-time-half-open-ingestion-cutoff-v1",
            performance_benchmark=False,
            hidden_labels_available_to_model=False,
        )

    def describe(self) -> NativeEvaluationContext:
        """Return immutable causal settings for every method manifest."""
        return self._context

    def execute(
        self, query: str, *, timeout_seconds: float
    ) -> CandidateExecutionResult:
        """Statically validate, execute causally, and normalize the disposition."""
        query_hash = hashlib.sha256(query.encode("utf-8")).hexdigest()
        validation = self._backend.validate(query)
        if not validation.valid:
            details = "; ".join(
                f"{issue.code}: {issue.message}" for issue in validation.issues
            )
            return CandidateExecutionResult(
                query_sha256=query_hash,
                static_valid=False,
                executed=False,
                backend_request_id=None,
                error_code="validation",
                error_message=details or "static validation failed without details",
            )
        try:
            result = self._backend.execute(
                query,
                database=self._database,
                timeout_seconds=timeout_seconds,
                analysis_start=self._analysis_start,
                analysis_end=self._analysis_end,
            )
        except BackendError as error:
            return CandidateExecutionResult(
                query_sha256=query_hash,
                static_valid=True,
                executed=False,
                backend_request_id=None,
                error_code=error.code.value,
                error_message=str(error),
            )
        return CandidateExecutionResult(
            query_sha256=query_hash,
            static_valid=True,
            executed=True,
            backend_request_id=result.request_id,
            error_code=None,
            error_message=None,
        )


def _utc_text(value: datetime) -> str:
    return value.isoformat().replace("+00:00", "Z")
