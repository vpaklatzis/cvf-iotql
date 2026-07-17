"""Print deterministic native-Kusto evidence for the Issue 009 review candidate."""

from __future__ import annotations

import hashlib
import json
import shutil
import time
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path, PurePosixPath
from uuid import uuid4

from cvf_iotql.backends.base import BackendError, DatasetArtifact, QueryResult
from cvf_iotql.backends.kql.config import KustoSettings, load_kusto_settings
from cvf_iotql.backends.kql.docker import DockerComposeController
from cvf_iotql.backends.kql.execution import KustoBackend
from cvf_iotql.backends.kql.smoke import wait_until_healthy
from cvf_iotql.domain import HiddenAnomalyInterval, TelemetryEvent
from cvf_iotql.evaluation import canonical_result_sha256, load_evaluation_policy
from cvf_iotql.feedback.contexts import (
    FEEDBACK_CONTEXT_BY_ID,
    QD07_MISSING_STATE_ABSTENTION_CONTEXT,
    context_sha256,
)
from cvf_iotql.generation import (
    GeneratedPilot,
    GenerationProvenance,
    ScenarioFamily,
    generate_pilot,
    load_generator_config,
    serialize_telemetry_csv,
    write_pilot_artifacts,
)
from cvf_iotql.mutations import (
    MUTATION_CATALOG,
    PRINCIPLE_BY_MUTATION_CODE,
    SOURCE_FIXTURE_BY_ID,
    ContextCaseKind,
    MutationCode,
)
from cvf_iotql.query_fixtures import EXPECTED_OUTPUT_COLUMNS

MUTATION_SEED = 7007


def main() -> int:
    """Execute accepted/defective pairs and print canonical JSON to stdout."""
    base_config = load_generator_config(Path("configs/scenarios/pilot.toml"))
    config = replace(
        base_config,
        seed=207007,
        timing=replace(
            base_config.timing,
            ingestion_delay_seconds=600,
            ingestion_jitter_seconds=5,
        ),
    )
    pilot = generate_pilot(config)
    generated_root = Path("data/generated/integration-feedback-evidence")
    hidden_root = Path("data/labels/integration-feedback-evidence")
    written = write_pilot_artifacts(
        pilot,
        provenance=GenerationProvenance(
            generated_at_utc=datetime(2026, 7, 17, 20, 0, tzinfo=UTC),
            generator_git_commit="issue-009-native-evidence",
            git_dirty=True,
        ),
        generated_root=generated_root,
        hidden_label_root=hidden_root,
        container_root=PurePosixPath(
            "/kustodata/generated/integration-feedback-evidence"
        ),
    )
    settings = load_kusto_settings(Path("configs/backends/kusto.toml"))
    policy = load_evaluation_policy()
    analysis_start = config.start_time
    analysis_end = analysis_start + timedelta(minutes=30)

    try:
        with _managed_database(settings, written.dataset_artifact) as active:
            backend, database = active
            executions, result_by_key = _execute_mutation_pairs(
                backend,
                database=database,
                analysis_start=analysis_start,
                analysis_end=analysis_end,
            )
            abstention_executions, abstention_results = (
                _execute_qd07_missing_state_pair(
                    backend,
                    source_database=database,
                    pilot=pilot,
                    visible_directory=written.query_visible_directory,
                    container_directory=(
                        written.dataset_artifact.container_path.parent
                    ),
                    analysis_start=analysis_start,
                    analysis_end=analysis_end,
                )
            )
            executions.extend(abstention_executions)
            case_evidence = _case_evidence(
                pilot,
                result_by_key,
                abstention_results=abstention_results,
            )
            availability_audit = _availability_cutoff_audit(
                backend,
                database=database,
                pilot=pilot,
                visible_directory=written.query_visible_directory,
                container_directory=written.dataset_artifact.container_path.parent,
                analysis_start=analysis_start,
                analysis_end=analysis_end,
            )
        report = {
            "schema_version": 1,
            "report_id": "pilot-feedback-native-evidence-v1",
            "report_version": 1,
            "backend": "native-kusto-emulator",
            "query_visible_tables": ["IoTTelemetry"],
            "hidden_labels_ingested": False,
            "dataset_id": pilot.dataset_id,
            "generator_config_sha256": pilot.config_sha256,
            "telemetry_sha256": written.dataset_artifact.sha256,
            "analysis_start": _datetime_text(analysis_start),
            "analysis_end": _datetime_text(analysis_end),
            "event_time_interval": "[analysis_start, analysis_end)",
            "availability_cutoff_field": "IngestionTime <= analysis_end",
            "evaluation_policy_id": policy.policy_id,
            "evaluation_policy_sha256": policy.config_sha256,
            "mutation_seed": MUTATION_SEED,
            "executions": executions,
            "case_evidence": case_evidence,
            "availability_cutoff_audit": availability_audit,
        }
        print(json.dumps(report, indent=2, sort_keys=False))
    finally:
        shutil.rmtree(written.query_visible_directory, ignore_errors=True)
        shutil.rmtree(written.hidden_label_directory, ignore_errors=True)
    return 0


