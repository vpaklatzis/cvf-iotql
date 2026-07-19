"""Issue 016 successor tests for abstention-neutral terminal selection."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

import pytest

from cvf_iotql.baselines import (
    BaselineCase,
    BaselineManifestReference,
    BaselineMethod,
    BaselineRunRecord,
    CandidateBehaviorEvidence,
    CandidateExecutionResult,
    LocalRawOutputRecorder,
    NativeEvaluationContext,
    TerminalCandidateKind,
    TerminalCandidateSelectionRecord,
    TerminalRerankingError,
    TerminalRunDisposition,
    TerminalSelectionBasis,
    load_terminal_generation_config,
    load_terminal_reranking_policy,
    rerank_terminal_baseline_run,
    run_baseline_case,
    terminal_selection_from_payload,
    terminal_selection_json_bytes,
    terminal_selection_to_payload,
)
from cvf_iotql.baselines.serialization import baseline_run_json_bytes
from cvf_iotql.compiler import DatasetSplit, ModelPrompt, PromptFeedback, PromptMode
from tests.unit._baseline_fakes import ScriptedProvider, scripted_outputs

FIXED_NOW = datetime(2026, 7, 19, 9, 0, tzinfo=UTC)
VALID_QUERY = "IoTTelemetry | take 1"
LONG_VALID_QUERY = (
    "IoTTelemetry\n"
    "| where EventTime >= analysis_start and EventTime < analysis_end\n"
    "| project DeviceId, EventTime, Value"
)


def _query_output(query: str) -> str:
    return json.dumps(
        {
            "abstain": False,
            "abstain_reason": None,
            "applicability_rationale": "The operational task is well specified.",
            "change_summary": ["Returned one candidate query"],
            "revised_query": query,
        },
        sort_keys=True,
        separators=(",", ":"),
    )


def _abstention_output(
    reason: str = "Required operating context is unavailable.",
) -> str:
    return json.dumps(
        {
            "abstain": True,
            "abstain_reason": reason,
            "applicability_rationale": "A safe query cannot be selected yet.",
            "change_summary": ["Abstained without emitting KQL"],
            "revised_query": None,
        },
        sort_keys=True,
        separators=(",", ":"),
    )


MALFORMED_ABSTENTION = _abstention_output("")


@dataclass
class ScriptedExecutor:
    outcomes: dict[str, tuple[bool, bool]]
    queries: list[str] = field(default_factory=list)

    def describe(self) -> NativeEvaluationContext:
        return NativeEvaluationContext(
            evaluator_id="terminal-reranking-unit-evaluator",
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
        self,
        query: str,
        *,
        timeout_seconds: float,
    ) -> CandidateExecutionResult:
        assert timeout_seconds == 30.0
        self.queries.append(query)
        static_valid, executed = self.outcomes.get(query, (True, True))
        digest = hashlib.sha256(query.encode("utf-8")).hexdigest()
        return CandidateExecutionResult(
            query_sha256=digest,
            static_valid=static_valid,
            executed=executed,
            backend_request_id=(f"request-{len(self.queries)}" if executed else None),
            error_code=None
            if executed
            else ("execution" if static_valid else "validation"),
            error_message=(
                None
                if executed
                else (
                    "synthetic native execution failure"
                    if static_valid
                    else "synthetic static validation failure"
                )
            ),
        )


def _case() -> BaselineCase:
    return BaselineCase(
        schema_version=1,
        case_id="issue-016-terminal-selection-train-case",
        source_record_id="compiled-preference-terminal-selection",
        source_feedback_episode_id="feedback-terminal-selection",
        dataset_id="issue-016-terminal-unit-data",
        dataset_version=1,
        dataset_records_sha256="d" * 64,
        split=DatasetSplit.TRAIN,
        source_scenario_family="device_rate_fleet_aggregation",
        mutation_code="QD-01",
        protected_group_ids=("terminal-selection-train-group",),
        prompt=ModelPrompt(
            task="refine_kql_query",
            mode=PromptMode.APPLY_FEEDBACK,
            schema_profile="adx-iot-telemetry-v1",
            source_scenario_family="device_rate_fleet_aggregation",
            context_title="Independent device publication monitoring",
            context_scenario_family="device_rate_fleet_aggregation",
            observable_conditions=("Devices are evaluated independently.",),
            context_policy_ids=(),
            causal_time_contract=(
                "attribute behavior with EventTime",
                "use IngestionTime as the availability cutoff",
            ),
            query_before=LONG_VALID_QUERY,
            analyst_feedback=PromptFeedback(
                diagnosis=("device_grouping_required",),
                critique="Fleet aggregation can hide one device's behavior.",
                apply_when=("devices are independently evaluated",),
                do_not_apply_when=("the task requests one fleet total",),
                desired_changes=("retain the required device grouping",),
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


def _run_and_select(
    tmp_path: Path,
    outputs: list[str],
    *,
    outcomes: dict[str, tuple[bool, bool]] | None = None,
) -> tuple[BaselineRunRecord, TerminalCandidateSelectionRecord, ScriptedExecutor]:
    executor = ScriptedExecutor({} if outcomes is None else outcomes)
    run = run_baseline_case(
        run_id="issue-016-terminal-unit",
        method=BaselineMethod.FROZEN,
        case=_case(),
        config=load_terminal_generation_config(),
        provider=ScriptedProvider(scripted_outputs(outputs)),
        recorder=LocalRawOutputRecorder(tmp_path / "raw"),
        executor=executor,
        clock=lambda: FIXED_NOW,
    )
    data = baseline_run_json_bytes(run)
    manifest = BaselineManifestReference(
        manifest_id=f"manifest-{run.run_id}-{run.method.value}-{run.case_id}",
        relative_path=PurePosixPath("manifest.json"),
        manifest_sha256=hashlib.sha256(data).hexdigest(),
    )
    selection = rerank_terminal_baseline_run(
        run,
        source_run_manifest=manifest,
        policy=load_terminal_reranking_policy(),
        created_at=FIXED_NOW,
    )
    return run, selection, executor


def _assert_all_failed(selection: TerminalCandidateSelectionRecord) -> None:
    assert selection.run_disposition is (
        TerminalRunDisposition.ABSTAIN_NO_TERMINAL_VALID_CANDIDATE
    )
    assert selection.selection_basis is (
        TerminalSelectionBasis.NO_TERMINAL_VALID_DIAGNOSTIC_ONLY
    )
    assert selection.selected_candidate_id is None
    assert selection.selected_candidate_number is None
    assert selection.selected_query_sha256 is None
    assert selection.selected_candidate_executed is None
    assert selection.behavioral_credit_eligible is False
    assert len(selection.failed_candidate_diagnostic_order) == 4
    assert len(selection.features) == 4


def test_valid_abstention_and_query_are_neutral_and_tie_by_candidate_number(
    tmp_path: Path,
) -> None:
    _, selection, executor = _run_and_select(
        tmp_path,
        [
            _abstention_output(),
            _query_output(VALID_QUERY),
            _query_output(LONG_VALID_QUERY),
            "not-json",
        ],
    )

    assert executor.queries == [VALID_QUERY, LONG_VALID_QUERY]
    assert selection.terminal_valid_candidate_numbers == (0, 1, 2)
    assert selection.selection_basis is (
        TerminalSelectionBasis.MIXED_TERMINAL_KINDS_CANDIDATE_NUMBER
    )
    assert selection.selected_candidate_number == 0
    assert selection.selected_terminal_kind is TerminalCandidateKind.VALID_ABSTENTION
    assert selection.selected_query_sha256 is None
    assert selection.selected_candidate_executed is False
    assert selection.behavioral_credit_eligible is True


def test_query_complexity_applies_only_to_query_only_terminal_set(
    tmp_path: Path,
) -> None:
    _, selection, _ = _run_and_select(
        tmp_path,
        [
            _query_output(LONG_VALID_QUERY),
            _query_output(VALID_QUERY),
            _query_output(VALID_QUERY + " "),
            "not-json",
        ],
    )

    assert selection.selection_basis is TerminalSelectionBasis.QUERY_ONLY_SIMPLICITY
    assert selection.selected_candidate_number == 1
    assert selection.sensitivity_references[0].candidate_number == 0
    assert selection.sensitivity_references[1].candidate_number == 0
    assert selection.sensitivity_references[2].candidate_number == 1


def test_all_parse_failed_has_no_operational_selection(tmp_path: Path) -> None:
    _, selection, executor = _run_and_select(tmp_path, ["not-json"] * 4)

    _assert_all_failed(selection)
    assert executor.queries == []


def test_all_static_invalid_has_no_operational_selection(tmp_path: Path) -> None:
    queries = [f"IoTTelemetry | project Missing{i}" for i in range(4)]
    _, selection, executor = _run_and_select(
        tmp_path,
        [_query_output(query) for query in queries],
        outcomes={query: (False, False) for query in queries},
    )

    _assert_all_failed(selection)
    assert executor.queries == queries
    assert all(feature.static_valid is False for feature in selection.features)


def test_all_execution_failed_has_no_operational_selection(tmp_path: Path) -> None:
    queries = [f"IoTTelemetry | take {i + 1}" for i in range(4)]
    _, selection, executor = _run_and_select(
        tmp_path,
        [_query_output(query) for query in queries],
        outcomes={query: (True, False) for query in queries},
    )

    _assert_all_failed(selection)
    assert executor.queries == queries
    assert all(feature.static_valid is True for feature in selection.features)


def test_mixed_failures_and_malformed_abstention_remain_diagnostic(
    tmp_path: Path,
) -> None:
    static_query = "IoTTelemetry | project Missing"
    execution_query = "IoTTelemetry | take 99"
    _, selection, executor = _run_and_select(
        tmp_path,
        [
            "not-json",
            _query_output(static_query),
            _query_output(execution_query),
            MALFORMED_ABSTENTION,
        ],
        outcomes={static_query: (False, False), execution_query: (True, False)},
    )

    _assert_all_failed(selection)
    assert executor.queries == [static_query, execution_query]
    assert selection.features_by_number[3].parse_success is False
    assert (
        selection.features_by_number[3].terminal_kind is TerminalCandidateKind.INVALID
    )


def test_all_malformed_abstentions_are_parse_failures(tmp_path: Path) -> None:
    _, selection, executor = _run_and_select(
        tmp_path,
        [MALFORMED_ABSTENTION] * 4,
    )

    _assert_all_failed(selection)
    assert executor.queries == []
    assert all(not item.parse_success for item in selection.features)


def test_terminal_selection_round_trips_without_private_evaluator_inputs(
    tmp_path: Path,
) -> None:
    _, selection, _ = _run_and_select(
        tmp_path,
        [_abstention_output(), "not-json", "not-json", "not-json"],
    )
    payload = terminal_selection_to_payload(selection)

    assert terminal_selection_from_payload(payload) == selection
    assert terminal_selection_json_bytes(selection).endswith(b"\n")
    assert selection.final_test_labels_used is False
    assert selection.native_result_rows_available_to_selector is False
    assert selection.accepted_canonical_queries_available_to_selector is False
    assert selection.evaluator_tolerances_available_to_selector is False
    assert selection.correction_or_spillover_scores_available_to_selector is False


def test_terminal_generation_and_selector_budget_are_frozen() -> None:
    generation = load_terminal_generation_config()
    policy = load_terminal_reranking_policy()

    assert generation.candidate_count == policy.candidate_count == 4
    assert generation.generation_seed == 16001
    assert generation.provider_retry_count == 0
    assert generation.syntax_repair_attempts == 0
    assert generation.max_output_tokens == 768
    assert generation.temperature == 0.2
    assert generation.top_p == 0.95
    assert generation.thinking_enabled is False
    assert generation.selection_policy_id == policy.policy_id


def test_label_blind_terminal_selector_rejects_behavior_evidence(
    tmp_path: Path,
) -> None:
    run, _, _ = _run_and_select(
        tmp_path,
        [_query_output(VALID_QUERY)] * 4,
    )
    manifest_data = baseline_run_json_bytes(run)
    manifest = BaselineManifestReference(
        manifest_id=f"manifest-{run.run_id}-{run.method.value}-{run.case_id}",
        relative_path=PurePosixPath("manifest.json"),
        manifest_sha256=hashlib.sha256(manifest_data).hexdigest(),
    )

    with pytest.raises(TerminalRerankingError, match="rejects behavior evidence"):
        rerank_terminal_baseline_run(
            run,
            source_run_manifest=manifest,
            policy=load_terminal_reranking_policy(),
            behavior_evidence=(object(),),  # type: ignore[arg-type]
            created_at=FIXED_NOW,
        )


def test_behavior_aware_policy_is_query_only_and_development_ineligible(
    tmp_path: Path,
) -> None:
    run, _, _ = _run_and_select(
        tmp_path,
        [_query_output(VALID_QUERY)] * 4,
    )
    manifest = _manifest_for(run)
    evidence = tuple(
        CandidateBehaviorEvidence(
            candidate_number=number,
            query_sha256=hashlib.sha256(VALID_QUERY.encode()).hexdigest(),
            source_split=DatasetSplit.VALIDATION,
            evaluation_record_id=f"validation-terminal-{number}",
            evaluation_record_sha256=hashlib.sha256(
                f"validation-terminal-{number}".encode()
            ).hexdigest(),
            metric_policy_id="issue-008-interval-outcome-v1",
            behavior_score=0.9 if number == 2 else 0.1,
            final_test_labels_used=False,
            hidden_labels_available_to_model=False,
        )
        for number in range(4)
    )
    selection = rerank_terminal_baseline_run(
        run,
        source_run_manifest=manifest,
        policy=load_terminal_reranking_policy(
            Path(
                "configs/evaluation/"
                "candidate-reranking-terminal-valid-behavior-development-v2.toml"
            )
        ),
        behavior_evidence=evidence,
        created_at=FIXED_NOW,
    )

    assert selection.selected_candidate_number == 2
    assert selection.behavior_evidence_used is True
    assert selection.behavior_aware_checkpoint_selection_eligible is False
    assert selection.behavior_aware_early_stopping_eligible is False
    assert selection.behavior_aware_hyperparameter_selection_eligible is False
    assert selection.behavior_aware_final_test_selection_eligible is False


def test_behavior_aware_policy_rejects_final_test_run(tmp_path: Path) -> None:
    run, _, _ = _run_and_select(
        tmp_path,
        [_query_output(VALID_QUERY)] * 4,
    )
    test_run = replace(run, split=DatasetSplit.TEST)

    with pytest.raises(TerminalRerankingError, match="forbidden on test"):
        rerank_terminal_baseline_run(
            test_run,
            source_run_manifest=_manifest_for(test_run),
            policy=load_terminal_reranking_policy(
                Path(
                    "configs/evaluation/"
                    "candidate-reranking-terminal-valid-behavior-development-v2.toml"
                )
            ),
            created_at=FIXED_NOW,
        )


def _manifest_for(run: BaselineRunRecord) -> BaselineManifestReference:
    data = baseline_run_json_bytes(run)
    return BaselineManifestReference(
        manifest_id=f"manifest-{run.run_id}-{run.method.value}-{run.case_id}",
        relative_path=PurePosixPath("manifest.json"),
        manifest_sha256=hashlib.sha256(data).hexdigest(),
    )
