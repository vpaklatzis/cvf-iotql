"""Issue 016 candidate execution and label-custody-safe reranking tests."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

import pytest

from cvf_iotql.baselines import (
    AttemptStatus,
    BaselineArtifactError,
    BaselineCase,
    BaselineMethod,
    BaselineRunRecord,
    CandidateExecutionResult,
    LocalBaselineManifestRecorder,
    LocalRawOutputRecorder,
    NativeEvaluationContext,
    load_baseline_config,
    parse_baseline_config,
)
from cvf_iotql.baselines.models import BaselineManifestReference
from cvf_iotql.baselines.reranking import (
    CandidateBehaviorEvidence,
    CandidateRerankingError,
    LocalCandidateSelectionRecorder,
    RerankedBaselineOutput,
    candidate_selection_from_payload,
    candidate_selection_json_bytes,
    candidate_selection_to_payload,
    load_candidate_reranking_policy,
    load_candidate_selection,
    rerank_baseline_run,
    run_and_rerank_baseline_case,
)
from cvf_iotql.baselines.serialization import baseline_run_json_bytes
from cvf_iotql.compiler import (
    DatasetSplit,
    ModelPrompt,
    PromptFeedback,
    PromptMode,
)
from tests.unit._baseline_fakes import ScriptedProvider, scripted_outputs

FIXED_NOW = datetime(2026, 7, 18, 20, 0, tzinfo=UTC)
LABEL_BLIND_POLICY = Path("configs/evaluation/candidate-reranking-label-blind-v1.toml")
BEHAVIOR_POLICY = Path("configs/evaluation/candidate-reranking-behavior-aware-v1.toml")
GENERATION_CONFIG = Path("configs/baselines/pilot-rerank-v1.toml")


def _output(query: str) -> str:
    return json.dumps(
        {
            "abstain": False,
            "abstain_reason": None,
            "applicability_rationale": "Synthetic engineering candidate.",
            "change_summary": ["Produced a candidate query"],
            "revised_query": query,
        },
        separators=(",", ":"),
        sort_keys=True,
    )


INVALID_QUERY = "IoTTelemetry | where UnsupportedColumn == 1"
LONG_VALID_QUERY = (
    "IoTTelemetry\n"
    "| where EventTime < analysis_end\n"
    "| project DeviceId, EventTime, Value"
)
SHORT_VALID_QUERY = "IoTTelemetry | take 1"


@dataclass
class MixedExecutor:
    queries: list[str] = field(default_factory=list)

    def describe(self) -> NativeEvaluationContext:
        return NativeEvaluationContext(
            evaluator_id="issue-016-test-evaluator",
            evaluator_version=1,
            backend_id="synthetic-kql-backend",
            database="SyntheticTrain",
            analysis_start_utc="2026-01-01T00:00:00Z",
            analysis_end_utc="2026-01-01T01:00:00Z",
            causal_time_policy_id="event-time-half-open-ingestion-cutoff-v1",
            performance_benchmark=False,
            hidden_labels_available_to_model=False,
        )

    def execute(
        self, query: str, *, timeout_seconds: float
    ) -> CandidateExecutionResult:
        assert timeout_seconds == 30.0
        self.queries.append(query)
        query_hash = hashlib.sha256(query.encode("utf-8")).hexdigest()
        if query == INVALID_QUERY:
            return CandidateExecutionResult(
                query_sha256=query_hash,
                static_valid=False,
                executed=False,
                backend_request_id=None,
                error_code="validation",
                error_message="unsupported synthetic column",
            )
        return CandidateExecutionResult(
            query_sha256=query_hash,
            static_valid=True,
            executed=True,
            backend_request_id=f"request-{len(self.queries)}",
            error_code=None,
            error_message=None,
        )


def _case() -> BaselineCase:
    return BaselineCase(
        schema_version=1,
        case_id="issue-016-synthetic-train-case",
        source_record_id="issue-016-synthetic-source",
        source_feedback_episode_id="issue-016-synthetic-feedback",
        dataset_id="issue-016-unit-data",
        dataset_version=1,
        dataset_records_sha256="d" * 64,
        split=DatasetSplit.TRAIN,
        source_scenario_family="synthetic_rate_monitoring",
        mutation_code="QD-02",
        protected_group_ids=("synthetic-train-group",),
        prompt=ModelPrompt(
            task="refine_kql_query",
            mode=PromptMode.APPLY_FEEDBACK,
            schema_profile="adx-iot-telemetry-v1",
            source_scenario_family="synthetic_rate_monitoring",
            context_title="Short device publication burst",
            context_scenario_family="synthetic_rate_monitoring",
            observable_conditions=("The bounded burst lasts several minutes.",),
            context_policy_ids=(),
            causal_time_contract=(
                "attribute behavior with EventTime",
                "use IngestionTime as the availability cutoff",
            ),
            query_before=LONG_VALID_QUERY,
            analyst_feedback=PromptFeedback(
                diagnosis=("coarse_time_grouping",),
                critique="The current grouping can average away a short burst.",
                apply_when=("the monitored burst is shorter than the current bin",),
                do_not_apply_when=("the task explicitly requires hourly output",),
                desired_changes=("use the requested operational time resolution",),
            ),
            output_contract=(
                "abstain:boolean",
                "abstain_reason:string|null",
                "applicability_rationale:string",
                "change_summary:list[string]",
                "revised_query:string|null",
            ),
        ),
    )


def _run(tmp_path: Path) -> tuple[RerankedBaselineOutput, MixedExecutor, Path]:
    output_root = tmp_path / "issue-016-output"
    provider = ScriptedProvider(
        scripted_outputs(
            [
                "not json",
                _output(INVALID_QUERY),
                _output(LONG_VALID_QUERY),
                _output(SHORT_VALID_QUERY),
            ]
        )
    )
    executor = MixedExecutor()
    output = run_and_rerank_baseline_case(
        run_id="issue-016-unit",
        method=BaselineMethod.FROZEN,
        case=_case(),
        generation_config=load_baseline_config(GENERATION_CONFIG),
        reranking_policy=load_candidate_reranking_policy(LABEL_BLIND_POLICY),
        provider=provider,
        raw_recorder=LocalRawOutputRecorder(output_root),
        manifest_recorder=LocalBaselineManifestRecorder(output_root),
        selection_recorder=LocalCandidateSelectionRecorder(output_root),
        executor=executor,
        clock=lambda: FIXED_NOW,
    )
    return output, executor, output_root


def test_best_of_four_executes_every_parsed_query_and_selects_valid_simplest(
    tmp_path: Path,
) -> None:
    output, executor, output_root = _run(tmp_path)

    assert len(output.run.attempts) == 4
    assert [item.generation_seed for item in output.run.attempts] == [
        16001,
        16002,
        16003,
        16004,
    ]
    assert executor.queries == [INVALID_QUERY, LONG_VALID_QUERY, SHORT_VALID_QUERY]
    assert output.selection.ordered_candidate_numbers == (3, 2, 1, 0)
    assert output.selection.selected_candidate_number == 3
    assert output.selection.selected_candidate_executed is True
    assert output.selection.final_test_labels_used is False
    assert output.selection.native_result_rows_available_to_selector is False
    raw_files = tuple(output_root.rglob("*.raw.json"))
    assert len(raw_files) == 4
    selection_path = output_root.joinpath(
        *output.selection_reference.relative_path.parts
    )
    assert load_candidate_selection(selection_path) == output.selection


def test_selection_round_trips_and_write_once_refuses_changed_record(
    tmp_path: Path,
) -> None:
    output, _, output_root = _run(tmp_path)
    payload = candidate_selection_to_payload(output.selection)
    assert candidate_selection_from_payload(payload) == output.selection
    assert candidate_selection_json_bytes(output.selection).endswith(b"\n")

    changed = replace(output.selection, created_at_utc="2026-07-18T20:00:01Z")
    with pytest.raises(BaselineArtifactError, match="refusing to overwrite selection"):
        LocalCandidateSelectionRecorder(output_root).record(changed)


def test_behavior_aware_development_uses_only_hashed_allowed_evidence(
    tmp_path: Path,
) -> None:
    output, _, _ = _run(tmp_path)
    features = output.selection.features_by_number
    evidence = tuple(
        CandidateBehaviorEvidence(
            candidate_number=number,
            query_sha256=features[number].query_sha256 or "",
            source_split=DatasetSplit.VALIDATION,
            evaluation_record_id=f"validation-behavior-{number}",
            evaluation_record_sha256=hashlib.sha256(
                f"validation-behavior-{number}".encode()
            ).hexdigest(),
            metric_policy_id="issue-008-interval-outcome-v1",
            behavior_score=0.9 if number == 2 else 0.1,
            final_test_labels_used=False,
            hidden_labels_available_to_model=False,
        )
        for number in (2, 3)
    )

    selected = rerank_baseline_run(
        output.run,
        source_run_manifest=output.run_manifest,
        policy=load_candidate_reranking_policy(BEHAVIOR_POLICY),
        behavior_evidence=evidence,
        created_at=FIXED_NOW,
    )

    assert selected.selected_candidate_number == 2
    assert selected.behavior_evidence_used is True
    assert selected.features_by_number[2].behavior_evidence_split is (
        DatasetSplit.VALIDATION
    )
    assert selected.final_test_labels_used is False


def test_behavior_evidence_rejects_mismatched_query_hash(tmp_path: Path) -> None:
    output, _, _ = _run(tmp_path)
    features = output.selection.features_by_number
    evidence = tuple(
        CandidateBehaviorEvidence(
            candidate_number=number,
            query_sha256=(
                "a" * 64 if number == 2 else features[number].query_sha256 or ""
            ),
            source_split=DatasetSplit.TRAIN,
            evaluation_record_id=f"train-behavior-{number}",
            evaluation_record_sha256=hashlib.sha256(
                f"train-behavior-{number}".encode()
            ).hexdigest(),
            metric_policy_id="issue-008-interval-outcome-v1",
            behavior_score=0.5,
            final_test_labels_used=False,
            hidden_labels_available_to_model=False,
        )
        for number in (2, 3)
    )

    with pytest.raises(CandidateRerankingError, match="query hash differs"):
        rerank_baseline_run(
            output.run,
            source_run_manifest=output.run_manifest,
            policy=load_candidate_reranking_policy(BEHAVIOR_POLICY),
            behavior_evidence=evidence,
            created_at=FIXED_NOW,
        )


def test_all_failed_candidates_remain_visible_without_success_claim(
    tmp_path: Path,
) -> None:
    output, _, _ = _run(tmp_path)
    attempts = tuple(
        (
            replace(
                attempt,
                status=AttemptStatus.EXECUTION_ERROR,
                execution=CandidateExecutionResult(
                    query_sha256=attempt.parsed_output.revised_query_sha256 or "",
                    static_valid=False,
                    executed=False,
                    backend_request_id=None,
                    error_code="validation",
                    error_message="synthetic static validation failure",
                ),
            )
            if attempt.parsed_output is not None and not attempt.parsed_output.abstain
            else attempt
        )
        for attempt in output.run.attempts
    )
    failed_run = replace(output.run, attempts=attempts)
    manifest = _manifest_for(failed_run)

    selection = rerank_baseline_run(
        failed_run,
        source_run_manifest=manifest,
        policy=load_candidate_reranking_policy(LABEL_BLIND_POLICY),
        created_at=FIXED_NOW,
    )

    assert selection.selected_candidate_executed is False
    assert all(not feature.execution_success for feature in selection.features)
    assert selection.scientific_comparison_eligible is False
    assert selection.performance_benchmark is False


def test_candidate_number_is_the_deterministic_final_tie_breaker(
    tmp_path: Path,
) -> None:
    output, _, _ = _run(tmp_path)
    attempt_two = output.run.attempts[2]
    attempt_three = output.run.attempts[3]
    tied_attempt_three = replace(
        attempt_three,
        parsed_output=attempt_two.parsed_output,
        execution=attempt_two.execution,
    )
    tied_run = replace(
        output.run,
        attempts=(*output.run.attempts[:3], tied_attempt_three),
    )

    selection = rerank_baseline_run(
        tied_run,
        source_run_manifest=_manifest_for(tied_run),
        policy=load_candidate_reranking_policy(LABEL_BLIND_POLICY),
        created_at=FIXED_NOW,
    )

    assert selection.ordered_candidate_numbers[:2] == (2, 3)


def test_label_blind_selector_rejects_behavior_evidence(tmp_path: Path) -> None:
    output, _, _ = _run(tmp_path)
    feature = output.selection.features_by_number[3]
    evidence = CandidateBehaviorEvidence(
        candidate_number=3,
        query_sha256=feature.query_sha256 or "",
        source_split=DatasetSplit.TRAIN,
        evaluation_record_id="train-behavior-3",
        evaluation_record_sha256="a" * 64,
        metric_policy_id="issue-008-interval-outcome-v1",
        behavior_score=1.0,
        final_test_labels_used=False,
        hidden_labels_available_to_model=False,
    )

    with pytest.raises(CandidateRerankingError, match="rejects behavior evidence"):
        rerank_baseline_run(
            output.run,
            source_run_manifest=output.run_manifest,
            policy=load_candidate_reranking_policy(LABEL_BLIND_POLICY),
            behavior_evidence=(evidence,),
            created_at=FIXED_NOW,
        )


def test_behavior_aware_selector_fails_closed_for_test_run(tmp_path: Path) -> None:
    output, _, _ = _run(tmp_path)
    test_run = replace(output.run, split=DatasetSplit.TEST)
    manifest = _manifest_for(test_run)

    with pytest.raises(CandidateRerankingError, match="forbidden on test"):
        rerank_baseline_run(
            test_run,
            source_run_manifest=manifest,
            policy=load_candidate_reranking_policy(BEHAVIOR_POLICY),
            created_at=FIXED_NOW,
        )


def test_behavior_evidence_type_rejects_test_labels() -> None:
    with pytest.raises(ValueError, match="cannot originate from test"):
        CandidateBehaviorEvidence(
            candidate_number=0,
            query_sha256="b" * 64,
            source_split=DatasetSplit.TEST,
            evaluation_record_id="forbidden-test-evidence",
            evaluation_record_sha256="c" * 64,
            metric_policy_id="issue-008-interval-outcome-v1",
            behavior_score=0.5,
            final_test_labels_used=False,
            hidden_labels_available_to_model=False,
        )


def test_reranking_policy_and_generation_budget_are_frozen() -> None:
    generation = load_baseline_config(GENERATION_CONFIG)
    policy = load_candidate_reranking_policy(LABEL_BLIND_POLICY)

    assert generation.candidate_count == policy.candidate_count == 4
    assert generation.provider_retry_count == 0
    assert generation.syntax_repair_attempts == 0
    assert generation.max_output_tokens == 768
    assert generation.execution_timeout_seconds == 30.0
    assert generation.selection_policy_id == policy.policy_id
    assert generation.selection_order == policy.selection_order
    assert policy.config_sha256 == (
        "2b05c7dd0ab839f53c3d6962b87d427adc0892e2a3831867128a13fdba20e8b6"
    )


def test_issue_016_generation_policy_rejects_candidate_budget_changes() -> None:
    contaminated = GENERATION_CONFIG.read_bytes().replace(
        b"candidate_count = 4", b"candidate_count = 3"
    )

    with pytest.raises(ValueError, match="values are frozen by Issue 016"):
        parse_baseline_config(contaminated)


def _manifest_for(record: BaselineRunRecord) -> BaselineManifestReference:
    data = baseline_run_json_bytes(record)
    return BaselineManifestReference(
        manifest_id=f"manifest-{record.run_id}-{record.method.value}-{record.case_id}",
        relative_path=PurePosixPath(
            record.run_id,
            record.method.value,
            record.case_id,
            "manifest.json",
        ),
        manifest_sha256=hashlib.sha256(data).hexdigest(),
    )