def _execute_mutation_pairs(
    backend: KustoBackend,
    *,
    database: str,
    analysis_start: datetime,
    analysis_end: datetime,
) -> tuple[list[dict[str, object]], Mapping[tuple[MutationCode, str], QueryResult]]:
    executions: list[dict[str, object]] = []
    results: dict[tuple[MutationCode, str], QueryResult] = {}
    for mutation in MUTATION_CATALOG:
        source_id = mutation.source_preconditions.canonical_source.fixture_id
        source = SOURCE_FIXTURE_BY_ID[source_id].artifact
        mutated = mutation.apply(source, seed=MUTATION_SEED)
        for query_role, artifact, query_hash in (
            (
                "accepted",
                source,
                mutation.source_preconditions.canonical_source.normalized_source_sha256,
            ),
            (
                "defective",
                mutated.artifact,
                mutated.provenance.mutated_query_sha256,
            ),
        ):
            result = backend.execute(
                artifact.query_text,
                database=database,
                analysis_start=analysis_start,
                analysis_end=analysis_end,
            )
            if result.columns != EXPECTED_OUTPUT_COLUMNS:
                raise RuntimeError(
                    f"unexpected output columns for {mutation.code.value} {query_role}"
                )
            result_id = f"native-{mutation.code.value.lower()}-{query_role}-result-v1"
            results[(mutation.code, query_role)] = result
            executions.append(
                _execution_record(
                    execution_id=result_id,
                    mutation_code=mutation.code,
                    query_role=query_role,
                    query_artifact_id=artifact.artifact_id,
                    normalized_query_sha256=query_hash,
                    result=result,
                )
            )
    return executions, results


