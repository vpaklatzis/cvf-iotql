"""Typed immutable native-Kusto evidence for feedback review candidates."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Final, cast

from cvf_iotql.backends.base import QueryResult
from cvf_iotql.domain import ExecutionEvidenceRole
from cvf_iotql.domain._validation import require_non_empty, require_utc
from cvf_iotql.evaluation import canonical_result_sha256
from cvf_iotql.feedback.contexts import FEEDBACK_CONTEXT_BY_ID, context_sha256

DEFAULT_NATIVE_EVIDENCE_REPORT: Final = Path(
    "tests/fixtures/evaluation/pilot-feedback-native-evidence-v1.json"
)


class NativeEvidenceError(ValueError):
    """Raised when the immutable native-evidence report is malformed."""


class QueryEvidenceDisposition(StrEnum):
    """Whether a query executed, was blocked, or intentionally abstained."""

    EXECUTED = "executed"
    REJECTED_BEFORE_EXECUTION = "rejected_before_execution"
    ABSTAIN = "abstain"


@dataclass(frozen=True, slots=True)
class NativeExecutionRecord:
    """One native Kusto result independent of request IDs and timings."""

    execution_id: str
    mutation_code: str
    query_role: str
    query_artifact_id: str
    normalized_query_sha256: str
    result_sha256: str
    columns: tuple[str, ...]
    rows: tuple[Mapping[str, object], ...]

    def __post_init__(self) -> None:
        for field_name in (
            "execution_id",
            "mutation_code",
            "query_role",
            "query_artifact_id",
        ):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        _require_digest(
            self.normalized_query_sha256, field_name="normalized_query_sha256"
        )
        _require_digest(self.result_sha256, field_name="result_sha256")
        if not self.columns:
            raise ValueError("native execution columns must be non-empty")
        observed = canonical_result_sha256(
            QueryResult(columns=self.columns, rows=self.rows, request_id="ignored")
        )
        if observed != self.result_sha256:
            raise ValueError(
                f"native result hash mismatch for execution {self.execution_id}"
            )


@dataclass(frozen=True, slots=True)
class QueryEvidenceOutcome:
    """Executed result reference or an explicit safe non-execution."""

    disposition: QueryEvidenceDisposition
    execution_id: str | None
    result_sha256: str | None
    detail: str

    def __post_init__(self) -> None:
        require_non_empty(self.detail, field_name="detail")
        if self.disposition is QueryEvidenceDisposition.EXECUTED:
            if self.execution_id is None or self.result_sha256 is None:
                raise ValueError("executed evidence requires execution ID and hash")
            require_non_empty(self.execution_id, field_name="execution_id")
            _require_digest(self.result_sha256, field_name="result_sha256")
        elif self.execution_id is not None or self.result_sha256 is not None:
            raise ValueError("non-executed evidence cannot claim a native result")


@dataclass(frozen=True, slots=True)
class NativeCaseEvidence:
    """Accepted and defective outcomes for one immutable contextual role."""

    evidence_id: str
    mutation_code: str
    role: ExecutionEvidenceRole
    context_case_id: str
    context_sha256: str
    accepted: QueryEvidenceOutcome
    defective: QueryEvidenceOutcome
    observed_behavior: tuple[str, ...]

    def __post_init__(self) -> None:
        for field_name in ("evidence_id", "mutation_code", "context_case_id"):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        _require_digest(self.context_sha256, field_name="context_sha256")
        if not self.observed_behavior or any(
            not item.strip() for item in self.observed_behavior
        ):
            raise ValueError("observed_behavior must contain non-empty items")


@dataclass(frozen=True, slots=True)
class AvailabilityCutoffAudit:
    """Native proof that rows arriving after analysis_end remain unavailable."""

    event_time_relation: str
    ingestion_time_relation: str
    baseline_causal_sha256: str
    perturbed_causal_sha256: str
    baseline_retrospective_sha256: str
    perturbed_retrospective_sha256: str
    causal_result_unchanged: bool
    retrospective_control_changed: bool
    passed: bool

    def __post_init__(self) -> None:
        require_non_empty(self.event_time_relation, field_name="event_time_relation")
        require_non_empty(
            self.ingestion_time_relation, field_name="ingestion_time_relation"
        )
        for field_name in (
            "baseline_causal_sha256",
            "perturbed_causal_sha256",
            "baseline_retrospective_sha256",
            "perturbed_retrospective_sha256",
        ):
            _require_digest(getattr(self, field_name), field_name=field_name)
        expected = self.causal_result_unchanged and self.retrospective_control_changed
        if self.passed is not expected:
            raise ValueError("availability audit passed flag is inconsistent")


@dataclass(frozen=True, slots=True)
class NativeEvidenceReport:
    """Complete native evidence and causal availability audit for Issue 009."""

    schema_version: int
    report_id: str
    report_version: int
    backend: str
    query_visible_tables: tuple[str, ...]
    hidden_labels_ingested: bool
    dataset_id: str
    generator_config_sha256: str
    telemetry_sha256: str
    analysis_start: datetime
    analysis_end: datetime
    event_time_interval: str
    availability_cutoff_field: str
    evaluation_policy_id: str
    evaluation_policy_sha256: str
    mutation_seed: int
    executions: tuple[NativeExecutionRecord, ...]
    case_evidence: tuple[NativeCaseEvidence, ...]
    availability_cutoff_audit: AvailabilityCutoffAudit
    report_sha256: str

    def __post_init__(self) -> None:
        if self.schema_version != 1 or self.report_version != 1:
            raise ValueError("native evidence schema and report versions must be 1")
        for field_name in (
            "report_id",
            "backend",
            "dataset_id",
            "event_time_interval",
            "availability_cutoff_field",
            "evaluation_policy_id",
        ):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        for field_name in (
            "generator_config_sha256",
            "telemetry_sha256",
            "evaluation_policy_sha256",
            "report_sha256",
        ):
            _require_digest(getattr(self, field_name), field_name=field_name)
        if self.query_visible_tables != ("IoTTelemetry",):
            raise ValueError("native evidence must expose only IoTTelemetry")
        if self.hidden_labels_ingested:
            raise ValueError("native evidence cannot ingest hidden labels")
        require_utc(self.analysis_start, field_name="analysis_start")
        require_utc(self.analysis_end, field_name="analysis_end")
        if self.analysis_start >= self.analysis_end:
            raise ValueError("native evidence requires a non-empty analysis window")
        if self.event_time_interval != "[analysis_start, analysis_end)":
            raise ValueError("native evidence EventTime interval must be half-open")
        if self.availability_cutoff_field != "IngestionTime <= analysis_end":
            raise ValueError("native evidence must freeze the IngestionTime cutoff")
        if self.mutation_seed < 0:
            raise ValueError("mutation_seed must be non-negative")
        _require_unique(
            tuple(item.execution_id for item in self.executions),
            field_name="execution_id",
        )
        _require_unique(
            tuple(item.evidence_id for item in self.case_evidence),
            field_name="evidence_id",
        )

    @property
    def executions_by_id(self) -> Mapping[str, NativeExecutionRecord]:
        """Return executions keyed by immutable ID."""
        return {item.execution_id: item for item in self.executions}

    @property
    def evidence_by_id(self) -> Mapping[str, NativeCaseEvidence]:
        """Return contextual evidence keyed by immutable ID."""
        return {item.evidence_id: item for item in self.case_evidence}


def native_case_evidence_sha256(evidence: NativeCaseEvidence) -> str:
    """Hash one contextual evidence entry for catalog references."""
    return _canonical_sha256(_case_payload(evidence))


def load_native_evidence_report(
    path: Path = DEFAULT_NATIVE_EVIDENCE_REPORT,
) -> NativeEvidenceReport:
    """Load and cross-check exact native result and context references."""
    try:
        decoded = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise NativeEvidenceError(
            f"native evidence report does not exist: {path}"
        ) from error
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise NativeEvidenceError(
            f"cannot load native evidence report: {error}"
        ) from error
    root = _mapping(decoded, location="report")
    _require_keys(
        root,
        {
            "schema_version",
            "report_id",
            "report_version",
            "backend",
            "query_visible_tables",
            "hidden_labels_ingested",
            "dataset_id",
            "generator_config_sha256",
            "telemetry_sha256",
            "analysis_start",
            "analysis_end",
            "event_time_interval",
            "availability_cutoff_field",
            "evaluation_policy_id",
            "evaluation_policy_sha256",
            "mutation_seed",
            "executions",
            "case_evidence",
            "availability_cutoff_audit",
        },
        location="report",
    )
    report_sha256 = _canonical_sha256(root)
    try:
        report = NativeEvidenceReport(
            schema_version=_integer(root, "schema_version", location="report"),
            report_id=_string(root, "report_id", location="report"),
            report_version=_integer(root, "report_version", location="report"),
            backend=_string(root, "backend", location="report"),
            query_visible_tables=tuple(
                _string_item(item, location="report.query_visible_tables")
                for item in _list(
                    root["query_visible_tables"],
                    location="report.query_visible_tables",
                )
            ),
            hidden_labels_ingested=_boolean(
                root, "hidden_labels_ingested", location="report"
            ),
            dataset_id=_string(root, "dataset_id", location="report"),
            generator_config_sha256=_digest(
                root, "generator_config_sha256", location="report"
            ),
            telemetry_sha256=_digest(root, "telemetry_sha256", location="report"),
            analysis_start=_datetime(root, "analysis_start", location="report"),
            analysis_end=_datetime(root, "analysis_end", location="report"),
            event_time_interval=_string(root, "event_time_interval", location="report"),
            availability_cutoff_field=_string(
                root, "availability_cutoff_field", location="report"
            ),
            evaluation_policy_id=_string(
                root, "evaluation_policy_id", location="report"
            ),
            evaluation_policy_sha256=_digest(
                root, "evaluation_policy_sha256", location="report"
            ),
            mutation_seed=_integer(root, "mutation_seed", location="report"),
            executions=_parse_executions(root["executions"]),
            case_evidence=_parse_case_evidence(root["case_evidence"]),
            availability_cutoff_audit=_parse_availability_audit(
                root["availability_cutoff_audit"]
            ),
            report_sha256=report_sha256,
        )
    except ValueError as error:
        raise NativeEvidenceError(f"invalid native evidence report: {error}") from error
    _cross_validate(report)
    return report


def _parse_executions(value: object) -> tuple[NativeExecutionRecord, ...]:
    result: list[NativeExecutionRecord] = []
    for index, item in enumerate(_list(value, location="executions")):
        location = f"executions[{index}]"
        raw = _mapping(item, location=location)
        _require_keys(
            raw,
            {
                "execution_id",
                "mutation_code",
                "query_role",
                "query_artifact_id",
                "normalized_query_sha256",
                "result_sha256",
                "columns",
                "rows",
            },
            location=location,
        )
        rows = tuple(
            _mapping(row, location=f"{location}.rows[{row_index}]")
            for row_index, row in enumerate(
                _list(raw["rows"], location=f"{location}.rows")
            )
        )
        result.append(
            NativeExecutionRecord(
                execution_id=_string(raw, "execution_id", location=location),
                mutation_code=_string(raw, "mutation_code", location=location),
                query_role=_string(raw, "query_role", location=location),
                query_artifact_id=_string(raw, "query_artifact_id", location=location),
                normalized_query_sha256=_digest(
                    raw, "normalized_query_sha256", location=location
                ),
                result_sha256=_digest(raw, "result_sha256", location=location),
                columns=tuple(
                    _string_item(column, location=f"{location}.columns")
                    for column in _list(raw["columns"], location=f"{location}.columns")
                ),
                rows=rows,
            )
        )
    return tuple(result)


def _parse_outcome(value: object, *, location: str) -> QueryEvidenceOutcome:
    raw = _mapping(value, location=location)
    _require_keys(
        raw,
        {"disposition", "execution_id", "result_sha256", "detail"},
        location=location,
    )
    return QueryEvidenceOutcome(
        disposition=QueryEvidenceDisposition(
            _string(raw, "disposition", location=location)
        ),
        execution_id=_nullable_string(raw, "execution_id", location=location),
        result_sha256=_nullable_digest(raw, "result_sha256", location=location),
        detail=_string(raw, "detail", location=location),
    )


def _parse_case_evidence(value: object) -> tuple[NativeCaseEvidence, ...]:
    result: list[NativeCaseEvidence] = []
    for index, item in enumerate(_list(value, location="case_evidence")):
        location = f"case_evidence[{index}]"
        raw = _mapping(item, location=location)
        _require_keys(
            raw,
            {
                "evidence_id",
                "mutation_code",
                "role",
                "context_case_id",
                "context_sha256",
                "accepted",
                "defective",
                "observed_behavior",
            },
            location=location,
        )
        result.append(
            NativeCaseEvidence(
                evidence_id=_string(raw, "evidence_id", location=location),
                mutation_code=_string(raw, "mutation_code", location=location),
                role=ExecutionEvidenceRole(_string(raw, "role", location=location)),
                context_case_id=_string(raw, "context_case_id", location=location),
                context_sha256=_digest(raw, "context_sha256", location=location),
                accepted=_parse_outcome(
                    raw["accepted"], location=f"{location}.accepted"
                ),
                defective=_parse_outcome(
                    raw["defective"], location=f"{location}.defective"
                ),
                observed_behavior=tuple(
                    _string_item(item, location=f"{location}.observed_behavior")
                    for item in _list(
                        raw["observed_behavior"],
                        location=f"{location}.observed_behavior",
                    )
                ),
            )
        )
    return tuple(result)


def _parse_availability_audit(value: object) -> AvailabilityCutoffAudit:
    location = "availability_cutoff_audit"
    raw = _mapping(value, location=location)
    _require_keys(
        raw,
        {
            "event_time_relation",
            "ingestion_time_relation",
            "baseline_causal_sha256",
            "perturbed_causal_sha256",
            "baseline_retrospective_sha256",
            "perturbed_retrospective_sha256",
            "causal_result_unchanged",
            "retrospective_control_changed",
            "passed",
        },
        location=location,
    )
    return AvailabilityCutoffAudit(
        event_time_relation=_string(raw, "event_time_relation", location=location),
        ingestion_time_relation=_string(
            raw, "ingestion_time_relation", location=location
        ),
        baseline_causal_sha256=_digest(
            raw, "baseline_causal_sha256", location=location
        ),
        perturbed_causal_sha256=_digest(
            raw, "perturbed_causal_sha256", location=location
        ),
        baseline_retrospective_sha256=_digest(
            raw, "baseline_retrospective_sha256", location=location
        ),
        perturbed_retrospective_sha256=_digest(
            raw, "perturbed_retrospective_sha256", location=location
        ),
        causal_result_unchanged=_boolean(
            raw, "causal_result_unchanged", location=location
        ),
        retrospective_control_changed=_boolean(
            raw, "retrospective_control_changed", location=location
        ),
        passed=_boolean(raw, "passed", location=location),
    )


def _cross_validate(report: NativeEvidenceReport) -> None:
    executions = report.executions_by_id
    for evidence in report.case_evidence:
        try:
            context = FEEDBACK_CONTEXT_BY_ID[evidence.context_case_id]
        except KeyError as error:
            raise NativeEvidenceError(
                f"evidence {evidence.evidence_id} references an unknown context"
            ) from error
        if context.mutation_code != evidence.mutation_code:
            raise NativeEvidenceError(
                f"evidence {evidence.evidence_id} mutation/context mismatch"
            )
        if context_sha256(context) != evidence.context_sha256:
            raise NativeEvidenceError(
                f"evidence {evidence.evidence_id} context hash is stale"
            )
        for query_role, outcome in (
            ("accepted", evidence.accepted),
            ("defective", evidence.defective),
        ):
            if outcome.disposition is not QueryEvidenceDisposition.EXECUTED:
                continue
            assert outcome.execution_id is not None
            assert outcome.result_sha256 is not None
            try:
                execution = executions[outcome.execution_id]
            except KeyError as error:
                raise NativeEvidenceError(
                    f"evidence {evidence.evidence_id} references unknown execution"
                ) from error
            if (
                execution.mutation_code != evidence.mutation_code
                or execution.query_role != query_role
                or execution.result_sha256 != outcome.result_sha256
            ):
                raise NativeEvidenceError(
                    f"evidence {evidence.evidence_id} execution binding mismatch"
                )
    if not report.availability_cutoff_audit.passed:
        raise NativeEvidenceError("native availability-cutoff audit did not pass")


def _case_payload(evidence: NativeCaseEvidence) -> Mapping[str, object]:
    def outcome_payload(outcome: QueryEvidenceOutcome) -> Mapping[str, object]:
        return {
            "disposition": outcome.disposition.value,
            "execution_id": outcome.execution_id,
            "result_sha256": outcome.result_sha256,
            "detail": outcome.detail,
        }

    return {
        "evidence_id": evidence.evidence_id,
        "mutation_code": evidence.mutation_code,
        "role": evidence.role.value,
        "context_case_id": evidence.context_case_id,
        "context_sha256": evidence.context_sha256,
        "accepted": outcome_payload(evidence.accepted),
        "defective": outcome_payload(evidence.defective),
        "observed_behavior": list(evidence.observed_behavior),
    }


def _canonical_sha256(value: object) -> str:
    encoded = json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _require_digest(value: str, *, field_name: str) -> None:
    if len(value) != 64 or any(
        character not in "0123456789abcdef" for character in value
    ):
        raise ValueError(f"{field_name} must be a lowercase SHA-256 digest")


def _require_unique(values: tuple[str, ...], *, field_name: str) -> None:
    if len(set(values)) != len(values):
        raise ValueError(f"{field_name} values must be unique")


def _mapping(value: object, *, location: str) -> Mapping[str, object]:
    if not isinstance(value, dict) or not all(isinstance(key, str) for key in value):
        raise NativeEvidenceError(f"{location} must be an object")
    return cast(Mapping[str, object], value)


def _list(value: object, *, location: str) -> list[object]:
    if not isinstance(value, list):
        raise NativeEvidenceError(f"{location} must be a list")
    return cast(list[object], value)


def _require_keys(
    value: Mapping[str, object], required: set[str], *, location: str
) -> None:
    if set(value) != required:
        raise NativeEvidenceError(
            f"{location} keys differ; missing={sorted(required - set(value))}, "
            f"extra={sorted(set(value) - required)}"
        )


def _string(value: Mapping[str, object], key: str, *, location: str) -> str:
    return _string_item(value[key], location=f"{location}.{key}")


def _string_item(value: object, *, location: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise NativeEvidenceError(f"{location} must be a non-empty string")
    return value


def _integer(value: Mapping[str, object], key: str, *, location: str) -> int:
    item = value[key]
    if isinstance(item, bool) or not isinstance(item, int):
        raise NativeEvidenceError(f"{location}.{key} must be an integer")
    return item


def _boolean(value: Mapping[str, object], key: str, *, location: str) -> bool:
    item = value[key]
    if not isinstance(item, bool):
        raise NativeEvidenceError(f"{location}.{key} must be a boolean")
    return item


def _digest(value: Mapping[str, object], key: str, *, location: str) -> str:
    item = _string(value, key, location=location)
    try:
        _require_digest(item, field_name=f"{location}.{key}")
    except ValueError as error:
        raise NativeEvidenceError(str(error)) from error
    return item


def _nullable_string(
    value: Mapping[str, object], key: str, *, location: str
) -> str | None:
    item = value[key]
    if item is None:
        return None
    return _string_item(item, location=f"{location}.{key}")


def _nullable_digest(
    value: Mapping[str, object], key: str, *, location: str
) -> str | None:
    item = _nullable_string(value, key, location=location)
    if item is None:
        return None
    try:
        _require_digest(item, field_name=f"{location}.{key}")
    except ValueError as error:
        raise NativeEvidenceError(str(error)) from error
    return item


def _datetime(value: Mapping[str, object], key: str, *, location: str) -> datetime:
    text = _string(value, key, location=location)
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        require_utc(parsed, field_name=f"{location}.{key}")
    except ValueError as error:
        raise NativeEvidenceError(f"{location}.{key} must be UTC") from error
    return parsed
