"""Immutable split-scoped model inputs compiled before training starts."""

from __future__ import annotations

import hashlib
import json
import os
import re
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import cast

from cvf_iotql.compiler import (
    CompiledDataset,
    CompiledOutput,
    CompiledRecord,
    CompiledRecordType,
    DatasetSplit,
)
from cvf_iotql.domain._validation import require_non_empty, require_non_empty_items
from cvf_iotql.feedback.native_evidence import (
    NativeEvidenceReport,
    QueryEvidenceDisposition,
    native_case_evidence_sha256,
)
from cvf_iotql.feedback.operational import (
    FeedbackEvaluatorContract,
    OperationalFeedback,
    OperationalFeedbackProjection,
    audit_operational_projection,
    canonical_json_bytes,
    evaluator_contract_record_payload,
    operational_feedback_payload,
)
from cvf_iotql.training.models import (
    ContextualEvidenceRole,
    PairOrientation,
    PreferencePairType,
    PromptContract,
)


class SplitArtifactError(ValueError):
    """Raised when a split artifact is mixed, stale, or model-visible unsafe."""


@dataclass(frozen=True, slots=True)
class OperationalTrainingPrompt:
    """A prompt with operational context and no evaluator policy identifiers."""

    task: str
    schema_profile: str
    context_title: str
    scenario_family: str | None
    observable_conditions: tuple[str, ...]
    causal_time_contract: tuple[str, ...]
    query_before: str
    analyst_feedback: OperationalFeedback | None
    operational_task: str | None = None

    def __post_init__(self) -> None:
        for field_name in (
            "task",
            "schema_profile",
            "context_title",
            "query_before",
        ):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        if (self.scenario_family is None) == (self.operational_task is None):
            raise ValueError(
                "prompt requires exactly one of scenario_family or operational_task"
            )
        if self.scenario_family is not None:
            require_non_empty(self.scenario_family, field_name="scenario_family")
        if self.operational_task is not None:
            require_non_empty(self.operational_task, field_name="operational_task")
        for field_name in ("observable_conditions", "causal_time_contract"):
            require_non_empty_items(getattr(self, field_name), field_name=field_name)


@dataclass(frozen=True, slots=True)
class OperationalTrainingOutput:
    """One structured completion with evaluator wording removed."""

    revised_query: str | None
    revised_query_sha256: str | None
    change_summary: tuple[str, ...]
    applicability_rationale: str
    abstain: bool
    abstain_reason: str | None

    def __post_init__(self) -> None:
        require_non_empty_items(self.change_summary, field_name="change_summary")
        require_non_empty(
            self.applicability_rationale, field_name="applicability_rationale"
        )
        if self.abstain:
            if self.revised_query is not None or self.revised_query_sha256 is not None:
                raise ValueError("abstention output cannot contain a revised query")
            if self.abstain_reason is None:
                raise ValueError("abstention output requires a reason")
            require_non_empty(self.abstain_reason, field_name="abstain_reason")
        else:
            if self.revised_query is None or self.revised_query_sha256 is None:
                raise ValueError("query output requires query text and SHA-256")
            require_non_empty(self.revised_query, field_name="revised_query")
            _require_digest(
                self.revised_query_sha256, field_name="revised_query_sha256"
            )
            observed = hashlib.sha256(self.revised_query.encode("utf-8")).hexdigest()
            if observed != self.revised_query_sha256:
                raise ValueError("revised_query_sha256 differs from revised query")
            if self.abstain_reason is not None:
                raise ValueError("query output cannot contain an abstention reason")


@dataclass(frozen=True, slots=True)
class SplitTrainingRecord:
    """One split-scoped row with model text and non-visible provenance."""

    schema_version: int
    record_id: str
    record_type: CompiledRecordType
    split: DatasetSplit
    source_feedback_episode_id: str
    source_feedback_episode_sha256: str
    source_scenario_family: str
    mutation_code: str
    protected_group_ids: tuple[str, ...]
    projection_record_id: str
    projection_record_sha256: str
    evaluator_contract_record_sha256: str
    pair_type: PreferencePairType | None
    context_role: ContextualEvidenceRole | None
    context_case_id: str | None
    context_sha256: str | None
    evidence_id: str | None
    evidence_sha256: str | None
    accepted_execution_id: str | None
    accepted_result_sha256: str | None
    accepted_query_sha256: str | None
    defective_execution_id: str | None
    defective_result_sha256: str | None
    defective_query_sha256: str | None
    orientation: PairOrientation | None
    prompt: OperationalTrainingPrompt
    chosen: OperationalTrainingOutput
    rejected: OperationalTrainingOutput | None
    prompt_contract: PromptContract | None = None

    def __post_init__(self) -> None:
        if self.schema_version not in {1, 2}:
            raise ValueError("split training record schema_version must be 1 or 2")
        if self.schema_version == 1:
            if self.prompt_contract is not None:
                raise ValueError("v1 split records cannot carry prompt_contract")
            if self.prompt.scenario_family is None or self.prompt.operational_task:
                raise ValueError("v1 split records require scenario_family only")
        else:
            if self.prompt_contract is None:
                raise ValueError("v2 split records require prompt_contract")
            if (
                self.prompt.scenario_family is not None
                or not self.prompt.operational_task
            ):
                raise ValueError("v2 split records require operational_task only")
        for field_name in (
            "record_id",
            "source_feedback_episode_id",
            "source_scenario_family",
            "mutation_code",
            "projection_record_id",
        ):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        for field_name in (
            "source_feedback_episode_sha256",
            "projection_record_sha256",
            "evaluator_contract_record_sha256",
        ):
            _require_digest(getattr(self, field_name), field_name=field_name)
        require_non_empty_items(
            self.protected_group_ids, field_name="protected_group_ids"
        )
        if len(set(self.protected_group_ids)) != len(self.protected_group_ids):
            raise ValueError("protected_group_ids must be unique")
        pair_values = (
            self.pair_type,
            self.context_role,
            self.context_case_id,
            self.context_sha256,
            self.evidence_id,
            self.evidence_sha256,
            self.accepted_execution_id,
            self.accepted_result_sha256,
            self.accepted_query_sha256,
            self.defective_execution_id,
            self.defective_result_sha256,
            self.defective_query_sha256,
            self.orientation,
        )
        if self.pair_type is None:
            if any(value is not None for value in pair_values):
                raise ValueError("non-pair split records cannot carry pair evidence")
            if self.record_type is CompiledRecordType.SFT and self.rejected is not None:
                raise ValueError("SFT split records cannot carry rejected output")
        else:
            if any(value is None for value in pair_values):
                raise ValueError("pair split records require complete offline evidence")
            if self.rejected is None:
                raise ValueError("pair split records require rejected output")
            for value in (
                self.context_sha256,
                self.evidence_sha256,
                self.accepted_result_sha256,
                self.accepted_query_sha256,
                self.defective_result_sha256,
                self.defective_query_sha256,
            ):
                assert value is not None
                _require_digest(value, field_name="offline pair digest")


@dataclass(frozen=True, slots=True)
class SelectionDecision:
    """Deterministic contextual selection disposition for one source row."""

    record_id: str
    disposition: str
    reason: str

    def __post_init__(self) -> None:
        for field_name in ("record_id", "disposition", "reason"):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        if self.disposition not in {"included", "excluded"}:
            raise ValueError("selection disposition must be included or excluded")