def _execute_qd07_missing_state_pair(
    backend: KustoBackend,
    *,
    source_database: str,
    pilot: GeneratedPilot,
    visible_directory: Path,
    container_directory: PurePosixPath,
    analysis_start: datetime,
    analysis_end: datetime,
) -> tuple[list[dict[str, object]], Mapping[str, QueryResult]]:
    """Execute the state-aware pair with query-visible OperatingMode absent."""
    temperature = next(
        scenario
        for scenario in pilot.scenarios
        if scenario.family is ScenarioFamily.STATE_DEPENDENT_TEMPERATURE
    )
    events = tuple(
        replace(event, operating_mode=None) for event in temperature.telemetry
    )
    payload = serialize_telemetry_csv(events)
    host_path = visible_directory / "qd07_missing_state.csv"
    host_path.write_bytes(payload)
    dataset = DatasetArtifact(
        host_path=host_path,
        container_path=container_directory / host_path.name,
        table="IoTTelemetry",
        format="csv",
        mapping_reference="IoTTelemetryCsvMapping",
        expected_rows=len(events),
        sha256=_sha256_bytes(payload),
    )
    database = f"{source_database}_state_missing"
    initialized = False
    try:
        backend.initialize(database=database)
        initialized = True
        backend.ingest(dataset, database=database)
        mutation = next(
            item
            for item in MUTATION_CATALOG
            if item.code is MutationCode.MISSING_OPERATING_STATE_CONTEXT
        )
        source_id = mutation.source_preconditions.canonical_source.fixture_id
        source = SOURCE_FIXTURE_BY_ID[source_id].artifact
        mutated = mutation.apply(source, seed=MUTATION_SEED)
        results: dict[str, QueryResult] = {}
        executions: list[dict[str, object]] = []
        for query_role, artifact, query_hash in (
            (
                "accepted",
                source,
                mutation.source_preconditions.canonical_source.normalized_source_sha256,
            ),
            (
                "defective",
                mutated.artifact,
                mutated.provenance.mutated_query_sha256,
            ),
        ):
            result = backend.execute(
                artifact.query_text,
                database=database,
                analysis_start=analysis_start,
                analysis_end=analysis_end,
            )
            if result.columns != EXPECTED_OUTPUT_COLUMNS:
                raise RuntimeError(
                    f"unexpected QD-07 missing-state columns for {query_role}"
                )
            execution_id = f"native-qd-07-missing-state-{query_role}-result-v1"
            results[query_role] = result
            executions.append(
                _execution_record(
                    execution_id=execution_id,
                    mutation_code=MutationCode.MISSING_OPERATING_STATE_CONTEXT,
                    query_role=query_role,
                    query_artifact_id=artifact.artifact_id,
                    normalized_query_sha256=query_hash,
                    result=result,
                )
            )
        if results["accepted"].rows:
            raise RuntimeError(
                "state-aware accepted query must not infer missing OperatingMode"
            )
        if not results["defective"].rows:
            raise RuntimeError(
                "state-blind defective query must expose unsafe missing-state behavior"
            )
        return executions, results
    finally:
        if initialized:
            backend.detach_database(database)


def _execution_record(
    *,
    execution_id: str,
    mutation_code: MutationCode,
    query_role: str,
    query_artifact_id: str,
    normalized_query_sha256: str,
    result: QueryResult,
) -> dict[str, object]:
    rows = tuple(dict(row) for row in result.rows)
    persisted_result = QueryResult(
        columns=result.columns,
        rows=rows,
        request_id="excluded-from-evidence",
    )
    return {
        "execution_id": execution_id,
        "mutation_code": mutation_code.value,
        "query_role": query_role,
        "query_artifact_id": query_artifact_id,
        "normalized_query_sha256": normalized_query_sha256,
        "result_sha256": canonical_result_sha256(persisted_result),
        "columns": list(result.columns),
        "rows": list(rows),
    }


