"""Unit tests for validity-first causal replay and perturbation auditing."""

from __future__ import annotations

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
from cvf_iotql.domain import QueryArtifact
from cvf_iotql.evaluation import (
    QueryOutputEnvelope,
    canonical_result_sha256,
    execute_causal_replay,
    load_evaluation_policy,
    run_post_cutoff_perturbation_audit,
)

BASE = datetime(2026, 1, 14, 10, 0, tzinfo=UTC)
POLICY = load_evaluation_policy()


@dataclass
class FakeBackend:
    """Dependency-injected backend with observable calls."""

    validation: ValidationResult = field(
        default_factory=lambda: ValidationResult(valid=True)
    )
    error: BackendError | None = None
    execute_calls: int = 0
    last_timeout: float | None = None
    last_start: datetime | None = None
    last_end: datetime | None = None

    def validate(self, query: str) -> ValidationResult:
        assert query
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
        assert query and database
        self.execute_calls += 1
        self.last_timeout = timeout_seconds
        self.last_start = analysis_start
        self.last_end = analysis_end
        if self.error is not None:
            raise self.error
        return _result(1, request_id=f"request-{self.execute_calls}")


def _artifact(artifact_id: str = "query-a") -> QueryArtifact:
    return QueryArtifact(
        artifact_id=artifact_id,
        backend="kql",
        query_text="IoTTelemetry | count",
        schema_profile="adx-iot-telemetry-v1",
    )


def _result(value: int, *, request_id: str = "request-a") -> QueryResult:
    return QueryResult(
        columns=("Value",), rows=({"Value": value},), request_id=request_id
    )


def test_causal_replay_passes_explicit_bounds_and_frozen_timeout() -> None:
    backend = FakeBackend()
    attempt = execute_causal_replay(
        backend,
        QueryOutputEnvelope(artifacts=(_artifact(),)),
        database="database-a",
        analysis_start=BASE,
        analysis_end=BASE + timedelta(minutes=30),
        policy=POLICY,
    )

    assert attempt.output_envelope_valid
    assert attempt.static_policy_valid
    assert attempt.query_valid
    assert attempt.execution_valid
    assert attempt.causal_bounds_valid
    assert backend.execute_calls == 1
    assert backend.last_timeout == POLICY.execution_timeout_seconds
    assert backend.last_start == BASE
    assert backend.last_end == BASE + timedelta(minutes=30)


def test_invalid_envelope_and_missing_bounds_fail_before_execution() -> None:
    backend = FakeBackend()
    invalid_envelope = execute_causal_replay(
        backend,
        QueryOutputEnvelope(artifacts=(_artifact("a"), _artifact("b"))),
        database="database-a",
        analysis_start=BASE,
        analysis_end=BASE + timedelta(minutes=30),
        policy=POLICY,
    )
    assert not invalid_envelope.output_envelope_valid
    assert invalid_envelope.error_category == "output_envelope"
    assert backend.execute_calls == 0

    missing_bounds = execute_causal_replay(
        backend,
        QueryOutputEnvelope(artifacts=(_artifact(),)),
        database="database-a",
        analysis_start=BASE,
        analysis_end=None,
        policy=POLICY,
    )
    assert not missing_bounds.causal_bounds_valid
    assert missing_bounds.error_category == "causal_bounds"
    assert backend.execute_calls == 0


def test_static_policy_failure_prevents_native_execution() -> None:
    backend = FakeBackend(
        validation=ValidationResult(
            valid=False,
            issues=(ValidationIssue("hidden", "hidden label reference"),),
        )
    )
    attempt = execute_causal_replay(
        backend,
        QueryOutputEnvelope(artifacts=(_artifact(),)),
        database="database-a",
        analysis_start=BASE,
        analysis_end=BASE + timedelta(minutes=30),
        policy=POLICY,
    )

    assert not attempt.static_policy_valid
    assert not attempt.query_valid
    assert not attempt.execution_valid
    assert backend.execute_calls == 0


@pytest.mark.parametrize(
    ("code", "query_valid"),
    [
        (BackendErrorCode.QUERY_ERROR, False),
        (BackendErrorCode.TIMEOUT, True),
        (BackendErrorCode.UNAVAILABLE, True),
    ],
)
def test_native_errors_are_normalized_without_behavioral_result(
    code: BackendErrorCode, query_valid: bool
) -> None:
    backend = FakeBackend(error=BackendError(code, "native failure"))
    attempt = execute_causal_replay(
        backend,
        QueryOutputEnvelope(artifacts=(_artifact(),)),
        database="database-a",
        analysis_start=BASE,
        analysis_end=BASE + timedelta(minutes=30),
        policy=POLICY,
    )

    assert attempt.query_valid is query_valid
    assert not attempt.execution_valid
    assert attempt.result is None
    assert attempt.error_category == code.value


def test_meaningful_post_cutoff_perturbation_passes_only_causal_invariance() -> None:
    state = {"perturbed": False, "apply_count": 0}

    def causal() -> QueryResult:
        return _result(1, request_id="causal-changing-request-id")

    def retrospective() -> QueryResult:
        return _result(2 if state["perturbed"] else 1)

    def perturb() -> None:
        state["perturbed"] = True
        state["apply_count"] += 1

    audit = run_post_cutoff_perturbation_audit(
        execute_causal=causal,
        execute_retrospective_control=retrospective,
        apply_perturbation=perturb,
        perturbation_event_times=(BASE + timedelta(minutes=31),),
        analysis_start=BASE,
        analysis_end=BASE + timedelta(minutes=30),
    )

    assert audit.passed
    assert audit.causal_result_unchanged
    assert audit.retrospective_control_changed
    assert state["apply_count"] == 1


@pytest.mark.parametrize(
    ("causal_changes", "control_changes"), [(True, True), (False, False)]
)
def test_perturbation_audit_rejects_leakage_or_inert_control(
    causal_changes: bool, control_changes: bool
) -> None:
    state = {"perturbed": False}

    def causal() -> QueryResult:
        value = 2 if state["perturbed"] and causal_changes else 1
        return _result(value)

    def retrospective() -> QueryResult:
        value = 2 if state["perturbed"] and control_changes else 1
        return _result(value)

    def perturb() -> None:
        state["perturbed"] = True

    audit = run_post_cutoff_perturbation_audit(
        execute_causal=causal,
        execute_retrospective_control=retrospective,
        apply_perturbation=perturb,
        perturbation_event_times=(BASE + timedelta(minutes=31),),
        analysis_start=BASE,
        analysis_end=BASE + timedelta(minutes=30),
    )

    assert not audit.passed


def test_perturbation_at_cutoff_is_not_post_cutoff() -> None:
    with pytest.raises(ValueError, match="strictly post-cutoff"):
        run_post_cutoff_perturbation_audit(
            execute_causal=lambda: _result(1),
            execute_retrospective_control=lambda: _result(1),
            apply_perturbation=lambda: None,
            perturbation_event_times=(BASE + timedelta(minutes=30),),
            analysis_start=BASE,
            analysis_end=BASE + timedelta(minutes=30),
        )


def test_result_hash_ignores_request_id_and_row_order() -> None:
    first = QueryResult(
        columns=("Value",),
        rows=({"Value": 1}, {"Value": 2}),
        request_id="request-a",
    )
    second = QueryResult(
        columns=("Value",),
        rows=({"Value": 2}, {"Value": 1}),
        request_id="request-b",
    )

    assert canonical_result_sha256(first) == canonical_result_sha256(second)