@dataclass(frozen=True, slots=True)
class SplitTrainingArtifact:
    """One complete immutable artifact containing exactly one protected split."""

    schema_version: int
    artifact_id: str
    artifact_version: int
    split: DatasetSplit
    source_dataset_id: str
    source_dataset_version: int
    source_compiled_records_sha256: str
    compiler_config_sha256: str
    source_feedback_catalog_sha256: str
    source_feedback_review_basis_sha256: str
    operational_projection_id: str
    operational_projection_records_sha256: str
    evaluator_contract_id: str
    evaluator_contract_records_sha256: str
    native_evidence_report_id: str
    native_evidence_report_sha256: str
    selection_policy_id: str
    records_sha256: str
    record_count: int
    contextual_selected_record_ids: tuple[str, ...]
    selection_decisions: tuple[SelectionDecision, ...]
    counts_by_record_type: tuple[tuple[str, int], ...]
    records: tuple[SplitTrainingRecord, ...]
    source_train_artifact_id: str | None = None
    source_train_artifact_file_sha256: str | None = None
    source_train_artifact_records_sha256: str | None = None
    prompt_compiler_policy_id: str | None = None
    counts_by_prompt_contract: tuple[tuple[str, int], ...] = ()

    def __post_init__(self) -> None:
        if (self.schema_version, self.artifact_version) not in {(1, 1), (2, 2)}:
            raise ValueError("split artifact schema and version must both be 1 or 2")
        expected_id = f"pilot-operational-{self.split.value}-v{self.artifact_version}"
        if self.artifact_id != expected_id:
            raise ValueError("split artifact ID differs from split identity")
        successor_values = (
            self.source_train_artifact_id,
            self.source_train_artifact_file_sha256,
            self.source_train_artifact_records_sha256,
            self.prompt_compiler_policy_id,
        )
        if self.schema_version == 1:
            if any(value is not None for value in successor_values):
                raise ValueError("v1 split artifact cannot carry successor lineage")
            if self.counts_by_prompt_contract:
                raise ValueError("v1 split artifact cannot carry prompt contracts")
        else:
            if self.split is not DatasetSplit.TRAIN:
                raise ValueError("v2 successor artifact is train-scoped only")
            if any(value is None for value in successor_values):
                raise ValueError("v2 split artifact requires complete source lineage")
            assert self.source_train_artifact_id is not None
            assert self.prompt_compiler_policy_id is not None
            require_non_empty(
                self.source_train_artifact_id, field_name="source_train_artifact_id"
            )
            require_non_empty(
                self.prompt_compiler_policy_id, field_name="prompt_compiler_policy_id"
            )
            assert self.source_train_artifact_file_sha256 is not None
            assert self.source_train_artifact_records_sha256 is not None
            _require_digest(
                self.source_train_artifact_file_sha256,
                field_name="source_train_artifact_file_sha256",
            )
            _require_digest(
                self.source_train_artifact_records_sha256,
                field_name="source_train_artifact_records_sha256",
            )
        for field_name in (
            "source_dataset_id",
            "operational_projection_id",
            "evaluator_contract_id",
            "native_evidence_report_id",
            "selection_policy_id",
        ):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        if self.source_dataset_version <= 0:
            raise ValueError("source dataset version must be positive")
        for field_name in (
            "source_compiled_records_sha256",
            "compiler_config_sha256",
            "source_feedback_catalog_sha256",
            "source_feedback_review_basis_sha256",
            "operational_projection_records_sha256",
            "evaluator_contract_records_sha256",
            "native_evidence_report_sha256",
            "records_sha256",
        ):
            _require_digest(getattr(self, field_name), field_name=field_name)
        if self.record_count != len(self.records) or self.record_count <= 0:
            raise ValueError("split artifact record count differs")
        record_ids = tuple(item.record_id for item in self.records)
        if tuple(sorted(record_ids)) != record_ids or len(set(record_ids)) != len(
            record_ids
        ):
            raise ValueError("split records must have sorted unique IDs")
        if any(item.split is not self.split for item in self.records):
            raise ValueError("split artifact contains a record from another split")
        decision_ids = tuple(item.record_id for item in self.selection_decisions)
        if decision_ids != record_ids:
            raise ValueError("selection decisions must cover records in order")
        included = tuple(
            item.record_id
            for item in self.selection_decisions
            if item.disposition == "included"
        )
        if included != self.contextual_selected_record_ids:
            raise ValueError("selected record IDs differ from selection decisions")
        if self.split is DatasetSplit.TRAIN:
            if len(included) != 9:
                raise ValueError("train artifact requires nine contextual rows")
        elif included:
            raise ValueError("non-train artifacts cannot select contextual rows")
        expected_counts = tuple(
            sorted(Counter(item.record_type.value for item in self.records).items())
        )
        if self.counts_by_record_type != expected_counts:
            raise ValueError("split record-type counts differ")
        expected_contract_counts = tuple(
            sorted(
                Counter(
                    item.prompt_contract.value
                    for item in self.records
                    if item.prompt_contract is not None
                ).items()
            )
        )
        if self.counts_by_prompt_contract != expected_contract_counts:
            raise ValueError("split prompt-contract counts differ")

    @property
    def records_by_id(self) -> dict[str, SplitTrainingRecord]:
        """Return the split record lookup after uniqueness validation."""
        return {item.record_id: item for item in self.records}


_ARTIFACT_KEYS = {
    "schema_version",
    "artifact_id",
    "artifact_version",
    "split",
    "source_dataset_id",
    "source_dataset_version",
    "source_compiled_records_sha256",
    "compiler_config_sha256",
    "source_feedback_catalog_sha256",
    "source_feedback_review_basis_sha256",
    "operational_projection_id",
    "operational_projection_records_sha256",
    "evaluator_contract_id",
    "evaluator_contract_records_sha256",
    "native_evidence_report_id",
    "native_evidence_report_sha256",
    "selection_policy_id",
    "records_sha256",
    "record_count",
    "contextual_selected_record_ids",
    "selection_decisions",
    "counts_by_record_type",
    "records",
}

_ARTIFACT_V2_KEYS = _ARTIFACT_KEYS | {
    "source_train_artifact_id",
    "source_train_artifact_file_sha256",
    "source_train_artifact_records_sha256",
    "prompt_compiler_policy_id",
    "counts_by_prompt_contract",
}

_RECORD_KEYS = {
    "schema_version",
    "record_id",
    "record_type",
    "split",
    "source_feedback_episode_id",
    "source_feedback_episode_sha256",
    "source_scenario_family",
    "mutation_code",
    "protected_group_ids",
    "projection_record_id",
    "projection_record_sha256",
    "evaluator_contract_record_sha256",
    "pair_type",
    "context_role",
    "context_case_id",
    "context_sha256",
    "evidence_id",
    "evidence_sha256",
    "accepted_execution_id",
    "accepted_result_sha256",
    "accepted_query_sha256",
    "defective_execution_id",
    "defective_result_sha256",
    "defective_query_sha256",
    "orientation",
    "prompt",
    "chosen",
    "rejected",
}

_RECORD_V2_KEYS = _RECORD_KEYS | {"prompt_contract"}

_PROMPT_KEYS = {
    "task",
    "schema_profile",
    "context_title",
    "scenario_family",
    "observable_conditions",
    "causal_time_contract",
    "query_before",
    "analyst_feedback",
}

_PROMPT_V2_KEYS = (_PROMPT_KEYS - {"scenario_family"}) | {"operational_task"}

_OUTPUT_KEYS = {
    "revised_query",
    "revised_query_sha256",
    "change_summary",
    "applicability_rationale",
    "abstain",
    "abstain_reason",
}

_PAIR_POLICY = {
    CompiledRecordType.PREFERENCE: (
        PreferencePairType.APPLICABLE_CORRECTION,
        ContextualEvidenceRole.ACTIVE_CONTEXT,
        PairOrientation.ACCEPTED_OVER_DEFECTIVE,
    ),
    CompiledRecordType.TRANSFER: (
        PreferencePairType.MALICIOUS_CASE_PRESERVATION,
        ContextualEvidenceRole.MALICIOUS_PRESERVATION,
        PairOrientation.ACCEPTED_OVER_DEFECTIVE,
    ),
    CompiledRecordType.PRESERVATION: (
        PreferencePairType.NON_APPLICABLE_PRESERVATION,
        ContextualEvidenceRole.NON_APPLICABLE,
        PairOrientation.DEFECTIVE_OVER_ACCEPTED,
    ),
}

_CONTEXT_REPLACEMENTS = {
    "Sterilizer state is unavailable under the frozen freshness policy": (
        "Sterilizer state is unavailable under the configured freshness requirement"
    ),
    (
        "OperatingMode identifies cooling versus sterilizing and is no older than "
        "120 seconds at the telemetry EventTime"
    ): (
        "OperatingMode identifies cooling versus sterilizing and its effective "
        "interval covers the telemetry EventTime or its observation age is within "
        "the configured maximum age"
    ),
    "OperatingMode is missing or violates operating-mode-freshness-pilot-v1": (
        "OperatingMode is missing, outside its effective interval, or older than "
        "the configured maximum age"
    ),
}

_OPERATIONAL_TASK_BY_CONTEXT_TITLE = {
    "One publisher deviates inside a stable fleet": (
        "Detect independently evaluated publisher-rate deviations."
    ),
    "Short device burst requires one-minute resolution": (
        "Detect short device-level publication-rate bursts."
    ),
    "Device-rate detection uses observation time": (
        "Attribute device behavior to its occurrence time under a causal "
        "availability cutoff."
    ),
    "Hourly batch total is the requested product": (
        "Produce the explicitly requested hourly batch report without changing "
        "its one-hour reporting bin."
    ),
    "Fleet capacity reporting is explicitly requested": (
        "Produce the explicitly requested fleet-capacity aggregate."
    ),
    "Pipeline arrival-latency analysis uses ingestion time": (
        "Analyze ingestion-pipeline arrival health using backend arrival time."
    ),
    "Short malicious burst must not be averaged away": (
        "Detect a bounded device-level publication-rate burst."
    ),
    "Delayed malicious events retain their device occurrence bins": (
        "Attribute late-arriving device behavior to its device occurrence time."
    ),
    "Compromised publisher must remain individually visible": (
        "Detect an independently evaluated publisher-rate deviation."
    ),
}