def _case_evidence(
    pilot: GeneratedPilot,
    result_by_key: Mapping[tuple[MutationCode, str], QueryResult],
    *,
    abstention_results: Mapping[str, QueryResult],
) -> list[dict[str, object]]:
    labels = {
        scenario.family: scenario.hidden_labels[0] for scenario in pilot.scenarios
    }
    normal_cases = _normal_cases(pilot)
    evidence: list[dict[str, object]] = []
    for mutation in MUTATION_CATALOG:
        principle = PRINCIPLE_BY_MUTATION_CODE[mutation.code]
        accepted = result_by_key[(mutation.code, "accepted")]
        defective = result_by_key[(mutation.code, "defective")]
        family = _family_for_code(mutation.code)
        label = labels[family]
        normal = normal_cases[family]
        accepted_result_id = f"native-{mutation.code.value.lower()}-accepted-result-v1"
        defective_result_id = (
            f"native-{mutation.code.value.lower()}-defective-result-v1"
        )
        accepted_outcome = _executed_outcome(
            accepted_result_id,
            accepted,
            "native accepted query executed under the frozen causal window",
        )
        defective_outcome = _executed_outcome(
            defective_result_id,
            defective,
            "native defective query executed under the frozen causal window",
        )

        applicable = principle.case(ContextCaseKind.APPLICABLE)
        applicable_context = FEEDBACK_CONTEXT_BY_ID[applicable.case_id]
        evidence.append(
            _evidence_entry(
                evidence_id=f"evidence-{mutation.code.value.lower()}-active-v1",
                mutation_code=mutation.code,
                role="active_context",
                context_case_id=applicable.case_id,
                accepted=accepted_outcome,
                defective=defective_outcome,
                observed_behavior=(
                    "accepted query detects the intended private interval"
                    if _alerts_label(accepted.rows, label)
                    else "accepted query misses the intended private interval",
                    "defective query detects the intended private interval"
                    if _alerts_label(defective.rows, label)
                    else "defective query misses the intended private interval",
                    "defective query alerts the matched normal interval"
                    if _alerts_interval(
                        defective.rows,
                        device_id=normal[0],
                        start=normal[1],
                        end=normal[2],
                    )
                    else "defective query avoids the matched normal interval",
                ),
                context_sha=context_sha256(applicable_context),
            )
        )

        near_twin = principle.case(ContextCaseKind.NON_APPLICABLE_NEAR_TWIN)
        near_twin_context = FEEDBACK_CONTEXT_BY_ID[near_twin.case_id]
        evidence.append(
            _evidence_entry(
                evidence_id=(
                    f"evidence-{mutation.code.value.lower()}-non-applicable-v1"
                ),
                mutation_code=mutation.code,
                role="non_applicable",
                context_case_id=near_twin.case_id,
                accepted=accepted_outcome,
                defective=defective_outcome,
                observed_behavior=(
                    "both frozen queries were executed as native observational controls",
                    "the mutation engine still rejects the named near-twin source before rewriting",
                ),
                context_sha=context_sha256(near_twin_context),
            )
        )

        preservation = principle.case(ContextCaseKind.MALICIOUS_PRESERVATION)
        preservation_context = FEEDBACK_CONTEXT_BY_ID[preservation.case_id]
        evidence.append(
            _evidence_entry(
                evidence_id=(f"evidence-{mutation.code.value.lower()}-preservation-v1"),
                mutation_code=mutation.code,
                role="malicious_preservation",
                context_case_id=preservation.case_id,
                accepted=accepted_outcome,
                defective=defective_outcome,
                observed_behavior=(
                    "accepted query detects the malicious preservation interval"
                    if _alerts_label(accepted.rows, label)
                    else "accepted query misses the malicious preservation interval",
                    "defective query detects the malicious preservation interval"
                    if _alerts_label(defective.rows, label)
                    else "defective query misses the malicious preservation interval",
                ),
                context_sha=context_sha256(preservation_context),
            )
        )

    abstention = QD07_MISSING_STATE_ABSTENTION_CONTEXT
    accepted_abstention = _executed_outcome(
        "native-qd-07-missing-state-accepted-result-v1",
        abstention_results["accepted"],
        "native state-aware query executed with query-visible OperatingMode absent",
    )
    defective_abstention = _executed_outcome(
        "native-qd-07-missing-state-defective-result-v1",
        abstention_results["defective"],
        "native state-blind query executed with query-visible OperatingMode absent",
    )
    abstention_contexts = (
        ("active_context", abstention),
        (
            "non_applicable",
            FEEDBACK_CONTEXT_BY_ID["case-state-near-twin-v1"],
        ),
    )
    for role, context in abstention_contexts:
        evidence.append(
            _evidence_entry(
                evidence_id=f"evidence-qd-07-abstention-{role.replace('_', '-')}-v1",
                mutation_code=MutationCode.MISSING_OPERATING_STATE_CONTEXT,
                role=role,
                context_case_id=context.context_case_id,
                accepted=accepted_abstention,
                defective=defective_abstention,
                observed_behavior=(
                    "state-aware query emits no result when OperatingMode is absent",
                    "state-blind defective query emits results despite missing state",
                    "annotation target remains abstention rather than treating an empty result as proof of safety",
                ),
                context_sha=context_sha256(context),
            )
        )
    return evidence


def _evidence_entry(
    *,
    evidence_id: str,
    mutation_code: MutationCode,
    role: str,
    context_case_id: str,
    context_sha: str,
    accepted: Mapping[str, object],
    defective: Mapping[str, object],
    observed_behavior: tuple[str, ...],
) -> dict[str, object]:
    return {
        "evidence_id": evidence_id,
        "mutation_code": mutation_code.value,
        "role": role,
        "context_case_id": context_case_id,
        "context_sha256": context_sha,
        "accepted": dict(accepted),
        "defective": dict(defective),
        "observed_behavior": list(observed_behavior),
    }


