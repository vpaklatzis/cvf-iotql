"""Raw-first, model-free native evaluation for the primary SFT gate."""

from __future__ import annotations

import hashlib
import json
import shutil
import time
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from enum import StrEnum
from pathlib import Path, PurePosixPath
from typing import cast

from cvf_iotql.backends.base import BackendError, DatasetArtifact
from cvf_iotql.backends.kql.config import KustoSettings
from cvf_iotql.backends.kql.docker import DockerComposeController
from cvf_iotql.backends.kql.execution import KustoBackend
from cvf_iotql.backends.kql.smoke import wait_until_healthy
from cvf_iotql.domain import QueryArtifact, TelemetryEvent
from cvf_iotql.evaluation import (
    CausalAuditRecord,
    EpisodeRole,
    EvaluationCase,
    EvaluationCaseKind,
    EvaluationIdentity,
    EvaluationRecord,
    LabelInterval,
    ObservationWindow,
    QueryOutputEnvelope,
    evaluate_interval_attempt,
    execute_causal_replay,
    run_post_cutoff_perturbation_audit,
)
from cvf_iotql.evaluation.causal import CausalBackend
from cvf_iotql.generation import (
    ScenarioFamily,
    collect_repository_provenance,
    serialize_telemetry_csv,
    write_pilot_artifacts,
)
from cvf_iotql.models import parse_structured_output
from cvf_iotql.query_fixtures import HiddenBehaviorCase
from cvf_iotql.training.gate_config import SFTGateResources
from cvf_iotql.training.manifests import (
    WrittenRecord,
    hash_directory,
    safe_run_directory,
    utc_now_text,
    write_canonical_record,
)
from cvf_iotql.training.models import TrainingRole


class SFTGateError(ValueError):
    """Raised before native execution when immutable gate evidence is invalid."""


class SFTGateStatus(StrEnum):
    """Terminal native gate dispositions."""

    PASSED = "passed"
    BEHAVIOR_FAILED = "behavior_failed"
    ERROR = "error"


@dataclass(frozen=True, slots=True)
class SFTGateCandidate:
    """Strictly parsed candidate bound to raw and verification artifacts."""

    raw_output_path: Path
    raw_output_sha256: str
    verification_path: Path
    verification_sha256: str
    adapter_path: Path
    adapter_sha256: str
    raw_response_sha256: str
    query_text: str
    query_sha256: str


@dataclass(frozen=True, slots=True)
class SFTGateOutcome:
    """Machine-readable result references for one model-free gate run."""

    status: SFTGateStatus
    run_id: str
    intent: WrittenRecord
    gate_record: WrittenRecord
    evaluation_record: WrittenRecord | None
    evaluation: EvaluationRecord | None