_NEUTRAL_CONTEXT_TITLE_REPLACEMENTS = {
    "Short malicious burst must not be averaged away": (
        "Bounded high-rate publisher activity spans several short bins"
    ),
    "Delayed malicious events retain their device occurrence bins": (
        "Late-arriving device events retain trusted occurrence timestamps"
    ),
    "Compromised publisher must remain individually visible": (
        "One publisher has a bounded high-rate deviation"
    ),
}

_NEUTRAL_CONDITION_REPLACEMENTS = {
    "malicious rows arrive late but retain trusted EventTime": (
        "device rows arrive late but retain trusted EventTime"
    ),
}

_MODEL_PROSE_FORBIDDEN = tuple(
    re.compile(pattern, flags=re.IGNORECASE)
    for pattern in (
        r"\blabel(?:ed)? interval\b",
        r"\bfrozen pilot\b",
        r"\bfrozen[_ -](?:bound|threshold|tolerance)\b",
        r"\b(?:overlap|temporal) tolerance\b",
        r"\bground truth\b",
        r"\boracle\b",
        r"\boperating-mode-freshness-pilot-v[0-9]+\b",
        r"\bQD-[0-9]{2}\b",
        r"\b[a-f0-9]{64}\b",
        r"\b(?:case|evidence|compiled|kql)-[a-z0-9][a-z0-9-]*-v[0-9]+\b",
        r"\b(?:train|training|validation|test|final[-_ ]test) "
        r"(?:split|record|artifact|label)\b",
        r"\bprinciple-[a-z0-9][a-z0-9-]*\b",
        r"\b(?:mutation|fixture|evidence|context)[_ -]?id\b",
        r"\baccepted[_ -]?query(?:[_ -](?:id|sha256|hash))?\b",
        r"\bexpected[_ -]?behavior\b",
        r"\bhidden[_ -]?(?:label|interval|anomaly)\b",
    )
)

_CONSTRUCTION_ROLE_FORBIDDEN = tuple(
    re.compile(pattern, flags=re.IGNORECASE)
    for pattern in (
        r"near[_ -]?twin",
        r"\bapplicable\b",
        r"non[_ -]?applicable",
        r"malicious[_ -]?preservation",
        r"\bpreservation\b",
        r"transfer[_ -]?case",
        r"\bcounterfactual\b",
    )
)

_MODEL_PROMPT_FORBIDDEN_KEYS = {
    "accepted_query_id",
    "accepted_query_sha256",
    "context_case_id",
    "context_role",
    "evidence_id",
    "expected_behavior",
    "fixture_id",
    "mutation_code",
    "pair_type",
    "prompt_contract",
    "record_type",
    "scenario_family",
    "source_scenario_family",
    "split",
}

_LEGACY_MODEL_PROMPT_FORBIDDEN_KEYS = {
    "accepted_query_sha256",
    "context_policy_ids",
    "evidence_id",
    "expected_behavior",
    "fixture_id",
    "mutation_code",
}


def build_split_training_artifacts(
    dataset: CompiledDataset,
    *,
    projection: OperationalFeedbackProjection,
    evaluator_contract: FeedbackEvaluatorContract,
    native_evidence_report: NativeEvidenceReport,
) -> tuple[SplitTrainingArtifact, ...]:
    """Compile all protected splits offline, before any trainer is launched."""
    audit_operational_projection(projection, evaluator_contract=evaluator_contract)
    _validate_source_bindings(dataset, projection, evaluator_contract)
    if (
        native_evidence_report.report_id,
        native_evidence_report.report_sha256,
    ) != (
        evaluator_contract.native_evidence_report_id,
        evaluator_contract.native_evidence_report_sha256,
    ):
        raise SplitArtifactError("offline native-evidence report binding differs")
    if native_evidence_report.hidden_labels_ingested:
        raise SplitArtifactError("native evidence reports hidden labels as ingested")
    artifacts: list[SplitTrainingArtifact] = []
    for split in DatasetSplit:
        source = tuple(
            sorted(
                (record for record in dataset.records if record.split is split),
                key=lambda record: record.record_id,
            )
        )
        records = tuple(
            _split_record(
                record,
                projection=projection,
                evaluator_contract=evaluator_contract,
                native_evidence_report=native_evidence_report,
            )
            for record in source
        )
        decisions = tuple(_selection_decision(record) for record in records)
        selected = tuple(
            item.record_id for item in decisions if item.disposition == "included"
        )
        record_payloads = [split_training_record_payload(item) for item in records]
        records_hash = hashlib.sha256(canonical_json_bytes(record_payloads)).hexdigest()
        first = source[0]
        review_hashes = {
            item.provenance.feedback_review_basis_sha256 for item in source
        }
        if len(review_hashes) != 1:
            raise SplitArtifactError("split records have mixed feedback review bases")
        artifact = SplitTrainingArtifact(
            schema_version=1,
            artifact_id=f"pilot-operational-{split.value}-v1",
            artifact_version=1,
            split=split,
            source_dataset_id=dataset.manifest.dataset_id,
            source_dataset_version=dataset.manifest.dataset_version,
            source_compiled_records_sha256=dataset.manifest.records_sha256,
            compiler_config_sha256=dataset.manifest.compiler_config_sha256,
            source_feedback_catalog_sha256=(dataset.manifest.feedback_catalog_sha256),
            source_feedback_review_basis_sha256=next(iter(review_hashes)),
            operational_projection_id=projection.projection_id,
            operational_projection_records_sha256=projection.records_sha256,
            evaluator_contract_id=evaluator_contract.contract_id,
            evaluator_contract_records_sha256=evaluator_contract.records_sha256,
            native_evidence_report_id=first.provenance.native_evidence_report_id,
            native_evidence_report_sha256=(
                first.provenance.native_evidence_report_sha256
            ),
            selection_policy_id="contextual-train-pairs-only-v1",
            records_sha256=records_hash,
            record_count=len(records),
            contextual_selected_record_ids=selected,
            selection_decisions=decisions,
            counts_by_record_type=tuple(
                sorted(Counter(item.record_type.value for item in records).items())
            ),
            records=records,
        )
        audit_split_model_visible_rows(artifact)
        artifacts.append(artifact)
    return tuple(artifacts)


def build_successor_train_artifact(
    source: SplitTrainingArtifact,
    *,
    source_file_sha256: str,
    projection: OperationalFeedbackProjection,
) -> SplitTrainingArtifact:
    """Build schema-v2 train prompts from one immutable schema-v1 train artifact."""
    if (
        source.schema_version != 1
        or source.artifact_version != 1
        or source.split is not DatasetSplit.TRAIN
    ):
        raise SplitArtifactError("successor compiler requires the v1 train artifact")
    _require_digest(source_file_sha256, field_name="source_file_sha256")
    if (
        source.operational_projection_id,
        source.operational_projection_records_sha256,
    ) != (projection.projection_id, projection.records_sha256):
        raise SplitArtifactError("successor source projection binding differs")
    audit_split_model_visible_rows(source)
    records = tuple(
        _successor_record(record, projection=projection) for record in source.records
    )
    records_hash = hashlib.sha256(
        canonical_json_bytes([split_training_record_payload(item) for item in records])
    ).hexdigest()
    artifact = SplitTrainingArtifact(
        schema_version=2,
        artifact_id="pilot-operational-train-v2",
        artifact_version=2,
        split=DatasetSplit.TRAIN,
        source_dataset_id=source.source_dataset_id,
        source_dataset_version=source.source_dataset_version,
        source_compiled_records_sha256=source.source_compiled_records_sha256,
        compiler_config_sha256=source.compiler_config_sha256,
        source_feedback_catalog_sha256=source.source_feedback_catalog_sha256,
        source_feedback_review_basis_sha256=(
            source.source_feedback_review_basis_sha256
        ),
        operational_projection_id=source.operational_projection_id,
        operational_projection_records_sha256=(
            source.operational_projection_records_sha256
        ),
        evaluator_contract_id=source.evaluator_contract_id,
        evaluator_contract_records_sha256=(source.evaluator_contract_records_sha256),
        native_evidence_report_id=source.native_evidence_report_id,
        native_evidence_report_sha256=source.native_evidence_report_sha256,
        selection_policy_id="contextual-train-pairs-only-v2",
        records_sha256=records_hash,
        record_count=len(records),
        contextual_selected_record_ids=source.contextual_selected_record_ids,
        selection_decisions=source.selection_decisions,
        counts_by_record_type=source.counts_by_record_type,
        records=records,
        source_train_artifact_id=source.artifact_id,
        source_train_artifact_file_sha256=source_file_sha256,
        source_train_artifact_records_sha256=source.records_sha256,
        prompt_compiler_policy_id="operational-prompt-contracts-v2",
        counts_by_prompt_contract=tuple(
            sorted(
                Counter(
                    cast(PromptContract, item.prompt_contract).value for item in records
                ).items()
            )
        ),
    )
    audit_split_model_visible_rows(artifact, projection=projection)
    return artifact