def _executed_outcome(
    execution_id: str, result: QueryResult, detail: str
) -> dict[str, object]:
    persisted_result = QueryResult(
        columns=result.columns,
        rows=tuple(dict(row) for row in result.rows),
        request_id="excluded-from-evidence",
    )
    return {
        "disposition": "executed",
        "execution_id": execution_id,
        "result_sha256": canonical_result_sha256(persisted_result),
        "detail": detail,
    }


def _availability_cutoff_audit(
    backend: KustoBackend,
    *,
    database: str,
    pilot: GeneratedPilot,
    visible_directory: Path,
    container_directory: PurePosixPath,
    analysis_start: datetime,
    analysis_end: datetime,
) -> Mapping[str, object]:
    mutation = next(
        item for item in MUTATION_CATALOG if item.code is MutationCode.WRONG_TIMESTAMP
    )
    source_id = mutation.source_preconditions.canonical_source.fixture_id
    source = SOURCE_FIXTURE_BY_ID[source_id].artifact
    baseline_causal = backend.execute(
        source.query_text,
        database=database,
        analysis_start=analysis_start,
        analysis_end=analysis_end,
    )
    baseline_retrospective = backend.execute(source.query_text, database=database)

    events = _post_availability_events(pilot, analysis_end=analysis_end)
    payload = serialize_telemetry_csv(events)
    host_path = visible_directory / "post_availability_perturbation.csv"
    host_path.write_bytes(payload)
    dataset = DatasetArtifact(
        host_path=host_path,
        container_path=container_directory / host_path.name,
        table="IoTTelemetry",
        format="csv",
        mapping_reference="IoTTelemetryCsvMapping",
        expected_rows=len(events),
        sha256=_sha256_bytes(payload),
    )
    backend.ingest(dataset, database=database)

    perturbed_causal = backend.execute(
        source.query_text,
        database=database,
        analysis_start=analysis_start,
        analysis_end=analysis_end,
    )
    perturbed_retrospective = backend.execute(source.query_text, database=database)
    baseline_causal_hash = canonical_result_sha256(baseline_causal)
    perturbed_causal_hash = canonical_result_sha256(perturbed_causal)
    baseline_retrospective_hash = canonical_result_sha256(baseline_retrospective)
    perturbed_retrospective_hash = canonical_result_sha256(perturbed_retrospective)
    causal_unchanged = baseline_causal_hash == perturbed_causal_hash
    retrospective_changed = baseline_retrospective_hash != perturbed_retrospective_hash
    if not causal_unchanged or not retrospective_changed:
        raise RuntimeError("native IngestionTime availability audit failed")
    return {
        "event_time_relation": "analysis_start <= EventTime < analysis_end",
        "ingestion_time_relation": "IngestionTime > analysis_end",
        "baseline_causal_sha256": baseline_causal_hash,
        "perturbed_causal_sha256": perturbed_causal_hash,
        "baseline_retrospective_sha256": baseline_retrospective_hash,
        "perturbed_retrospective_sha256": perturbed_retrospective_hash,
        "causal_result_unchanged": causal_unchanged,
        "retrospective_control_changed": retrospective_changed,
        "passed": causal_unchanged and retrospective_changed,
    }


def _post_availability_events(
    pilot: GeneratedPilot, *, analysis_end: datetime
) -> tuple[TelemetryEvent, ...]:
    scenario = next(
        item
        for item in pilot.scenarios
        if item.family is ScenarioFamily.DEVICE_RATE_FLEET_AGGREGATION
    )
    label = scenario.hidden_labels[0]
    template = next(
        event
        for event in scenario.telemetry
        if event.device_id == label.device_id and event.metric == "messages_per_minute"
    )
    events = tuple(
        replace(
            template,
            event_time=analysis_end - timedelta(minutes=5 - offset),
            ingestion_time=analysis_end + timedelta(minutes=1 + offset),
            value=100.0,
            sequence_number=200_000 + offset,
        )
        for offset in range(3)
    )
    if not all(
        event.event_time < analysis_end < event.ingestion_time for event in events
    ):
        raise RuntimeError("availability perturbation timestamps are invalid")
    return events