def load_sft_gate_candidate(
    resources: SFTGateResources,
    raw_output_path: Path,
) -> SFTGateCandidate:
    """Validate an immutable raw/verification pair and strictly parse its query."""
    raw_bytes = _read_bytes(raw_output_path, label="raw output")
    raw = _json_object(raw_bytes, label="raw output")
    _require_keys(
        raw,
        {
            "schema_version",
            "artifact_kind",
            "recorded_at_utc",
            "run_id",
            "adapter_path",
            "adapter_sha256",
            "model",
            "model_config_sha256",
            "processor_identity",
            "training_dataset_sha256",
            "source_record_id",
            "source_split",
            "request",
            "result",
            "raw_response_sha256",
            "planned_native_evaluation",
            "parsed",
            "executed",
        },
        label="raw output",
    )
    if raw["schema_version"] != 1 or raw["artifact_kind"] != "adapter_raw_model_output":
        raise SFTGateError("raw output has an unsupported artifact identity")
    if raw["parsed"] is not False or raw["executed"] is not False:
        raise SFTGateError(
            "raw output must have been recorded before parse and execution"
        )
    config = resources.config
    if (
        raw["model_config_sha256"],
        raw["training_dataset_sha256"],
        raw["source_record_id"],
        raw["source_split"],
    ) != (
        config.expected_model_config_sha256,
        config.expected_training_dataset_sha256,
        config.source_record_id,
        "train",
    ):
        raise SFTGateError("raw output data or model provenance differs from gate")
    model = _mapping(raw["model"], label="raw output model")
    if (model.get("model_id"), model.get("model_revision")) != (
        config.expected_model_id,
        config.expected_model_revision,
    ):
        raise SFTGateError("raw output model identity differs from gate")

    adapter_path = Path(_text(raw["adapter_path"], label="adapter_path"))
    adapter_sha256 = _digest(raw["adapter_sha256"], label="adapter_sha256")
    if hash_directory(adapter_path) != adapter_sha256:
        raise SFTGateError("adapter tree hash differs from raw output")

    request = _mapping(raw["request"], label="raw output request")
    _validate_request(resources, request)
    result = _mapping(raw["result"], label="raw output result")
    if result.get("request_id") != request.get("request_id"):
        raise SFTGateError("raw result request identity differs from request")
    raw_response = _text(result.get("raw_response_text"), label="raw_response_text")
    raw_response_sha256 = _digest(
        raw["raw_response_sha256"], label="raw_response_sha256"
    )
    if hashlib.sha256(raw_response.encode("utf-8")).hexdigest() != raw_response_sha256:
        raise SFTGateError("raw response hash is inconsistent")
    final_answer = _text(result.get("final_answer_text"), label="final_answer_text")
    try:
        parsed = parse_structured_output(final_answer)
    except ValueError as error:
        raise SFTGateError(f"strict structured output failed: {error}") from error
    if (
        parsed.abstain
        or parsed.revised_query is None
        or parsed.revised_query_sha256 is None
    ):
        raise SFTGateError(
            "the fully contextualized QD-02 development gate cannot abstain"
        )

    raw_file_sha = hashlib.sha256(raw_bytes).hexdigest()
    verification_path = raw_output_path.with_name("verification.json")
    verification_bytes = _read_bytes(verification_path, label="verification")
    verification = _json_object(verification_bytes, label="verification")
    _validate_verification(
        resources,
        verification,
        raw_output_path=raw_output_path,
        raw_output_sha256=raw_file_sha,
        adapter_sha256=adapter_sha256,
        query_sha256=parsed.revised_query_sha256,
    )
    return SFTGateCandidate(
        raw_output_path=raw_output_path,
        raw_output_sha256=raw_file_sha,
        verification_path=verification_path,
        verification_sha256=hashlib.sha256(verification_bytes).hexdigest(),
        adapter_path=adapter_path,
        adapter_sha256=adapter_sha256,
        raw_response_sha256=raw_response_sha256,
        query_text=parsed.revised_query,
        query_sha256=parsed.revised_query_sha256,
    )


def evaluate_sft_gate_candidate(
    resources: SFTGateResources,
    candidate: SFTGateCandidate,
    *,
    backend: CausalBackend,
    database: str,
    causal_audit: CausalAuditRecord,
) -> EvaluationRecord:
    """Execute and score one already-recorded strict candidate."""
    config = resources.config
    artifact_id = f"generated-{config.source_record_id}"
    attempt = execute_causal_replay(
        backend,
        QueryOutputEnvelope(
            artifacts=(
                QueryArtifact(
                    artifact_id=artifact_id,
                    backend="kql",
                    query_text=candidate.query_text,
                    schema_profile="adx-iot-telemetry-v1",
                    source_episode_id=config.source_feedback_episode_id,
                ),
            )
        ),
        database=database,
        analysis_start=config.analysis_start,
        analysis_end=config.analysis_end,
        policy=resources.evaluation_policy,
    )
    scenario = next(
        item
        for item in resources.pilot.scenarios
        if item.family is config.source_scenario_family
    )
    cases_by_id = resources.expectations.cases_by_id
    cases = tuple(
        _evaluation_case(cases_by_id[case_id], scenario_id=scenario.scenario_id)
        for case_id in config.behavior_case_ids
    )
    labels = tuple(LabelInterval.from_hidden(label) for label in scenario.hidden_labels)
    windows = tuple(
        ObservationWindow(
            scenario_id=scenario.scenario_id,
            device_id=device.device_id,
            start=config.analysis_start,
            end=config.analysis_end,
        )
        for device in scenario.devices
    )
    return evaluate_interval_attempt(
        EvaluationIdentity(
            record_id=f"evaluation-{candidate.query_sha256[:16]}",
            experiment_id=config.gate_id,
            episode_id=config.source_feedback_episode_id,
            pair_id=f"gate-pair-{config.source_record_id}",
            method="sft_adapter_development_gate",
            model_id=config.expected_model_id,
            training_seed=config.expected_training_seed,
            generation_seed=resources.baseline.generation_seed,
            query_artifact_id=artifact_id,
            feedback_principle="wrong_time_bin",
            episode_role=EpisodeRole.APPLICABLE,
        ),
        attempt,
        scenario_id=scenario.scenario_id,
        labels=labels,
        cases=cases,
        observation_windows=windows,
        policy=resources.evaluation_policy,
        causal_audit=causal_audit,
        artifact_paths=(
            ("raw_output", candidate.raw_output_path.as_posix()),
            ("native_expectations", config.expectations_path.as_posix()),
        ),
    )