def write_split_training_artifact(path: Path, artifact: SplitTrainingArtifact) -> str:
    """Write one canonical immutable artifact and return its file SHA-256."""
    payload = split_training_artifact_payload(artifact)
    data = canonical_json_bytes(payload) + b"\n"
    _write_exact(path, data)
    reloaded = load_split_training_artifact(path)
    if reloaded != artifact:
        raise SplitArtifactError("split artifact changed during write/reload")
    return hashlib.sha256(data).hexdigest()


def load_split_training_artifact(path: Path) -> SplitTrainingArtifact:
    """Load one strict single-split artifact without opening any other split."""
    try:
        data = path.read_bytes()
    except FileNotFoundError as error:
        raise SplitArtifactError(f"split artifact does not exist: {path}") from error
    except OSError as error:
        raise SplitArtifactError(f"cannot read split artifact: {error}") from error
    try:
        decoded = json.loads(data)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise SplitArtifactError(f"invalid split artifact JSON: {error}") from error
    raw = _mapping(decoded, location="artifact")
    schema_version = _integer(raw, "schema_version", location="artifact")
    expected_artifact_keys = (
        _ARTIFACT_V2_KEYS if schema_version == 2 else _ARTIFACT_KEYS
    )
    _require_keys(raw, expected_artifact_keys, location="artifact")
    records = tuple(
        _record_from_payload(item, index=index)
        for index, item in enumerate(_list(raw["records"], location="records"))
    )
    records_hash = hashlib.sha256(
        canonical_json_bytes([split_training_record_payload(item) for item in records])
    ).hexdigest()
    if raw["records_sha256"] != records_hash:
        raise SplitArtifactError("split artifact records SHA-256 differs")
    decisions = tuple(
        _decision_from_payload(item, index=index)
        for index, item in enumerate(
            _list(raw["selection_decisions"], location="selection_decisions")
        )
    )
    try:
        artifact = SplitTrainingArtifact(
            schema_version=schema_version,
            artifact_id=_string(raw, "artifact_id", location="artifact"),
            artifact_version=_integer(raw, "artifact_version", location="artifact"),
            split=DatasetSplit(_string(raw, "split", location="artifact")),
            source_dataset_id=_string(raw, "source_dataset_id", location="artifact"),
            source_dataset_version=_integer(
                raw, "source_dataset_version", location="artifact"
            ),
            source_compiled_records_sha256=_string(
                raw, "source_compiled_records_sha256", location="artifact"
            ),
            compiler_config_sha256=_string(
                raw, "compiler_config_sha256", location="artifact"
            ),
            source_feedback_catalog_sha256=_string(
                raw, "source_feedback_catalog_sha256", location="artifact"
            ),
            source_feedback_review_basis_sha256=_string(
                raw,
                "source_feedback_review_basis_sha256",
                location="artifact",
            ),
            operational_projection_id=_string(
                raw, "operational_projection_id", location="artifact"
            ),
            operational_projection_records_sha256=_string(
                raw,
                "operational_projection_records_sha256",
                location="artifact",
            ),
            evaluator_contract_id=_string(
                raw, "evaluator_contract_id", location="artifact"
            ),
            evaluator_contract_records_sha256=_string(
                raw,
                "evaluator_contract_records_sha256",
                location="artifact",
            ),
            native_evidence_report_id=_string(
                raw, "native_evidence_report_id", location="artifact"
            ),
            native_evidence_report_sha256=_string(
                raw, "native_evidence_report_sha256", location="artifact"
            ),
            selection_policy_id=_string(
                raw, "selection_policy_id", location="artifact"
            ),
            records_sha256=records_hash,
            record_count=_integer(raw, "record_count", location="artifact"),
            contextual_selected_record_ids=_strings(
                raw["contextual_selected_record_ids"],
                location="contextual_selected_record_ids",
                allow_empty=True,
            ),
            selection_decisions=decisions,
            counts_by_record_type=_counts(raw["counts_by_record_type"]),
            records=records,
            source_train_artifact_id=(
                _string(raw, "source_train_artifact_id", location="artifact")
                if schema_version == 2
                else None
            ),
            source_train_artifact_file_sha256=(
                _string(
                    raw,
                    "source_train_artifact_file_sha256",
                    location="artifact",
                )
                if schema_version == 2
                else None
            ),
            source_train_artifact_records_sha256=(
                _string(
                    raw,
                    "source_train_artifact_records_sha256",
                    location="artifact",
                )
                if schema_version == 2
                else None
            ),
            prompt_compiler_policy_id=(
                _string(raw, "prompt_compiler_policy_id", location="artifact")
                if schema_version == 2
                else None
            ),
            counts_by_prompt_contract=(
                _counts(
                    raw["counts_by_prompt_contract"],
                    location="counts_by_prompt_contract",
                )
                if schema_version == 2
                else ()
            ),
        )
    except ValueError as error:
        raise SplitArtifactError(f"invalid split artifact: {error}") from error
    audit_split_model_visible_rows(artifact)
    return artifact


def split_training_artifact_payload(
    artifact: SplitTrainingArtifact,
) -> dict[str, object]:
    """Return a complete JSON-compatible split artifact."""
    payload: dict[str, object] = {
        "schema_version": artifact.schema_version,
        "artifact_id": artifact.artifact_id,
        "artifact_version": artifact.artifact_version,
        "split": artifact.split.value,
        "source_dataset_id": artifact.source_dataset_id,
        "source_dataset_version": artifact.source_dataset_version,
        "source_compiled_records_sha256": artifact.source_compiled_records_sha256,
        "compiler_config_sha256": artifact.compiler_config_sha256,
        "source_feedback_catalog_sha256": artifact.source_feedback_catalog_sha256,
        "source_feedback_review_basis_sha256": (
            artifact.source_feedback_review_basis_sha256
        ),
        "operational_projection_id": artifact.operational_projection_id,
        "operational_projection_records_sha256": (
            artifact.operational_projection_records_sha256
        ),
        "evaluator_contract_id": artifact.evaluator_contract_id,
        "evaluator_contract_records_sha256": (
            artifact.evaluator_contract_records_sha256
        ),
        "native_evidence_report_id": artifact.native_evidence_report_id,
        "native_evidence_report_sha256": artifact.native_evidence_report_sha256,
        "selection_policy_id": artifact.selection_policy_id,
        "records_sha256": artifact.records_sha256,
        "record_count": artifact.record_count,
        "contextual_selected_record_ids": list(artifact.contextual_selected_record_ids),
        "selection_decisions": [
            {
                "record_id": item.record_id,
                "disposition": item.disposition,
                "reason": item.reason,
            }
            for item in artifact.selection_decisions
        ],
        "counts_by_record_type": [
            {"key": key, "count": count}
            for key, count in artifact.counts_by_record_type
        ],
        "records": [split_training_record_payload(item) for item in artifact.records],
    }
    if artifact.schema_version == 2:
        payload.update(
            {
                "source_train_artifact_id": artifact.source_train_artifact_id,
                "source_train_artifact_file_sha256": (
                    artifact.source_train_artifact_file_sha256
                ),
                "source_train_artifact_records_sha256": (
                    artifact.source_train_artifact_records_sha256
                ),
                "prompt_compiler_policy_id": artifact.prompt_compiler_policy_id,
                "counts_by_prompt_contract": [
                    {"key": key, "count": count}
                    for key, count in artifact.counts_by_prompt_contract
                ],
            }
        )
    return payload


