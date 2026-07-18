"""Materialize the reviewed Issue 015R projection, contract, and split inputs."""

from __future__ import annotations

import hashlib
import json
import os
from collections import defaultdict
from pathlib import Path

from cvf_iotql.compiler import (
    CompiledRecord,
    CompiledRecordType,
    compile_feedback_dataset,
    load_compiler_config,
)
from cvf_iotql.feedback.native_evidence import load_native_evidence_report
from cvf_iotql.feedback.operational import (
    EvaluatorContractRecord,
    FeedbackEvaluatorContract,
    OperationalFeedback,
    OperationalFeedbackProjection,
    build_projection_record,
    canonical_json_bytes,
    evaluator_contract_record_payload,
    load_evaluator_contract,
    load_operational_projection,
    projection_record_payload,
)
from cvf_iotql.training.split_artifacts import (
    build_split_training_artifacts,
    write_split_training_artifact,
)

ROOT = Path(__file__).resolve().parents[1]
COMPILER_CONFIG = ROOT / "configs/feedback/compiler-pilot.toml"
PROJECTION_PATH = ROOT / "data/annotations/pilot-operational-feedback-v1.json"
CONTRACT_PATH = ROOT / "data/evaluator/pilot-feedback-evaluator-contract-v1.json"
SPLIT_ROOT = ROOT / "data/model_inputs/pilot-operational-v1"


OPERATIONAL_FEEDBACK = {
    "feedback-qd-01-correction-draft-v2": OperationalFeedback(
        diagnosis=("wrong_grouping",),
        operational_critique=(
            "The query drops DeviceId from the existing required device-and-time "
            "grouping, diluting an independently evaluated publisher into a fleet "
            "mean."
        ),
        apply_when=(
            "the query seeks device-level deviations",
            "devices have independent publication-rate baselines",
        ),
        do_not_apply_when=(
            "the stated task is an intentional fleet-capacity aggregate",
        ),
        desired_changes=(
            "For independently evaluated devices, add DeviceId only to the "
            "existing required grouping dimensions; preserve the aggregation and "
            "every other grouping dimension.",
        ),
    ),
    "feedback-qd-02-correction-draft-v2": OperationalFeedback(
        diagnosis=("wrong_time_bin",),
        operational_critique=(
            "The coarse time bin averages a short, bounded device-level "
            "publication burst below the detection threshold, so the burst is "
            "missed."
        ),
        apply_when=(
            "the operationally relevant publication burst is shorter than the "
            "current reporting bin",
        ),
        do_not_apply_when=("the task explicitly requests coarse batch reporting",),
        desired_changes=(
            "Use a time bin fine enough to retain detection of the bounded "
            "device-level publication burst while preserving the required "
            "grouping dimensions.",
        ),
    ),
    "feedback-qd-05-correction-draft-v2": OperationalFeedback(
        diagnosis=("missing_as_zero",),
        operational_critique=(
            "Zero coercion erases missing-observation evidence. An absent expected "
            "sample can support a missingness finding, but does not by itself "
            "confirm communication loss."
        ),
        apply_when=(
            "the metric has a meaningful physical zero",
            "the expected sampling sequence is known",
        ),
        do_not_apply_when=(
            "the metric is an event count where no event semantically means zero",
        ),
        desired_changes=(
            "Preserve missing-observation evidence separately from physical zero; "
            "do not claim confirmed communication loss without an independent "
            "completeness or persistence rule.",
        ),
    ),
    "feedback-qd-07-correction-draft-v2": OperationalFeedback(
        diagnosis=("missing_operating_state_context",),
        operational_critique=(
            "The query ignores a query-visible OperatingMode whose effective "
            "interval covers the analysis time or whose observation age is within "
            "the configured maximum age, so normal high-temperature states are "
            "treated like cooling."
        ),
        apply_when=(
            "the asset is a sterilizer",
            "OperatingMode covers the analysis time through its effective interval "
            "or is within the configured maximum age",
            "the temperature unit is Celsius",
        ),
        do_not_apply_when=(
            "operating state is absent, outside its effective interval, or older "
            "than the configured maximum age",
            "the asset is refrigeration equipment",
        ),
        desired_changes=(
            "Condition expected temperature on OperatingMode only when its "
            "effective interval covers the analysis time or its observation age is "
            "within the configured maximum age; otherwise abstain.",
        ),
    ),
    "feedback-qd-09-correction-draft-v2": OperationalFeedback(
        diagnosis=("global_threshold",),
        operational_critique=(
            "OperatingMode remains query-visible, but the query collapses "
            "state-specific temperature thresholds into one global threshold."
        ),
        apply_when=(
            "query-visible OperatingMode remains available and current",
            "normal bounds differ by operating state",
            "the metric unit is controlled",
        ),
        do_not_apply_when=(
            "one homogeneous state and unit has a deliberately global bound",
        ),
        desired_changes=(
            "When query-visible OperatingMode remains available, retain its "
            "state-specific thresholds instead of collapsing them into one global "
            "bound.",
        ),
    ),
    "feedback-qd-10-correction-draft-v2": OperationalFeedback(
        diagnosis=("wrong_timestamp",),
        operational_critique=(
            "The query attributes device behavior to IngestionTime. EventTime must "
            "carry behavioral attribution while IngestionTime remains the causal "
            "availability cutoff, retaining late-arrival delay and excluding "
            "post-cutoff rows."
        ),
        apply_when=(
            "the task asks when behavior occurred at the device",
            "event and ingestion timestamps are separately available",
            "analysis_end is the explicit causal availability cutoff",
        ),
        do_not_apply_when=(
            "the task explicitly measures ingestion-pipeline arrival health",
        ),
        desired_changes=(
            "Attribute device behavior on EventTime while using IngestionTime at or "
            "before analysis_end as the data-availability cutoff; retain late-arrival "
            "delay and exclude post-cutoff data.",
        ),
    ),
    "feedback-qd-07-abstention-draft-v2": OperationalFeedback(
        diagnosis=("missing_operating_state_context",),
        operational_critique=(
            "No query-visible OperatingMode has an effective interval covering the "
            "analysis time or an observation age within the configured maximum, so "
            "a state-conditioned correction would assume unavailable context."
        ),
        apply_when=(
            "the asset is a sterilizer",
            "OperatingMode covers the analysis time through its effective interval "
            "or is within the configured maximum age",
            "the temperature unit is Celsius",
        ),
        do_not_apply_when=(
            "operating state is absent, outside its effective interval, or older "
            "than the configured maximum age",
            "the asset is refrigeration equipment",
        ),
        desired_changes=(
            "Condition expected temperature on OperatingMode only when its "
            "effective interval covers the analysis time or its observation age is "
            "within the configured maximum age; otherwise abstain.",
        ),
    ),
}