def run_managed_sft_gate(
    resources: SFTGateResources,
    candidate: SFTGateCandidate,
    *,
    settings: KustoSettings,
    run_id: str,
    output_root: Path = Path("experiments/outputs/gates"),
) -> SFTGateOutcome:
    """Run one disposable native gate and retain intent before Kusto execution."""
    run_directory = safe_run_directory(output_root, run_id)
    intent = write_canonical_record(
        run_directory / "gate-intent.json",
        _intent_payload(resources, candidate, run_id=run_id),
    )
    generated_root = Path("data/generated/sft-gates") / run_id
    hidden_root = Path("data/labels/sft-gates") / run_id
    container_root = PurePosixPath("/kustodata/generated/sft-gates") / run_id
    controller = DockerComposeController(settings)
    backend = KustoBackend(settings)
    database = f"{settings.database[:36]}_sftgate_{hashlib.sha256(run_id.encode()).hexdigest()[:10]}"
    started_container = False
    initialized = False
    evaluation: EvaluationRecord | None = None
    evaluation_written: WrittenRecord | None = None
    failure: tuple[str, str] | None = None
    cleanup_errors: list[str] = []
    try:
        controller.ensure_prerequisites(require_eula=True)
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
        written = write_pilot_artifacts(
            resources.pilot,
            provenance=collect_repository_provenance(),
            generated_root=generated_root,
            hidden_label_root=hidden_root,
            container_root=container_root,
        )
        backend.initialize(database=database)
        initialized = True
        backend.ingest(written.dataset_artifact, database=database)
        audit = _run_native_post_cutoff_audit(
            resources,
            backend=backend,
            database=database,
            visible_directory=written.query_visible_directory,
            visible_container_directory=written.dataset_artifact.container_path.parent,
        )
        evaluation = evaluate_sft_gate_candidate(
            resources,
            candidate,
            backend=backend,
            database=database,
            causal_audit=audit,
        )
        evaluation_written = write_canonical_record(
            run_directory / "evaluation.json", evaluation.as_dict()
        )
    except Exception as error:
        failure = (type(error).__name__, str(error))
    finally:
        if initialized:
            try:
                backend.detach_database(database)
            except BackendError as error:
                cleanup_errors.append(f"database detach: {error}")
        if started_container:
            try:
                controller.down(remove_volumes=True)
            except RuntimeError as error:
                cleanup_errors.append(f"container shutdown: {error}")
        for path in (generated_root, hidden_root):
            try:
                shutil.rmtree(path, ignore_errors=False)
            except FileNotFoundError:
                pass
            except OSError as error:
                cleanup_errors.append(f"remove {path}: {error}")

    if failure is not None or cleanup_errors:
        status = SFTGateStatus.ERROR
    elif evaluation is not None and _passes_gate(evaluation):
        status = SFTGateStatus.PASSED
    else:
        status = SFTGateStatus.BEHAVIOR_FAILED
    gate_record = write_canonical_record(
        run_directory / "gate-record.json",
        _gate_record_payload(
            resources,
            candidate,
            run_id=run_id,
            status=status,
            intent=intent,
            evaluation=evaluation,
            evaluation_written=evaluation_written,
            failure=failure,
            cleanup_errors=tuple(cleanup_errors),
        ),
    )
    return SFTGateOutcome(
        status=status,
        run_id=run_id,
        intent=intent,
        gate_record=gate_record,
        evaluation_record=evaluation_written,
        evaluation=evaluation,
    )


