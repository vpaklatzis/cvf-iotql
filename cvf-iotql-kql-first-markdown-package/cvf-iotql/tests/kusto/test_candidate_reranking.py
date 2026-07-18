"""Native Issue 016 candidate execution and label-blind selection proof."""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest

from cvf_iotql.backends.base import BackendError, DatasetArtifact
from cvf_iotql.backends.kql.config import KustoSettings, load_kusto_settings
from cvf_iotql.backends.kql.docker import DockerComposeController
from cvf_iotql.backends.kql.execution import KustoBackend
from cvf_iotql.backends.kql.smoke import load_smoke_fixture, wait_until_healthy
from cvf_iotql.baselines import (
    BaselineCase,
    BaselineMethod,
    LocalBaselineManifestRecorder,
    LocalCandidateSelectionRecorder,
    LocalRawOutputRecorder,
    NativeCandidateEvaluator,
    load_baseline_config,
    load_candidate_reranking_policy,
    run_and_rerank_baseline_case,
)
from cvf_iotql.compiler import (
    DatasetSplit,
    ModelPrompt,
    PromptFeedback,
    PromptMode,
)
from tests.unit._baseline_fakes import ScriptedProvider, scripted_outputs

pytestmark = [pytest.mark.integration, pytest.mark.kusto]

ANALYSIS_START = datetime(2026, 1, 14, 10, 0, tzinfo=UTC)
ANALYSIS_END = datetime(2026, 1, 14, 10, 2, tzinfo=UTC)
LONG_VALID_QUERY = """\
IoTTelemetry
| where Metric == "temperature"
| summarize Rows = count() by DeviceId
| project DeviceId, Rows
"""
SHORT_VALID_QUERY = "IoTTelemetry | summarize Rows = count()"


def test_all_candidates_execute_before_label_blind_native_selection(
    tmp_path: Path,
) -> None:
    """Execute every parseable candidate without exposing rows or labels."""
    settings = load_kusto_settings(Path("configs/backends/kusto.toml"))
    fixture = load_smoke_fixture(settings.fixture_manifest)
    with _managed_database(settings, fixture.dataset) as (backend, database):
        evaluator = NativeCandidateEvaluator(
            backend,
            backend_id="local-kusto-emulator",
            database=database,
            analysis_start=ANALYSIS_START,
            analysis_end=ANALYSIS_END,
        )
        output = run_and_rerank_baseline_case(
            run_id="issue-016-native-integration",
            method=BaselineMethod.FROZEN,
            case=_synthetic_train_case(),
            generation_config=load_baseline_config(
                Path("configs/baselines/pilot-rerank-v1.toml")
            ),
            reranking_policy=load_candidate_reranking_policy(
                Path("configs/evaluation/candidate-reranking-label-blind-v1.toml")
            ),
            provider=ScriptedProvider(
                scripted_outputs(
                    [
                        "not json",
                        _output(".show tables"),
                        _output(LONG_VALID_QUERY),
                        _output(SHORT_VALID_QUERY),
                    ]
                )
            ),
            raw_recorder=LocalRawOutputRecorder(tmp_path),
            manifest_recorder=LocalBaselineManifestRecorder(tmp_path),
            selection_recorder=LocalCandidateSelectionRecorder(tmp_path),
            executor=evaluator,
            clock=lambda: datetime(2026, 7, 18, 21, 0, tzinfo=UTC),
        )

    features = output.selection.features_by_number
    assert output.selection.ordered_candidate_numbers == (3, 2, 1, 0)
    assert output.selection.selected_candidate_number == 3
    assert features[1].static_valid is False
    assert features[1].execution_success is False
    assert features[2].execution_success is True
    assert features[3].execution_success is True
    assert features[2].behavior_score is None
    assert features[3].behavior_score is None
    assert output.selection.final_test_labels_used is False
    assert output.selection.hidden_labels_available_to_model is False
    assert output.selection.native_result_rows_available_to_selector is False
    assert output.selection.native_result_rows_returned_to_model is False
    assert output.selection.performance_benchmark is False


def _output(query: str) -> str:
    return json.dumps(
        {
            "abstain": False,
            "abstain_reason": None,
            "applicability_rationale": "Synthetic execution candidate.",
            "change_summary": ["Produced a candidate query"],
            "revised_query": query,
        },
        separators=(",", ":"),
        sort_keys=True,
    )


def _synthetic_train_case() -> BaselineCase:
    return BaselineCase(
        schema_version=1,
        case_id="issue-016-native-train-case",
        source_record_id="issue-016-native-source",
        source_feedback_episode_id="issue-016-native-feedback",
        dataset_id="issue-016-native-synthetic",
        dataset_version=1,
        dataset_records_sha256="e" * 64,
        split=DatasetSplit.TRAIN,
        source_scenario_family="synthetic_temperature_monitoring",
        mutation_code="QD-02",
        protected_group_ids=("issue-016-native-train",),
        prompt=ModelPrompt(
            task="refine_kql_query",
            mode=PromptMode.APPLY_FEEDBACK,
            schema_profile="adx-iot-telemetry-v1",
            source_scenario_family="synthetic_temperature_monitoring",
            context_title="Synthetic temperature summary",
            context_scenario_family="synthetic_temperature_monitoring",
            observable_conditions=("Only committed synthetic telemetry is used.",),
            context_policy_ids=(),
            causal_time_contract=(
                "attribute behavior with EventTime",
                "use IngestionTime as the availability cutoff",
            ),
            query_before=LONG_VALID_QUERY,
            analyst_feedback=PromptFeedback(
                diagnosis=("coarse_time_grouping",),
                critique="Keep the requested operational resolution.",
                apply_when=("the task requires bounded temporal attribution",),
                do_not_apply_when=("the requested aggregate is already explicit",),
                desired_changes=("return one valid read-only KQL query",),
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


@contextmanager
def _managed_database(
    settings: KustoSettings,
    dataset: DatasetArtifact,
) -> Iterator[tuple[KustoBackend, str]]:
    backend = KustoBackend(settings)
    controller = DockerComposeController(settings)
    database = f"{settings.database[:40]}_rerank_{uuid4().hex[:8]}"
    started_container = False
    initialized = False
    primary_failure: BaseException | None = None
    try:
        if not backend.healthcheck().healthy:
            controller.up()
            started_container = True
            wait_until_healthy(
                backend,
                timeout_seconds=settings.startup_timeout_seconds,
                poll_seconds=settings.health_poll_seconds,
                monotonic=time.monotonic,
                sleep=time.sleep,
            )
        backend.initialize(database=database)
        initialized = True
        backend.ingest(dataset, database=database)
        yield backend, database
    except BaseException as error:
        primary_failure = error
        raise
    finally:
        if initialized:
            try:
                backend.detach_database(database)
            except BackendError:
                if primary_failure is None:
                    raise
        if started_container:
            try:
                controller.down(remove_volumes=True)
            except RuntimeError:
                if primary_failure is None:
                    raise