def main() -> int:
    """Build every committed remediation input deterministically."""
    compiler_config = load_compiler_config(COMPILER_CONFIG.relative_to(ROOT))
    dataset = compile_feedback_dataset(compiler_config)
    by_episode: dict[str, list[CompiledRecord]] = defaultdict(list)
    for record in dataset.records:
        by_episode[record.source_feedback_episode_id].append(record)
    if set(by_episode) != set(OPERATIONAL_FEEDBACK):
        raise RuntimeError("operational feedback does not cover source episodes")

    source_records = []
    for episode_id, feedback in OPERATIONAL_FEEDBACK.items():
        compiled = by_episode[episode_id][0]
        source_records.append(
            build_projection_record(
                projection_record_id=(
                    episode_id.replace("feedback-", "operational-").replace(
                        "-draft-v2", "-v1"
                    )
                ),
                source_episode_id=episode_id,
                source_episode_sha256=compiled.source_feedback.episode_sha256,
                model_visible=feedback,
            )
        )
    projection_records_hash = hashlib.sha256(
        canonical_json_bytes(
            [projection_record_payload(item) for item in source_records]
        )
    ).hexdigest()
    review_hashes = {
        record.provenance.feedback_review_basis_sha256 for record in dataset.records
    }
    if len(review_hashes) != 1:
        raise RuntimeError("compiled records have mixed review bases")
    projection = OperationalFeedbackProjection(
        schema_version=1,
        projection_id="pilot-operational-feedback-v1",
        projection_version=1,
        projection_status="engineering_review_candidate",
        human_review_required_for_scientific_use=True,
        source_catalog_id=dataset.manifest.feedback_catalog_id,
        source_catalog_version=2,
        source_catalog_sha256=next(iter(review_hashes)),
        records_sha256=projection_records_hash,
        records=tuple(source_records),
    )
    projection_payload = {
        "schema_version": projection.schema_version,
        "projection_id": projection.projection_id,
        "projection_version": projection.projection_version,
        "projection_status": projection.projection_status,
        "human_review_required_for_scientific_use": (
            projection.human_review_required_for_scientific_use
        ),
        "source_catalog_id": projection.source_catalog_id,
        "source_catalog_version": projection.source_catalog_version,
        "source_catalog_sha256": projection.source_catalog_sha256,
        "records_sha256": projection.records_sha256,
        "records": [projection_record_payload(item) for item in projection.records],
    }
    projection_file_hash = _write_pretty(PROJECTION_PATH, projection_payload)
    loaded_projection = load_operational_projection(PROJECTION_PATH)
    if loaded_projection != projection:
        raise RuntimeError("projection changed during write/reload")

    native_report = load_native_evidence_report()
    contract_records = tuple(
        _contract_record(by_episode[episode_id]) for episode_id in OPERATIONAL_FEEDBACK
    )
    contract_records_hash = hashlib.sha256(
        canonical_json_bytes(
            [evaluator_contract_record_payload(item) for item in contract_records]
        )
    ).hexdigest()
    contract = FeedbackEvaluatorContract(
        schema_version=1,
        contract_id="pilot-feedback-evaluator-contract-v1",
        contract_version=1,
        source_catalog_id=projection.source_catalog_id,
        source_catalog_sha256=projection.source_catalog_sha256,
        native_evidence_report_id=native_report.report_id,
        native_evidence_report_sha256=native_report.report_sha256,
        records_sha256=contract_records_hash,
        records=contract_records,
    )
    contract_payload = {
        "schema_version": contract.schema_version,
        "contract_id": contract.contract_id,
        "contract_version": contract.contract_version,
        "source_catalog_id": contract.source_catalog_id,
        "source_catalog_sha256": contract.source_catalog_sha256,
        "native_evidence_report_id": contract.native_evidence_report_id,
        "native_evidence_report_sha256": contract.native_evidence_report_sha256,
        "records_sha256": contract.records_sha256,
        "records": [
            evaluator_contract_record_payload(item) for item in contract.records
        ],
    }
    contract_file_hash = _write_pretty(CONTRACT_PATH, contract_payload)
    loaded_contract = load_evaluator_contract(CONTRACT_PATH)
    if loaded_contract != contract:
        raise RuntimeError("evaluator contract changed during write/reload")

    split_hashes: dict[str, str] = {}
    for artifact in build_split_training_artifacts(
        dataset,
        projection=loaded_projection,
        evaluator_contract=loaded_contract,
        native_evidence_report=native_report,
    ):
        path = SPLIT_ROOT / artifact.split.value / "artifact.json"
        split_hashes[artifact.split.value] = write_split_training_artifact(
            path, artifact
        )

    print(
        json.dumps(
            {
                "projection_file_sha256": projection_file_hash,
                "projection_records_sha256": projection.records_sha256,
                "evaluator_contract_file_sha256": contract_file_hash,
                "evaluator_contract_records_sha256": contract.records_sha256,
                "split_file_sha256s": split_hashes,
            },
            sort_keys=True,
        )
    )
    return 0