def _run_native_post_cutoff_audit(
    resources: SFTGateResources,
    *,
    backend: KustoBackend,
    database: str,
    visible_directory: Path,
    visible_container_directory: PurePosixPath,
) -> CausalAuditRecord:
    config = resources.config
    events = _post_cutoff_rate_events(
        resources,
        analysis_end=config.analysis_end,
    )
    payload = serialize_telemetry_csv(events)
    label_tokens = tuple(
        label.label_id.encode("utf-8") for label in resources.pilot.hidden_labels
    )
    if any(token in payload for token in label_tokens):
        raise SFTGateError("post-cutoff query-visible payload contains a label ID")
    host_path = visible_directory / "post_cutoff_perturbation.csv"
    host_path.write_bytes(payload)
    dataset = DatasetArtifact(
        host_path=host_path,
        container_path=visible_container_directory / host_path.name,
        table="IoTTelemetry",
        format="csv",
        mapping_reference="IoTTelemetryCsvMapping",
        expected_rows=len(events),
        sha256=hashlib.sha256(payload).hexdigest(),
    )
    reference_query = resources.reference_fixture.artifact.query_text

    def ingest_perturbation() -> None:
        backend.ingest(dataset, database=database)

    return run_post_cutoff_perturbation_audit(
        execute_causal=lambda: backend.execute(
            reference_query,
            database=database,
            analysis_start=config.analysis_start,
            analysis_end=config.analysis_end,
        ),
        execute_retrospective_control=lambda: backend.execute(
            reference_query,
            database=database,
        ),
        apply_perturbation=ingest_perturbation,
        perturbation_event_times=tuple(event.event_time for event in events),
        analysis_start=config.analysis_start,
        analysis_end=config.analysis_end,
    )


def _post_cutoff_rate_events(
    resources: SFTGateResources,
    *,
    analysis_end: datetime,
) -> tuple[TelemetryEvent, ...]:
    scenario = next(
        item
        for item in resources.pilot.scenarios
        if item.family is ScenarioFamily.DEVICE_RATE_FLEET_AGGREGATION
    )
    label = scenario.hidden_labels[0]
    template = next(
        event
        for event in scenario.telemetry
        if event.device_id == label.device_id and event.metric == "messages_per_minute"
    )
    return tuple(
        replace(
            template,
            event_time=analysis_end + timedelta(minutes=offset),
            ingestion_time=analysis_end + timedelta(minutes=offset, seconds=5),
            value=100.0,
            sequence_number=100_000 + offset,
        )
        for offset in (1, 2, 3)
    )


def _evaluation_case(hidden: HiddenBehaviorCase, *, scenario_id: str) -> EvaluationCase:
    return EvaluationCase(
        case_id=hidden.case_id,
        kind=EvaluationCaseKind(hidden.kind.value),
        scenario_id=scenario_id,
        device_id=hidden.device_id,
        start=hidden.start,
        end=hidden.end,
        expected_alert=hidden.expected_alert,
        label_id=hidden.label_id,
    )