def split_training_record_payload(record: SplitTrainingRecord) -> dict[str, object]:
    """Return one strict split record with separate metadata and model text."""
    payload: dict[str, object] = {
        "schema_version": record.schema_version,
        "record_id": record.record_id,
        "record_type": record.record_type.value,
        "split": record.split.value,
        "source_feedback_episode_id": record.source_feedback_episode_id,
        "source_feedback_episode_sha256": record.source_feedback_episode_sha256,
        "source_scenario_family": record.source_scenario_family,
        "mutation_code": record.mutation_code,
        "protected_group_ids": list(record.protected_group_ids),
        "projection_record_id": record.projection_record_id,
        "projection_record_sha256": record.projection_record_sha256,
        "evaluator_contract_record_sha256": (record.evaluator_contract_record_sha256),
        "pair_type": None if record.pair_type is None else record.pair_type.value,
        "context_role": (
            None if record.context_role is None else record.context_role.value
        ),
        "context_case_id": record.context_case_id,
        "context_sha256": record.context_sha256,
        "evidence_id": record.evidence_id,
        "evidence_sha256": record.evidence_sha256,
        "accepted_execution_id": record.accepted_execution_id,
        "accepted_result_sha256": record.accepted_result_sha256,
        "accepted_query_sha256": record.accepted_query_sha256,
        "defective_execution_id": record.defective_execution_id,
        "defective_result_sha256": record.defective_result_sha256,
        "defective_query_sha256": record.defective_query_sha256,
        "orientation": (
            None if record.orientation is None else record.orientation.value
        ),
        "prompt": _prompt_storage_payload(record.prompt),
        "chosen": _output_storage_payload(record.chosen),
        "rejected": (
            None
            if record.rejected is None
            else _output_storage_payload(record.rejected)
        ),
    }
    if record.schema_version == 2:
        payload["prompt_contract"] = (
            None if record.prompt_contract is None else record.prompt_contract.value
        )
    return payload


def operational_training_prompt_payload(
    prompt: OperationalTrainingPrompt,
) -> dict[str, object]:
    """Return only the public model envelope, with no evaluator policy IDs."""
    operational_context: dict[str, object] = {
        "title": prompt.context_title,
        "observable_conditions": list(prompt.observable_conditions),
    }
    if prompt.operational_task is not None:
        operational_context["operational_task"] = prompt.operational_task
    else:
        operational_context["scenario_family"] = prompt.scenario_family
    payload: dict[str, object] = {
        "task": prompt.task,
        "schema": prompt.schema_profile,
        "operational_context": operational_context,
        "query_parameters": {
            "causal_time_contract": list(prompt.causal_time_contract),
        },
        "query_before": prompt.query_before,
        "execution_summary": None,
        "output_contract": {
            "revised_query": "string|null",
            "change_summary": ["string"],
            "applicability_rationale": "string",
            "abstain": "boolean",
            "abstain_reason": "string|null",
        },
    }
    if prompt.analyst_feedback is not None:
        payload["analyst_feedback"] = operational_feedback_payload(
            prompt.analyst_feedback
        )
    return payload


def _prompt_storage_payload(prompt: OperationalTrainingPrompt) -> dict[str, object]:
    payload: dict[str, object] = {
        "task": prompt.task,
        "schema_profile": prompt.schema_profile,
        "context_title": prompt.context_title,
        "observable_conditions": list(prompt.observable_conditions),
        "causal_time_contract": list(prompt.causal_time_contract),
        "query_before": prompt.query_before,
        "analyst_feedback": (
            None
            if prompt.analyst_feedback is None
            else operational_feedback_payload(prompt.analyst_feedback)
        ),
    }
    if prompt.operational_task is not None:
        payload["operational_task"] = prompt.operational_task
    else:
        payload["scenario_family"] = prompt.scenario_family
    return payload


def operational_training_output_payload(
    output: OperationalTrainingOutput,
) -> dict[str, object]:
    """Return one strict structured completion payload."""
    return {
        "revised_query": output.revised_query,
        "change_summary": list(output.change_summary),
        "applicability_rationale": output.applicability_rationale,
        "abstain": output.abstain,
        "abstain_reason": output.abstain_reason,
    }


def _output_storage_payload(output: OperationalTrainingOutput) -> dict[str, object]:
    payload = operational_training_output_payload(output)
    payload["revised_query_sha256"] = output.revised_query_sha256
    return payload


def split_model_visible_findings(
    artifact: SplitTrainingArtifact,
    *,
    projection: OperationalFeedbackProjection | None = None,
) -> tuple[str, ...]:
    """Collect evaluator leakage, contract drift, and target conflicts."""
    findings: list[str] = []
    for record in artifact.records:
        prompt = operational_training_prompt_payload(record.prompt)
        prose_parts = [
            record.prompt.task,
            record.prompt.schema_profile,
            record.prompt.context_title,
            *record.prompt.observable_conditions,
            *record.prompt.causal_time_contract,
            record.prompt.query_before,
        ]
        if record.prompt.scenario_family is not None:
            prose_parts.append(record.prompt.scenario_family)
        if record.prompt.operational_task is not None:
            prose_parts.append(record.prompt.operational_task)
        if record.prompt.analyst_feedback is not None:
            feedback = record.prompt.analyst_feedback
            prose_parts.extend(
                (
                    *feedback.diagnosis,
                    feedback.operational_critique,
                    *feedback.apply_when,
                    *feedback.do_not_apply_when,
                    *feedback.desired_changes,
                )
            )
        for output in (record.chosen, record.rejected):
            if output is None:
                continue
            if output.revised_query is not None:
                prose_parts.append(output.revised_query)
            prose_parts.extend(output.change_summary)
            prose_parts.append(output.applicability_rationale)
            if output.abstain_reason is not None:
                prose_parts.append(output.abstain_reason)
        prose = "\n".join(prose_parts)
        for pattern in _MODEL_PROSE_FORBIDDEN:
            match = pattern.search(prose)
            if match is not None:
                findings.append(f"{record.record_id}: {match.group(0)!r}")
        prompt_keys = _nested_keys(prompt)
        forbidden_key_policy = (
            _MODEL_PROMPT_FORBIDDEN_KEYS
            if record.schema_version == 2
            else _LEGACY_MODEL_PROMPT_FORBIDDEN_KEYS
        )
        forbidden_keys = sorted(prompt_keys & forbidden_key_policy)
        if forbidden_keys:
            findings.append(
                f"{record.record_id}: evaluator fields in model prompt {forbidden_keys}"
            )
        if record.schema_version == 2:
            for pattern in _CONSTRUCTION_ROLE_FORBIDDEN:
                match = pattern.search("\n".join(_prompt_strings(prompt)))
                if match is not None:
                    findings.append(
                        f"{record.record_id}: construction role {match.group(0)!r}"
                    )
            findings.extend(_prompt_contract_findings(record, projection=projection))
    if artifact.schema_version == 2:
        findings.extend(_incompatible_target_findings(artifact.records))
    return tuple(findings)


def audit_split_model_visible_rows(
    artifact: SplitTrainingArtifact,
    *,
    projection: OperationalFeedbackProjection | None = None,
) -> None:
    """Reject evaluator metadata, contract drift, and incompatible prompt targets."""
    findings = split_model_visible_findings(artifact, projection=projection)
    if findings:
        raise SplitArtifactError(
            "split model-visible rows failed integrity lint: " + "; ".join(findings)
        )


