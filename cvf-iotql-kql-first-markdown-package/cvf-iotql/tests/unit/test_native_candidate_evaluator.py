"""Shared native candidate-evaluator tests without Kusto or Docker."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

import pytest

from cvf_iotql.backends.base import (
    BackendError,
    BackendErrorCode,
    QueryResult,
    ValidationIssue,
    ValidationResult,
)
from cvf_iotql.baselines import NativeCandidateEvaluator
from tests.unit._baseline_fakes import VALID_QUERY

START = datetime(2026, 1, 1, tzinfo=UTC)
END = START + timedelta(hours=1)


@dataclass
class FakeNativeBackend:
    validation: ValidationResult = field(
        default_factory=lambda: ValidationResult(valid=True)
    )
    failure: BackendError | None = None
    rows: tuple[Mapping[str, object], ...] = field(
        default_factory=lambda: ({"Count": 1},)
    )
    calls: list[dict[str, object]] = field(default_factory=list)

    def validate(self, query: str) -> ValidationResult:
        self.calls.append({"operation": "validate", "query": query})
        return self.validation

    def execute(
        self,
        query: str,
        *,
        database: str | None = None,
        timeout_seconds: float | None = None,
        analysis_start: datetime | None = None,
        analysis_end: datetime | None = None,
    ) -> QueryResult:
        self.calls.append(
            {
                "operation": "execute",
                "query": query,
                "database": database,
                "timeout_seconds": timeout_seconds,
                "analysis_start": analysis_start,
                "analysis_end": analysis_end,
            }
        )
        if self.failure is not None:
            raise self.failure
        return QueryResult(
            columns=("Count",), rows=self.rows, request_id="native-request-1"
        )


def _evaluator(backend: FakeNativeBackend) -> NativeCandidateEvaluator:
    return NativeCandidateEvaluator(
        backend,
        backend_id="kusto-emulator",
        database="PilotEvaluation",
        analysis_start=START,
        analysis_end=END,
    )


def test_native_evaluator_forwards_fixed_timeout_and_causal_bounds() -> None:
    backend = FakeNativeBackend()
    evaluator = _evaluator(backend)

    result = evaluator.execute(VALID_QUERY, timeout_seconds=30.0)

    assert result.executed is True
    assert result.backend_request_id == "native-request-1"
    assert result.error_code is None
    assert backend.calls[-1] == {
        "operation": "execute",
        "query": VALID_QUERY,
        "database": "PilotEvaluation",
        "timeout_seconds": 30.0,
        "analysis_start": START,
        "analysis_end": END,
    }
    context = evaluator.describe()
    assert context.analysis_start_utc == "2026-01-01T00:00:00Z"
    assert context.analysis_end_utc == "2026-01-01T01:00:00Z"
    assert context.performance_benchmark is False
    assert context.hidden_labels_available_to_model is False


def test_native_evaluator_stops_on_static_validation_failure() -> None:
    backend = FakeNativeBackend(
        validation=ValidationResult(
            valid=False,
            issues=(ValidationIssue(code="unsafe", message="unsafe operator"),),
        )
    )

    result = _evaluator(backend).execute(VALID_QUERY, timeout_seconds=30.0)

    assert result.static_valid is False
    assert result.executed is False
    assert result.error_code == "validation"
    assert result.error_message == "unsafe: unsafe operator"
    assert [call["operation"] for call in backend.calls] == ["validate"]


def test_native_evaluator_normalizes_backend_failure_without_rows() -> None:
    backend = FakeNativeBackend(
        failure=BackendError(
            BackendErrorCode.TIMEOUT,
            "synthetic timeout",
            retryable=True,
        )
    )

    result = _evaluator(backend).execute(VALID_QUERY, timeout_seconds=30.0)

    assert result.static_valid is True
    assert result.executed is False
    assert result.backend_request_id is None
    assert result.error_code == "timeout"
    assert result.error_message == "synthetic timeout"
    assert not hasattr(result, "rows")


def test_native_evaluator_rejects_empty_or_non_utc_causal_window() -> None:
    backend = FakeNativeBackend()

    with pytest.raises(ValueError, match="non-empty and half-open"):
        NativeCandidateEvaluator(
            backend,
            backend_id="kusto-emulator",
            database="PilotEvaluation",
            analysis_start=START,
            analysis_end=START,
        )
    with pytest.raises(ValueError, match="timezone-aware and normalized to UTC"):
        NativeCandidateEvaluator(
            backend,
            backend_id="kusto-emulator",
            database="PilotEvaluation",
            analysis_start=START.replace(tzinfo=None),
            analysis_end=END.replace(tzinfo=None),
        )