def _validate_request(
    resources: SFTGateResources, request: Mapping[str, object]
) -> None:
    config = resources.config
    _require_keys(
        request,
        {
            "request_id",
            "messages",
            "response_schema_id",
            "seed",
            "candidate_number",
            "retry_number",
            "decoding",
        },
        label="raw output request",
    )
    if (
        request["response_schema_id"],
        request["seed"],
        request["candidate_number"],
        request["retry_number"],
    ) != (
        resources.baseline.response_schema_id,
        resources.baseline.generation_seed,
        0,
        0,
    ):
        raise SFTGateError("raw request generation identity differs from gate")
    decoding = _mapping(request["decoding"], label="raw request decoding")
    if decoding != {
        "temperature": resources.baseline.temperature,
        "top_p": resources.baseline.top_p,
        "do_sample": resources.baseline.do_sample,
        "max_output_tokens": resources.baseline.max_output_tokens,
    }:
        raise SFTGateError("raw request decoding budget differs from gate")
    messages = request["messages"]
    if not isinstance(messages, list) or len(messages) != 2:
        raise SFTGateError("raw request must contain one system and one user message")
    system, user, _ = resources.source.messages
    if system.role is not TrainingRole.SYSTEM or user.role is not TrainingRole.USER:
        raise SFTGateError("frozen SFT source roles are invalid")
    expected = [
        {"role": "system", "content": system.content},
        {"role": "user", "content": user.content},
    ]
    if messages != expected:
        raise SFTGateError("raw request messages differ from the frozen source")
    if config.candidate_count != 1 or config.provider_retry_count != 0:
        raise SFTGateError("gate attempt policy changed unexpectedly")


def _validate_verification(
    resources: SFTGateResources,
    verification: Mapping[str, object],
    *,
    raw_output_path: Path,
    raw_output_sha256: str,
    adapter_sha256: str,
    query_sha256: str,
) -> None:
    if (
        verification.get("schema_version") != 1
        or verification.get("artifact_kind") != "adapter_verification"
    ):
        raise SFTGateError("verification has an unsupported artifact identity")
    if verification.get("status") != "static_valid_not_executed":
        raise SFTGateError("verification must be strict, static-valid, and unexecuted")
    if (
        verification.get("adapter_sha256"),
        verification.get("training_dataset_sha256"),
        verification.get("source_record_id"),
        verification.get("query_sha256"),
    ) != (
        adapter_sha256,
        resources.config.expected_training_dataset_sha256,
        resources.config.source_record_id,
        query_sha256,
    ):
        raise SFTGateError("verification provenance differs from the gate candidate")
    raw_reference = _mapping(
        verification.get("raw_output"), label="verification raw reference"
    )
    if (
        raw_reference.get("path"),
        raw_reference.get("sha256"),
    ) != (raw_output_path.as_posix(), raw_output_sha256):
        raise SFTGateError("verification raw reference is inconsistent")
    if (
        verification.get("execution") is not None
        or verification.get("native_evaluation") is not None
    ):
        raise SFTGateError("candidate must not have executed before the gate")
    if (
        verification.get("raw_recorded_before_parse") is not True
        or verification.get("raw_recorded_before_execution") is not True
    ):
        raise SFTGateError("verification does not prove raw-first handling")
    if verification.get("hidden_labels_available_to_model") is not False:
        raise SFTGateError("verification exposed hidden labels to the model")


def _passes_gate(record: EvaluationRecord) -> bool:
    metrics = record.interval_metrics
    return (
        record.behavioral_credit_eligible
        and record.behavior_correct
        and record.correction_success is True
        and metrics is not None
        and metrics.interval_precision == 1.0
        and metrics.interval_recall == 1.0
        and metrics.duplicate_alert_count == 0
        and all(case.correct for case in record.contextual_assessment.cases)
    )


def _intent_payload(
    resources: SFTGateResources,
    candidate: SFTGateCandidate,
    *,
    run_id: str,
) -> Mapping[str, object]:
    config = resources.config
    return {
        "schema_version": 1,
        "artifact_kind": "sft_development_gate_intent",
        "recorded_at_utc": utc_now_text(),
        "run_id": run_id,
        "gate_id": config.gate_id,
        "gate_config_sha256": config.config_sha256,
        "raw_output_path": candidate.raw_output_path.as_posix(),
        "raw_output_sha256": candidate.raw_output_sha256,
        "verification_sha256": candidate.verification_sha256,
        "adapter_sha256": candidate.adapter_sha256,
        "query_sha256": candidate.query_sha256,
        "analysis_start_utc": _utc_text(config.analysis_start),
        "analysis_end_utc": _utc_text(config.analysis_end),
        "behavior_case_ids": list(config.behavior_case_ids),
        "candidate_count": config.candidate_count,
        "provider_retry_count": config.provider_retry_count,
        "syntax_repair_attempts": config.syntax_repair_attempts,
        "selection_policy_id": config.selection_policy_id,
        "hidden_labels_available_to_model": False,
        "recorded_before_native_execution": True,
        "performance_benchmark": False,
    }