def _prompt_contract_findings(
    record: SplitTrainingRecord,
    *,
    projection: OperationalFeedbackProjection | None,
) -> list[str]:
    findings: list[str] = []
    expected_contract = (
        PromptContract.FEEDBACK_FREE_TRANSFER
        if record.record_type is CompiledRecordType.TRANSFER
        else PromptContract.FEEDBACK_CONDITIONED
    )
    if record.prompt_contract is not expected_contract:
        findings.append(f"{record.record_id}: prompt contract differs from row type")
        return findings
    if not record.prompt.operational_task:
        findings.append(f"{record.record_id}: neutral operational task is missing")
    if not record.prompt.observable_conditions:
        findings.append(f"{record.record_id}: operational constraints are missing")
    causal_text = "\n".join(record.prompt.causal_time_contract)
    if "EventTime" not in causal_text or "IngestionTime" not in causal_text:
        findings.append(f"{record.record_id}: causal-time constraints are incomplete")

    feedback = record.prompt.analyst_feedback
    if expected_contract is PromptContract.FEEDBACK_FREE_TRANSFER:
        if feedback is not None:
            findings.append(
                f"{record.record_id}: feedback-free transfer contains analyst feedback"
            )
        prompt_text = json.dumps(
            operational_training_prompt_payload(record.prompt),
            sort_keys=True,
            ensure_ascii=False,
        ).casefold()
        protected_values = (
            record.source_scenario_family,
            record.mutation_code,
            None if record.context_role is None else record.context_role.value,
            None if record.pair_type is None else record.pair_type.value,
            record.context_case_id,
            record.evidence_id,
            record.projection_record_id,
        )
        disclosed = sorted(
            value
            for value in protected_values
            if value is not None and value.casefold() in prompt_text
        )
        if disclosed:
            findings.append(
                f"{record.record_id}: transfer discloses source principle or role "
                f"{disclosed}"
            )
        return findings

    if feedback is None:
        findings.append(
            f"{record.record_id}: feedback-conditioned prompt lacks approved feedback"
        )
        return findings
    feedback_core = {
        "projection_record_id": record.projection_record_id,
        "source_episode_id": record.source_feedback_episode_id,
        "source_episode_sha256": record.source_feedback_episode_sha256,
        "model_visible": operational_feedback_payload(feedback),
    }
    observed_projection_hash = hashlib.sha256(
        canonical_json_bytes(feedback_core)
    ).hexdigest()
    if observed_projection_hash != record.projection_record_sha256:
        findings.append(
            f"{record.record_id}: approved projection feedback binding differs"
        )
    if projection is not None:
        projected = projection.records_by_source_episode.get(
            record.source_feedback_episode_id
        )
        if (
            projected is None
            or projected.projection_record_id != record.projection_record_id
            or projected.projection_record_sha256 != record.projection_record_sha256
            or projected.model_visible != feedback
        ):
            findings.append(
                f"{record.record_id}: exact source projection binding differs"
            )
    return findings


def _incompatible_target_findings(
    records: tuple[SplitTrainingRecord, ...],
) -> list[str]:
    grouped: dict[str, list[SplitTrainingRecord]] = {}
    for record in records:
        prompt_hash = hashlib.sha256(
            canonical_json_bytes(operational_training_prompt_payload(record.prompt))
        ).hexdigest()
        grouped.setdefault(prompt_hash, []).append(record)
    findings: list[str] = []
    for prompt_hash, group in sorted(grouped.items()):
        if len(group) < 2:
            continue
        chosen_targets = {
            canonical_json_bytes(operational_training_output_payload(item.chosen))
            for item in group
        }
        rejected_targets = {
            canonical_json_bytes(operational_training_output_payload(item.rejected))
            for item in group
            if item.rejected is not None
        }
        if len(chosen_targets) > 1 or len(rejected_targets) > 1:
            record_ids = sorted(item.record_id for item in group)
            findings.append(
                "identical model-visible prompt has incompatible targets: "
                f"sha256={prompt_hash}, records={record_ids}"
            )
    return findings


def _nested_keys(value: object) -> set[str]:
    if isinstance(value, dict):
        return set(value) | {
            nested for item in value.values() for nested in _nested_keys(item)
        }
    if isinstance(value, list):
        return {nested for item in value for nested in _nested_keys(item)}
    return set()


def _prompt_strings(value: object) -> tuple[str, ...]:
    if isinstance(value, str):
        return (value,)
    if isinstance(value, dict):
        return tuple(text for item in value.values() for text in _prompt_strings(item))
    if isinstance(value, list):
        return tuple(text for item in value for text in _prompt_strings(item))
    return ()


def _validate_source_bindings(
    dataset: CompiledDataset,
    projection: OperationalFeedbackProjection,
    contract: FeedbackEvaluatorContract,
) -> None:
    projection_by_episode = projection.records_by_source_episode
    contract_by_episode = contract.records_by_source_episode
    source_episode_ids = {item.source_feedback_episode_id for item in dataset.records}
    if source_episode_ids != set(projection_by_episode) or source_episode_ids != set(
        contract_by_episode
    ):
        raise SplitArtifactError(
            "compiled data, projection, and contract source episodes differ"
        )
    if (
        dataset.manifest.native_evidence_report_id,
        dataset.manifest.native_evidence_report_sha256,
    ) != (
        contract.native_evidence_report_id,
        contract.native_evidence_report_sha256,
    ):
        raise SplitArtifactError("evaluator contract native report binding differs")
    for record in dataset.records:
        projection_record = projection_by_episode[record.source_feedback_episode_id]
        contract_record = contract_by_episode[record.source_feedback_episode_id]
        expected = record.source_feedback.episode_sha256
        if (
            projection_record.source_episode_sha256 != expected
            or contract_record.source_episode_sha256 != expected
            or contract_record.mutation_code != record.mutation_code
            or contract_record.source_fixture_id != record.provenance.source_fixture_id
        ):
            raise SplitArtifactError(
                "source episode projection/contract binding differs"
            )


def _split_record(
    record: CompiledRecord,
    *,
    projection: OperationalFeedbackProjection,
    evaluator_contract: FeedbackEvaluatorContract,
    native_evidence_report: NativeEvidenceReport,
) -> SplitTrainingRecord:
    projected = projection.records_by_source_episode[record.source_feedback_episode_id]
    contract = evaluator_contract.records_by_source_episode[
        record.source_feedback_episode_id
    ]
    contract_hash = hashlib.sha256(
        canonical_json_bytes(evaluator_contract_record_payload(contract))
    ).hexdigest()
    feedback = (
        None
        if record.record_type is CompiledRecordType.TRANSFER
        else projected.model_visible
    )
    prompt = OperationalTrainingPrompt(
        task=record.prompt.task,
        schema_profile=record.prompt.schema_profile,
        context_title=_sanitize_context_text(record.prompt.context_title),
        scenario_family=record.prompt.context_scenario_family,
        observable_conditions=tuple(
            _sanitize_context_text(item) for item in record.prompt.observable_conditions
        ),
        causal_time_contract=record.prompt.causal_time_contract,
        query_before=_sanitize_query_text(record.prompt.query_before),
        analyst_feedback=feedback,
    )
    chosen = _sanitized_output(
        record,
        record.chosen,
        feedback=projected.model_visible,
        chosen=True,
    )
    rejected = (
        None
        if record.rejected is None
        else _sanitized_output(
            record,
            record.rejected,
            feedback=projected.model_visible,
            chosen=False,
        )
    )
    if (
        record.record_type is CompiledRecordType.SFT
        or record.chosen.abstain
        or (record.rejected is not None and record.rejected.abstain)
    ):
        pair_type = None
        role = None
        orientation = None
        binding = None
        accepted_execution = None
        defective_execution = None
    else:
        pair_type, role, orientation = _PAIR_POLICY[record.record_type]
        bindings = tuple(
            item
            for item in record.source_feedback.native_evidence
            if item.role == role.value
        )
        if len(bindings) != 1:
            raise SplitArtifactError("pair record lacks one offline evidence binding")
        binding = bindings[0]
        try:
            evidence = native_evidence_report.evidence_by_id[binding.evidence_id]
        except KeyError as error:
            raise SplitArtifactError("offline native evidence is missing") from error
        if (
            evidence.mutation_code != record.mutation_code
            or evidence.context_case_id != binding.context_case_id
            or evidence.context_sha256 != binding.context_sha256
            or native_case_evidence_sha256(evidence) != binding.evidence_sha256
            or evidence.accepted.disposition is not QueryEvidenceDisposition.EXECUTED
            or evidence.defective.disposition is not QueryEvidenceDisposition.EXECUTED
            or evidence.accepted.execution_id is None
            or evidence.accepted.result_sha256 is None
            or evidence.defective.execution_id is None
            or evidence.defective.result_sha256 is None
        ):
            raise SplitArtifactError("offline native evidence binding is stale")
        try:
            accepted_execution = native_evidence_report.executions_by_id[
                evidence.accepted.execution_id
            ]
            defective_execution = native_evidence_report.executions_by_id[
                evidence.defective.execution_id
            ]
        except KeyError as error:
            raise SplitArtifactError("offline native execution is missing") from error
        if (
            accepted_execution.query_role != "accepted"
            or defective_execution.query_role != "defective"
            or accepted_execution.result_sha256 != evidence.accepted.result_sha256
            or defective_execution.result_sha256 != evidence.defective.result_sha256
        ):
            raise SplitArtifactError("offline native execution binding differs")
        if record.rejected is None:
            raise SplitArtifactError("pair record lacks rejected output")
        if orientation is PairOrientation.ACCEPTED_OVER_DEFECTIVE:
            expected_chosen = accepted_execution.normalized_query_sha256
            expected_rejected = defective_execution.normalized_query_sha256
        else:
            expected_chosen = defective_execution.normalized_query_sha256
            expected_rejected = accepted_execution.normalized_query_sha256
        if (
            record.chosen.revised_query_sha256 != expected_chosen
            or record.rejected.revised_query_sha256 != expected_rejected
        ):
            raise SplitArtifactError(
                "offline pair orientation differs from native Kusto: "
                f"{record.record_id}"
            )
    return SplitTrainingRecord(
        schema_version=1,
        record_id=record.record_id,
        record_type=record.record_type,
        split=record.split,
        source_feedback_episode_id=record.source_feedback_episode_id,
        source_feedback_episode_sha256=record.source_feedback.episode_sha256,
        source_scenario_family=record.source_scenario_family,
        mutation_code=record.mutation_code,
        protected_group_ids=record.protected_group_ids,
        projection_record_id=projected.projection_record_id,
        projection_record_sha256=projected.projection_record_sha256,
        evaluator_contract_record_sha256=contract_hash,
        pair_type=pair_type,
        context_role=role,
        context_case_id=None if binding is None else binding.context_case_id,
        context_sha256=None if binding is None else binding.context_sha256,
        evidence_id=None if binding is None else binding.evidence_id,
        evidence_sha256=None if binding is None else binding.evidence_sha256,
        accepted_execution_id=(
            None if accepted_execution is None else accepted_execution.execution_id
        ),
        accepted_result_sha256=(
            None if accepted_execution is None else accepted_execution.result_sha256
        ),
        accepted_query_sha256=(
            None
            if accepted_execution is None
            else accepted_execution.normalized_query_sha256
        ),
        defective_execution_id=(
            None if defective_execution is None else defective_execution.execution_id
        ),
        defective_result_sha256=(
            None if defective_execution is None else defective_execution.result_sha256
        ),
        defective_query_sha256=(
            None
            if defective_execution is None
            else defective_execution.normalized_query_sha256
        ),
        orientation=orientation,
        prompt=prompt,
        chosen=chosen,
        rejected=rejected,
    )