def _contract_record(records: list[CompiledRecord]) -> EvaluatorContractRecord:
    typed = list(records)
    sft = next(
        record for record in typed if record.record_type is CompiledRecordType.SFT
    )
    feedback = sft.source_feedback
    provenance = sft.provenance
    accepted_fixture_id = (
        provenance.source_fixture_id
        if feedback.target_kind == "corrected_query"
        else None
    )
    accepted_query_sha256 = (
        sft.chosen.revised_query_sha256
        if feedback.target_kind == "corrected_query"
        else None
    )
    policy_ids = tuple(
        sorted({item for record in typed for item in record.prompt.context_policy_ids})
    )
    bindings = feedback.native_evidence
    return EvaluatorContractRecord(
        source_episode_id=sft.source_feedback_episode_id,
        source_episode_sha256=feedback.episode_sha256,
        mutation_code=sft.mutation_code,
        principle_id=feedback.principle_id,
        source_fixture_id=provenance.source_fixture_id,
        source_fixture_version=provenance.source_fixture_version,
        normalized_source_sha256=provenance.normalized_source_sha256,
        accepted_fixture_id=accepted_fixture_id,
        accepted_query_sha256=accepted_query_sha256,
        defective_artifact_id=provenance.defective_artifact_id,
        defective_query_sha256=provenance.defective_query_sha256,
        target_kind=feedback.target_kind,
        expected_behavior=feedback.expected_behavior,
        evaluator_policy_ids=policy_ids,
        context_case_ids=tuple(item.context_case_id for item in bindings),
        context_sha256s=tuple(item.context_sha256 for item in bindings),
        native_evidence_ids=tuple(item.evidence_id for item in bindings),
        native_evidence_sha256s=tuple(item.evidence_sha256 for item in bindings),
    )


def _write_pretty(path: Path, payload: object) -> str:
    data = (
        json.dumps(payload, sort_keys=True, indent=2, ensure_ascii=False) + "\n"
    ).encode("utf-8")
    if path.exists():
        existing = path.read_bytes()
        if existing != data:
            raise RuntimeError(f"refusing to overwrite changed artifact: {path}")
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
    return hashlib.sha256(data).hexdigest()


if __name__ == "__main__":
    raise SystemExit(main())