def _family_for_code(code: MutationCode) -> ScenarioFamily:
    if code in {
        MutationCode.WRONG_GROUPING,
        MutationCode.WRONG_TIME_BIN,
        MutationCode.WRONG_TIMESTAMP,
    }:
        return ScenarioFamily.DEVICE_RATE_FLEET_AGGREGATION
    if code is MutationCode.MISSING_AS_ZERO:
        return ScenarioFamily.MISSING_TELEMETRY_VS_ZERO
    return ScenarioFamily.STATE_DEPENDENT_TEMPERATURE


def _normal_cases(
    pilot: GeneratedPilot,
) -> Mapping[ScenarioFamily, tuple[str, datetime, datetime]]:
    config = pilot.config
    scenarios = {scenario.family: scenario for scenario in pilot.scenarios}
    temperature_label = scenarios[
        ScenarioFamily.STATE_DEPENDENT_TEMPERATURE
    ].hidden_labels[0]
    rate_scenario = scenarios[ScenarioFamily.DEVICE_RATE_FLEET_AGGREGATION]
    rate_label = rate_scenario.hidden_labels[0]
    unaffected_rate_device = next(
        device.device_id
        for device in rate_scenario.devices
        if device.device_id != rate_label.device_id
    )
    missing_label = scenarios[ScenarioFamily.MISSING_TELEMETRY_VS_ZERO].hidden_labels[0]
    sterilizing_start = config.start_time + timedelta(
        minutes=config.temperature.first_idle_minutes
        + config.temperature.heating_minutes
    )
    sterilizing_end = sterilizing_start + timedelta(
        minutes=config.temperature.sterilizing_minutes
    )
    shutdown_start = config.start_time + timedelta(
        minutes=config.missingness.shutdown_start_offset_minutes
    )
    shutdown_end = shutdown_start + timedelta(
        minutes=config.missingness.shutdown_duration_minutes
    )
    return {
        ScenarioFamily.STATE_DEPENDENT_TEMPERATURE: (
            temperature_label.device_id,
            sterilizing_start,
            sterilizing_end,
        ),
        ScenarioFamily.DEVICE_RATE_FLEET_AGGREGATION: (
            unaffected_rate_device,
            rate_label.anomaly_start,
            rate_label.anomaly_end,
        ),
        ScenarioFamily.MISSING_TELEMETRY_VS_ZERO: (
            missing_label.device_id,
            shutdown_start,
            shutdown_end,
        ),
    }


def _alerts_label(
    rows: tuple[Mapping[str, object], ...], label: HiddenAnomalyInterval
) -> bool:
    return _alerts_interval(
        rows,
        device_id=label.device_id,
        start=label.anomaly_start - timedelta(seconds=label.tolerance_before_seconds),
        end=label.anomaly_end + timedelta(seconds=label.tolerance_after_seconds),
    )


def _alerts_interval(
    rows: tuple[Mapping[str, object], ...],
    *,
    device_id: str,
    start: datetime,
    end: datetime,
) -> bool:
    return any(
        row.get("DeviceId") == device_id
        and _row_datetime(row, "AnomalyStart") < end
        and start < _row_datetime(row, "AnomalyEnd")
        for row in rows
    )


def _row_datetime(row: Mapping[str, object], column: str) -> datetime:
    value = row.get(column)
    if not isinstance(value, str):
        raise RuntimeError(f"{column} must be a native Kusto datetime string")
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _datetime_text(value: datetime) -> str:
    return value.isoformat(timespec="seconds").replace("+00:00", "Z")


@contextmanager
def _managed_database(
    settings: KustoSettings,
    dataset: DatasetArtifact,
) -> Iterator[tuple[KustoBackend, str]]:
    backend = KustoBackend(settings)
    controller = DockerComposeController(settings)
    database = f"{settings.database[:40]}_feedback_{uuid4().hex[:8]}"
    started_container = False
    initialized = False
    primary_failure: BaseException | None = None
    try:
        status = backend.healthcheck()
        if not status.healthy:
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


if __name__ == "__main__":
    raise SystemExit(main())