def _successor_record(
    record: SplitTrainingRecord,
    *,
    projection: OperationalFeedbackProjection,
) -> SplitTrainingRecord:
    try:
        operational_task = _OPERATIONAL_TASK_BY_CONTEXT_TITLE[
            record.prompt.context_title
        ]
    except KeyError as error:
        raise SplitArtifactError(
            "successor compiler does not support modified operational context: "
            f"{record.record_id}"
        ) from error
    try:
        projected = projection.records_by_source_episode[
            record.source_feedback_episode_id
        ]
    except KeyError as error:
        raise SplitArtifactError(
            f"successor projection lacks source episode: {record.record_id}"
        ) from error
    if (
        projected.projection_record_id != record.projection_record_id
        or projected.projection_record_sha256 != record.projection_record_sha256
        or projected.source_episode_sha256 != record.source_feedback_episode_sha256
    ):
        raise SplitArtifactError(
            f"successor projection binding differs: {record.record_id}"
        )
    contract = (
        PromptContract.FEEDBACK_FREE_TRANSFER
        if record.record_type is CompiledRecordType.TRANSFER
        else PromptContract.FEEDBACK_CONDITIONED
    )
    feedback = record.prompt.analyst_feedback
    if contract is PromptContract.FEEDBACK_CONDITIONED:
        if feedback != projected.model_visible:
            raise SplitArtifactError(
                f"feedback-conditioned source differs from projection: {record.record_id}"
            )
    elif feedback is not None:
        raise SplitArtifactError(
            f"feedback-free source unexpectedly contains feedback: {record.record_id}"
        )
    prompt = replace(
        record.prompt,
        context_title=_NEUTRAL_CONTEXT_TITLE_REPLACEMENTS.get(
            record.prompt.context_title, record.prompt.context_title
        ),
        scenario_family=None,
        observable_conditions=tuple(
            _NEUTRAL_CONDITION_REPLACEMENTS.get(item, item)
            for item in record.prompt.observable_conditions
        ),
        operational_task=operational_task,
    )
    return replace(
        record,
        schema_version=2,
        prompt=prompt,
        prompt_contract=contract,
    )


def _sanitized_output(
    record: CompiledRecord,
    output: CompiledOutput,
    *,
    feedback: OperationalFeedback,
    chosen: bool,
) -> OperationalTrainingOutput:
    summary: tuple[str, ...]
    if chosen and record.record_type is CompiledRecordType.PRESERVATION:
        summary = (
            "Preserve the input query because the observable conditions fall "
            "outside the feedback scope.",
        )
        rationale = (
            "The current context matches a do-not-apply condition: "
            f"{feedback.do_not_apply_when[0]}."
        )
    elif chosen:
        summary = feedback.desired_changes
        rationale = (
            "The observable conditions match the operational feedback scope: "
            f"{feedback.apply_when[0]}."
        )
    elif record.record_type is CompiledRecordType.PRESERVATION:
        summary = feedback.desired_changes
        rationale = (
            "This applies the feedback even though the observable conditions "
            "match its do-not-apply scope."
        )
    else:
        summary = ("Keep the original behavior without the operational correction.",)
        rationale = feedback.operational_critique
    abstain_reason = output.abstain_reason
    if output.abstain:
        abstain_reason = (
            "A query-visible OperatingMode whose effective interval covers the "
            "analysis time or whose observation age is within the configured "
            "maximum age is required before selecting a state-specific "
            "temperature correction."
        )
    revised_query = (
        None
        if output.revised_query is None
        else _sanitize_query_text(output.revised_query)
    )
    revised_query_sha256 = (
        None
        if revised_query is None
        else hashlib.sha256(revised_query.encode("utf-8")).hexdigest()
    )
    return OperationalTrainingOutput(
        revised_query=revised_query,
        revised_query_sha256=revised_query_sha256,
        change_summary=summary,
        applicability_rationale=rationale,
        abstain=output.abstain,
        abstain_reason=abstain_reason,
    )


def _sanitize_context_text(value: str) -> str:
    sanitized = _CONTEXT_REPLACEMENTS.get(value, value)
    sanitized = sanitized.replace(
        "operating-mode-freshness-pilot-v1",
        "the configured maximum-age or effective-interval requirement",
    )
    sanitized = sanitized.replace(
        "frozen freshness policy", "configured freshness requirement"
    )
    return sanitized


def _sanitize_query_text(value: str) -> str:
    return value.replace(
        "cooling_temperature_above_frozen_bound",
        "cooling_temperature_above_operational_bound",
    ).replace(
        "device_rate_above_frozen_bound",
        "device_rate_above_operational_bound",
    )


def _selection_decision(record: SplitTrainingRecord) -> SelectionDecision:
    if record.split is not DatasetSplit.TRAIN:
        return SelectionDecision(
            record_id=record.record_id,
            disposition="excluded",
            reason="protected_non_train_split",
        )
    if record.record_type is CompiledRecordType.SFT:
        return SelectionDecision(
            record_id=record.record_id,
            disposition="excluded",
            reason="record_type_not_contextual_pair",
        )
    if record.pair_type is None:
        return SelectionDecision(
            record_id=record.record_id,
            disposition="excluded",
            reason="record_is_not_a_query_preference_pair",
        )
    return SelectionDecision(
        record_id=record.record_id,
        disposition="included",
        reason="train_contextual_pair_type",
    )