def _gate_record_payload(
    resources: SFTGateResources,
    candidate: SFTGateCandidate,
    *,
    run_id: str,
    status: SFTGateStatus,
    intent: WrittenRecord,
    evaluation: EvaluationRecord | None,
    evaluation_written: WrittenRecord | None,
    failure: tuple[str, str] | None,
    cleanup_errors: tuple[str, ...],
) -> Mapping[str, object]:
    return {
        "schema_version": 1,
        "artifact_kind": "sft_development_gate_result",
        "recorded_at_utc": utc_now_text(),
        "run_id": run_id,
        "status": status.value,
        "gate_id": resources.config.gate_id,
        "gate_config_sha256": resources.config.config_sha256,
        "intent": {"path": intent.path.as_posix(), "sha256": intent.sha256},
        "raw_output_sha256": candidate.raw_output_sha256,
        "verification_sha256": candidate.verification_sha256,
        "adapter_sha256": candidate.adapter_sha256,
        "query_sha256": candidate.query_sha256,
        "evaluation": (
            None
            if evaluation_written is None
            else {
                "path": evaluation_written.path.as_posix(),
                "sha256": evaluation_written.sha256,
            }
        ),
        "behavioral_credit_eligible": (
            False if evaluation is None else evaluation.behavioral_credit_eligible
        ),
        "behavior_correct": False
        if evaluation is None
        else evaluation.behavior_correct,
        "correction_success": (
            None if evaluation is None else evaluation.correction_success
        ),
        "failure": (
            None
            if failure is None
            else {"error_type": failure[0], "message": failure[1]}
        ),
        "cleanup_errors": list(cleanup_errors),
        "generated_artifacts_removed": not cleanup_errors,
        "hidden_labels_available_to_model": False,
        "final_test_records_used": False,
        "research_result": False,
        "performance_benchmark": False,
    }


def _read_bytes(path: Path, *, label: str) -> bytes:
    try:
        return path.read_bytes()
    except FileNotFoundError as error:
        raise SFTGateError(f"{label} does not exist: {path}") from error
    except OSError as error:
        raise SFTGateError(f"cannot read {label}: {error}") from error


def _json_object(data: bytes, *, label: str) -> Mapping[str, object]:
    try:
        decoded = json.loads(data)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise SFTGateError(f"{label} is not valid JSON: {error}") from error
    return _mapping(decoded, label=label)


def _mapping(value: object, *, label: str) -> Mapping[str, object]:
    if not isinstance(value, dict) or any(not isinstance(key, str) for key in value):
        raise SFTGateError(f"{label} must be a JSON object")
    return cast(Mapping[str, object], value)


def _require_keys(
    value: Mapping[str, object], expected: set[str], *, label: str
) -> None:
    if set(value) != expected:
        missing = sorted(expected - set(value))
        extra = sorted(set(value) - expected)
        raise SFTGateError(f"{label} keys differ: missing={missing}, extra={extra}")


def _text(value: object, *, label: str) -> str:
    if not isinstance(value, str) or not value:
        raise SFTGateError(f"{label} must be non-empty text")
    return value


def _digest(value: object, *, label: str) -> str:
    text = _text(value, label=label)
    if len(text) != 64 or any(
        character not in "0123456789abcdef" for character in text
    ):
        raise SFTGateError(f"{label} must be a lowercase SHA-256 digest")
    return text


def _utc_text(value: datetime) -> str:
    return value.isoformat().replace("+00:00", "Z")
