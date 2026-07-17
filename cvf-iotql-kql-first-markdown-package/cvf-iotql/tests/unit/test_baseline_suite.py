"""Three-method shared-runner, fixed-budget, and manifest tests."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path

import pytest

from cvf_iotql.baselines import (
    AttemptStatus,
    BaselineArtifactError,
    BaselineCase,
    BaselineMethod,
    CandidateExecutionError,
    CandidateExecutionResult,
    LocalBaselineManifestRecorder,
    LocalRawOutputRecorder,
    NativeEvaluationContext,
    build_baseline_cases,
    load_baseline_config,
    load_baseline_run_manifest,
    load_raw_generation_artifact,
    run_baseline_suite,
)
from cvf_iotql.compiler import compile_feedback_dataset, load_compiler_config
from cvf_iotql.retrieval import build_feedback_index, load_retrieval_policy
from tests.unit._baseline_fakes import (
    VALID_OUTPUT,
    DeterministicMockProvider,
    ScriptedProvider,
    scripted_outputs,
)

FIXED_NOW = datetime(2026, 7, 17, 12, 0, tzinfo=UTC)


@dataclass
class DeterministicCandidateExecutor:
    fail_on_calls: set[int] = field(default_factory=set)
    calls: list[tuple[str, float]] = field(default_factory=list)

    def describe(self) -> NativeEvaluationContext:
        return NativeEvaluationContext(
            evaluator_id="deterministic-suite-evaluator",
            evaluator_version=1,
            backend_id="synthetic-kql-backend",
            database="PilotEvaluation",
            analysis_start_utc="2026-01-01T00:00:00Z",
            analysis_end_utc="2026-01-01T01:00:00Z",
            causal_time_policy_id="event-time-half-open-ingestion-cutoff-v1",
            performance_benchmark=False,
            hidden_labels_available_to_model=False,
        )

    def execute(
        self, query: str, *, timeout_seconds: float
    ) -> CandidateExecutionResult:
        call_number = len(self.calls) + 1
        self.calls.append((query, timeout_seconds))
        if call_number in self.fail_on_calls:
            raise CandidateExecutionError(
                "query_error", "synthetic native failure", static_valid=True
            )
        return CandidateExecutionResult(
            query_sha256=hashlib.sha256(query.encode("utf-8")).hexdigest(),
            static_valid=True,
            executed=True,
            backend_request_id=f"native-{call_number}",
            error_code=None,
            error_message=None,
        )


def _case() -> BaselineCase:
    dataset = compile_feedback_dataset(load_compiler_config())
    return next(
        case
        for case in build_baseline_cases(dataset)
        if case.source_feedback_episode_id == "feedback-qd-07-correction-draft-v2"
    )


def test_same_suite_runs_all_methods_with_equal_budgets_and_complete_manifests(
    tmp_path: Path,
) -> None:
    dataset = compile_feedback_dataset(load_compiler_config())
    policy = load_retrieval_policy()
    index = build_feedback_index(dataset, policy)
    provider = DeterministicMockProvider()
    executor = DeterministicCandidateExecutor()
    raw_recorder = LocalRawOutputRecorder(tmp_path)
    manifest_recorder = LocalBaselineManifestRecorder(tmp_path)

    outputs = run_baseline_suite(
        run_id="suite-all-methods-012",
        case=_case(),
        config=load_baseline_config(),
        retrieval_index=index,
        retrieval_policy=policy,
        provider=provider,
        raw_recorder=raw_recorder,
        manifest_recorder=manifest_recorder,
        executor=executor,
        clock=lambda: FIXED_NOW,
    )

    records = tuple(output.record for output in outputs)
    assert tuple(record.method for record in records) == (
        BaselineMethod.FROZEN,
        BaselineMethod.PROMPT_ONLY,
        BaselineMethod.RAG,
    )
    budget_projection = {
        (
            record.generation_config_sha256,
            record.generation_seed,
            record.candidate_count,
            record.provider_retry_count,
            record.syntax_repair_attempts,
            record.max_output_tokens,
            record.execution_timeout_seconds,
            record.model,
            record.native_evaluation,
        )
        for record in records
    }
    assert len(budget_projection) == 1
    assert len(provider.requests) == 3
    assert provider.events.count("describe") == 1
    assert all(
        record.attempts[0].status is AttemptStatus.EXECUTED for record in records
    )
    assert [timeout for _, timeout in executor.calls] == [30.0, 30.0, 30.0]
    assert records[0].retrieval.enabled is False
    assert records[1].retrieval.enabled is False
    assert records[2].retrieval.enabled is True
    assert len(records[2].retrieval.hits) == 2
    assert {record.dataset_records_sha256 for record in records} == {
        dataset.manifest.records_sha256
    }

    for output in outputs:
        manifest_path = tmp_path.joinpath(*output.manifest.relative_path.parts)
        assert load_baseline_run_manifest(manifest_path) == output.record
        raw_reference = output.record.attempts[0].raw_output
        assert raw_reference is not None
        raw_path = tmp_path.joinpath(*raw_reference.relative_path.parts)
        raw = load_raw_generation_artifact(raw_path)
        assert raw.dataset_id == dataset.manifest.dataset_id
        assert raw.dataset_version == dataset.manifest.dataset_version
        assert raw.dataset_records_sha256 == dataset.manifest.records_sha256
        assert raw.retrieval == output.record.retrieval
        assert raw.native_evaluation == output.record.native_evaluation

    with pytest.raises(BaselineArtifactError, match="refusing to overwrite"):
        manifest_recorder.record(replace(records[0], execution_timeout_seconds=31.0))


def test_suite_manifests_keep_parse_and_execution_failures_visible(
    tmp_path: Path,
) -> None:
    dataset = compile_feedback_dataset(load_compiler_config())
    policy = load_retrieval_policy()
    provider = ScriptedProvider(
        scripted_outputs(["not-json", VALID_OUTPUT, VALID_OUTPUT])
    )
    executor = DeterministicCandidateExecutor(fail_on_calls={1})

    outputs = run_baseline_suite(
        run_id="suite-visible-failures-012",
        case=_case(),
        config=load_baseline_config(),
        retrieval_index=build_feedback_index(dataset, policy),
        retrieval_policy=policy,
        provider=provider,
        raw_recorder=LocalRawOutputRecorder(tmp_path),
        manifest_recorder=LocalBaselineManifestRecorder(tmp_path),
        executor=executor,
        clock=lambda: FIXED_NOW,
    )

    assert [output.record.attempts[0].status for output in outputs] == [
        AttemptStatus.PARSE_ERROR,
        AttemptStatus.EXECUTION_ERROR,
        AttemptStatus.EXECUTED,
    ]
    assert outputs[0].record.attempts[0].raw_output is not None
    assert outputs[0].record.attempts[0].parse_error_code == "json_decode"
    assert outputs[1].record.attempts[0].execution is not None
    assert outputs[1].record.attempts[0].execution.error_code == "query_error"
    assert outputs[2].record.retrieval.enabled is True
    for output in outputs:
        manifest_path = tmp_path.joinpath(*output.manifest.relative_path.parts)
        assert load_baseline_run_manifest(manifest_path) == output.record