def _record_from_payload(value: object, *, index: int) -> SplitTrainingRecord:
    location = f"records[{index}]"
    raw = _mapping(value, location=location)
    schema_version = _integer(raw, "schema_version", location=location)
    expected_record_keys = _RECORD_V2_KEYS if schema_version == 2 else _RECORD_KEYS
    _require_keys(raw, expected_record_keys, location=location)
    try:
        return SplitTrainingRecord(
            schema_version=schema_version,
            record_id=_string(raw, "record_id", location=location),
            record_type=CompiledRecordType(
                _string(raw, "record_type", location=location)
            ),
            split=DatasetSplit(_string(raw, "split", location=location)),
            source_feedback_episode_id=_string(
                raw, "source_feedback_episode_id", location=location
            ),
            source_feedback_episode_sha256=_string(
                raw, "source_feedback_episode_sha256", location=location
            ),
            source_scenario_family=_string(
                raw, "source_scenario_family", location=location
            ),
            mutation_code=_string(raw, "mutation_code", location=location),
            protected_group_ids=_strings(
                raw["protected_group_ids"], location=f"{location}.protected_group_ids"
            ),
            projection_record_id=_string(
                raw, "projection_record_id", location=location
            ),
            projection_record_sha256=_string(
                raw, "projection_record_sha256", location=location
            ),
            evaluator_contract_record_sha256=_string(
                raw, "evaluator_contract_record_sha256", location=location
            ),
            pair_type=_nullable_enum(
                raw["pair_type"], PreferencePairType, location=f"{location}.pair_type"
            ),
            context_role=_nullable_enum(
                raw["context_role"],
                ContextualEvidenceRole,
                location=f"{location}.context_role",
            ),
            context_case_id=_nullable_string(raw, "context_case_id", location=location),
            context_sha256=_nullable_string(raw, "context_sha256", location=location),
            evidence_id=_nullable_string(raw, "evidence_id", location=location),
            evidence_sha256=_nullable_string(raw, "evidence_sha256", location=location),
            accepted_execution_id=_nullable_string(
                raw, "accepted_execution_id", location=location
            ),
            accepted_result_sha256=_nullable_string(
                raw, "accepted_result_sha256", location=location
            ),
            accepted_query_sha256=_nullable_string(
                raw, "accepted_query_sha256", location=location
            ),
            defective_execution_id=_nullable_string(
                raw, "defective_execution_id", location=location
            ),
            defective_result_sha256=_nullable_string(
                raw, "defective_result_sha256", location=location
            ),
            defective_query_sha256=_nullable_string(
                raw, "defective_query_sha256", location=location
            ),
            orientation=_nullable_enum(
                raw["orientation"],
                PairOrientation,
                location=f"{location}.orientation",
            ),
            prompt=_prompt_from_payload(
                raw["prompt"], location=location, schema_version=schema_version
            ),
            chosen=_output_from_payload(raw["chosen"], location=f"{location}.chosen"),
            rejected=(
                None
                if raw["rejected"] is None
                else _output_from_payload(
                    raw["rejected"], location=f"{location}.rejected"
                )
            ),
            prompt_contract=(
                PromptContract(_string(raw, "prompt_contract", location=location))
                if schema_version == 2
                else None
            ),
        )
    except ValueError as error:
        raise SplitArtifactError(f"invalid {location}: {error}") from error


def _prompt_from_payload(
    value: object,
    *,
    location: str,
    schema_version: int,
) -> OperationalTrainingPrompt:
    nested = f"{location}.prompt"
    raw = _mapping(value, location=nested)
    expected_prompt_keys = _PROMPT_V2_KEYS if schema_version == 2 else _PROMPT_KEYS
    _require_keys(raw, expected_prompt_keys, location=nested)
    feedback = raw["analyst_feedback"]
    return OperationalTrainingPrompt(
        task=_string(raw, "task", location=nested),
        schema_profile=_string(raw, "schema_profile", location=nested),
        context_title=_string(raw, "context_title", location=nested),
        scenario_family=(
            None
            if schema_version == 2
            else _string(raw, "scenario_family", location=nested)
        ),
        observable_conditions=_strings(
            raw["observable_conditions"], location=f"{nested}.observable_conditions"
        ),
        causal_time_contract=_strings(
            raw["causal_time_contract"], location=f"{nested}.causal_time_contract"
        ),
        query_before=_string(raw, "query_before", location=nested),
        analyst_feedback=(
            None
            if feedback is None
            else _feedback_from_payload(feedback, location=nested)
        ),
        operational_task=(
            _string(raw, "operational_task", location=nested)
            if schema_version == 2
            else None
        ),
    )


def _feedback_from_payload(value: object, *, location: str) -> OperationalFeedback:
    nested = f"{location}.analyst_feedback"
    raw = _mapping(value, location=nested)
    expected = {
        "diagnosis",
        "operational_critique",
        "apply_when",
        "do_not_apply_when",
        "desired_changes",
    }
    _require_keys(raw, expected, location=nested)
    return OperationalFeedback(
        diagnosis=_strings(raw["diagnosis"], location=f"{nested}.diagnosis"),
        operational_critique=_string(raw, "operational_critique", location=nested),
        apply_when=_strings(raw["apply_when"], location=f"{nested}.apply_when"),
        do_not_apply_when=_strings(
            raw["do_not_apply_when"], location=f"{nested}.do_not_apply_when"
        ),
        desired_changes=_strings(
            raw["desired_changes"], location=f"{nested}.desired_changes"
        ),
    )


def _output_from_payload(value: object, *, location: str) -> OperationalTrainingOutput:
    raw = _mapping(value, location=location)
    _require_keys(raw, _OUTPUT_KEYS, location=location)
    return OperationalTrainingOutput(
        revised_query=_nullable_string(raw, "revised_query", location=location),
        revised_query_sha256=_nullable_string(
            raw, "revised_query_sha256", location=location
        ),
        change_summary=_strings(
            raw["change_summary"], location=f"{location}.change_summary"
        ),
        applicability_rationale=_string(
            raw, "applicability_rationale", location=location
        ),
        abstain=_boolean(raw, "abstain", location=location),
        abstain_reason=_nullable_string(raw, "abstain_reason", location=location),
    )


def _decision_from_payload(value: object, *, index: int) -> SelectionDecision:
    location = f"selection_decisions[{index}]"
    raw = _mapping(value, location=location)
    _require_keys(raw, {"record_id", "disposition", "reason"}, location=location)
    return SelectionDecision(
        record_id=_string(raw, "record_id", location=location),
        disposition=_string(raw, "disposition", location=location),
        reason=_string(raw, "reason", location=location),
    )


def _counts(
    value: object,
    *,
    location: str = "counts_by_record_type",
) -> tuple[tuple[str, int], ...]:
    result: list[tuple[str, int]] = []
    for index, item in enumerate(_list(value, location=location)):
        item_location = f"{location}[{index}]"
        raw = _mapping(item, location=item_location)
        _require_keys(raw, {"key", "count"}, location=item_location)
        result.append(
            (
                _string(raw, "key", location=item_location),
                _integer(raw, "count", location=item_location),
            )
        )
    return tuple(result)


def _write_exact(path: Path, data: bytes) -> None:
    if path.exists():
        try:
            existing = path.read_bytes()
        except OSError as error:
            raise SplitArtifactError(
                f"cannot read existing artifact: {error}"
            ) from error
        if existing == data:
            return
        raise SplitArtifactError(f"refusing to overwrite split artifact: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
    except Exception:
        path.unlink(missing_ok=True)
        raise


def _mapping(value: object, *, location: str) -> Mapping[str, object]:
    if not isinstance(value, dict) or any(not isinstance(key, str) for key in value):
        raise SplitArtifactError(f"{location} must be an object")
    return cast(Mapping[str, object], value)


def _list(value: object, *, location: str) -> list[object]:
    if not isinstance(value, list):
        raise SplitArtifactError(f"{location} must be a list")
    return cast(list[object], value)


def _require_keys(
    raw: Mapping[str, object], expected: set[str], *, location: str
) -> None:
    if set(raw) != expected:
        raise SplitArtifactError(
            f"{location} keys differ: missing={sorted(expected - set(raw))}, "
            f"extra={sorted(set(raw) - expected)}"
        )


def _string(raw: Mapping[str, object], key: str, *, location: str) -> str:
    value = raw[key]
    if not isinstance(value, str) or not value.strip():
        raise SplitArtifactError(f"{location}.{key} must be non-empty text")
    return value


def _nullable_string(
    raw: Mapping[str, object], key: str, *, location: str
) -> str | None:
    value = raw[key]
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise SplitArtifactError(f"{location}.{key} must be text or null")
    return value


def _integer(raw: Mapping[str, object], key: str, *, location: str) -> int:
    value = raw[key]
    if isinstance(value, bool) or not isinstance(value, int):
        raise SplitArtifactError(f"{location}.{key} must be an integer")
    return value


def _boolean(raw: Mapping[str, object], key: str, *, location: str) -> bool:
    value = raw[key]
    if not isinstance(value, bool):
        raise SplitArtifactError(f"{location}.{key} must be boolean")
    return value


def _strings(
    value: object, *, location: str, allow_empty: bool = False
) -> tuple[str, ...]:
    values = _list(value, location=location)
    if not allow_empty and not values:
        raise SplitArtifactError(f"{location} must not be empty")
    if any(not isinstance(item, str) or not item.strip() for item in values):
        raise SplitArtifactError(f"{location} must contain non-empty text")
    return tuple(cast(list[str], values))


def _nullable_enum(value: object, enum_type: type, *, location: str):  # type: ignore[no-untyped-def]
    if value is None:
        return None
    if not isinstance(value, str):
        raise SplitArtifactError(f"{location} must be text or null")
    return enum_type(value)


def _require_digest(value: str, *, field_name: str) -> None:
    if re.fullmatch(r"[a-f0-9]{64}", value) is None:
        raise ValueError(f"{field_name} must be a lowercase SHA-256 digest")
