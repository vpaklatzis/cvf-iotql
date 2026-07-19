"""Versioned label-blind custody diagnostics for scientific candidate sets."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import cast

from cvf_iotql.baselines.models import (
    AttemptStatus,
    BaselineRunRecord,
    RawGenerationArtifact,
)
from cvf_iotql.baselines.terminal_reranking import (
    TerminalCandidateFeature,
    TerminalCandidateKind,
    TerminalCandidateSelectionRecord,
    TerminalRunDisposition,
)
from cvf_iotql.domain._validation import require_non_empty
from cvf_iotql.models import GenerationRequest


class CandidateDiagnosticsError(ValueError):
    """Raised when candidate diagnostics are incomplete, stale, or leaky."""


class CandidateDisposition(StrEnum):
    """Observable stage disposition without evaluator rows or labels."""

    SUCCEEDED = "succeeded"
    FAILED = "failed"
    NOT_APPLICABLE = "not_applicable"


@dataclass(frozen=True, slots=True)
class CandidateIdentity:
    """Immutable request and terminal identity for one generated candidate."""

    candidate_id: str
    candidate_number: int
    generation_seed: int
    request_id: str
    raw_response_sha256: str | None
    query_sha256: str | None
    terminal_kind: TerminalCandidateKind

    def __post_init__(self) -> None:
        if self.candidate_number < 0 or self.generation_seed < 0:
            raise ValueError("candidate identity ordinals must be non-negative")
        if self.candidate_id != f"candidate-{self.candidate_number + 1}":
            raise ValueError("candidate identity ID differs from candidate number")
        require_non_empty(self.request_id, field_name="request_id")
        for field_name in ("raw_response_sha256", "query_sha256"):
            value = getattr(self, field_name)
            if value is not None:
                _require_digest(value, field_name=field_name)
        if (
            self.terminal_kind is TerminalCandidateKind.EXECUTABLE_QUERY
            and self.query_sha256 is None
        ):
            raise ValueError("executable identity requires query hash")
        if (
            self.terminal_kind is TerminalCandidateKind.VALID_ABSTENTION
            and self.query_sha256 is not None
        ):
            raise ValueError("abstention identity cannot contain query hash")


@dataclass(frozen=True, slots=True)
class CandidateDiagnosticRow:
    """One candidate's request, parse, validation, execution, and terminal facts."""

    identity: CandidateIdentity
    attempt_status: AttemptStatus
    parse_disposition: CandidateDisposition
    output_schema_disposition: CandidateDisposition
    static_validation_disposition: CandidateDisposition
    native_execution_disposition: CandidateDisposition
    terminal_valid: bool

    def __post_init__(self) -> None:
        parsed = self.parse_disposition is CandidateDisposition.SUCCEEDED
        schema_valid = self.output_schema_disposition is CandidateDisposition.SUCCEEDED
        if parsed != schema_valid:
            raise ValueError("strict parse and output-schema dispositions must agree")
        if parsed and self.identity.raw_response_sha256 is None:
            raise ValueError("parsed candidate requires immutable raw response")
        expected_terminal_valid = self.identity.terminal_kind in {
            TerminalCandidateKind.EXECUTABLE_QUERY,
            TerminalCandidateKind.VALID_ABSTENTION,
        }
        if self.terminal_valid != expected_terminal_valid:
            raise ValueError("terminal-valid flag differs from terminal kind")
        if self.identity.terminal_kind is TerminalCandidateKind.EXECUTABLE_QUERY:
            if (
                self.static_validation_disposition is not CandidateDisposition.SUCCEEDED
                or self.native_execution_disposition
                is not CandidateDisposition.SUCCEEDED
            ):
                raise ValueError("executable query requires static and native success")
        if self.identity.terminal_kind is TerminalCandidateKind.VALID_ABSTENTION:
            if (
                self.static_validation_disposition
                is not CandidateDisposition.NOT_APPLICABLE
                or self.native_execution_disposition
                is not CandidateDisposition.NOT_APPLICABLE
            ):
                raise ValueError(
                    "valid abstention cannot have query-stage dispositions"
                )


@dataclass(frozen=True, slots=True)
class DuplicateRawResponseGroup:
    """Candidates sharing one exact provider raw-response digest."""

    raw_response_sha256: str
    candidate_numbers: tuple[int, ...]
    count: int

    def __post_init__(self) -> None:
        _validate_duplicate_group(
            self.raw_response_sha256,
            self.candidate_numbers,
            self.count,
            field_name="raw_response_sha256",
        )


@dataclass(frozen=True, slots=True)
class DuplicateQueryGroup:
    """Candidates sharing one parsed query digest."""

    query_sha256: str
    candidate_numbers: tuple[int, ...]
    count: int

    def __post_init__(self) -> None:
        _validate_duplicate_group(
            self.query_sha256,
            self.candidate_numbers,
            self.count,
            field_name="query_sha256",
        )


@dataclass(frozen=True, slots=True)
class CandidateDiagnosticsCustody:
    """Negative label-custody assertions for descriptive diagnostics."""

    hidden_anomaly_labels_used: bool
    expected_intervals_used: bool
    native_result_rows_used: bool
    accepted_canonical_queries_used: bool
    evaluator_only_tolerances_used: bool
    correction_or_spillover_scores_used: bool
    precision_recall_or_false_alert_metrics_used: bool
    test_split_behavior_evidence_used: bool
    model_prompt_visible: bool
    primary_selector_input: bool

    def __post_init__(self) -> None:
        if any(
            (
                self.hidden_anomaly_labels_used,
                self.expected_intervals_used,
                self.native_result_rows_used,
                self.accepted_canonical_queries_used,
                self.evaluator_only_tolerances_used,
                self.correction_or_spillover_scores_used,
                self.precision_recall_or_false_alert_metrics_used,
                self.test_split_behavior_evidence_used,
                self.model_prompt_visible,
                self.primary_selector_input,
            )
        ):
            raise ValueError("candidate diagnostics violate label custody")

    @classmethod
    def label_blind(cls) -> CandidateDiagnosticsCustody:
        """Return the only supported custody disposition."""
        return cls(
            hidden_anomaly_labels_used=False,
            expected_intervals_used=False,
            native_result_rows_used=False,
            accepted_canonical_queries_used=False,
            evaluator_only_tolerances_used=False,
            correction_or_spillover_scores_used=False,
            precision_recall_or_false_alert_metrics_used=False,
            test_split_behavior_evidence_used=False,
            model_prompt_visible=False,
            primary_selector_input=False,
        )


@dataclass(frozen=True, slots=True)
class CandidateDiagnostics:
    """First-class run and selection diagnostics derived without behavior labels."""

    schema_version: int
    diagnostics_id: str
    diagnostics_version: int
    run_id: str
    environment_identity_sha256: str
    configured_candidate_count: int
    provider_response_count: int
    raw_response_unique_count: int
    parsed_candidate_count: int
    parsed_query_count: int
    parsed_query_unique_count: int
    terminal_valid_candidate_count: int
    terminal_valid_executable_query_count: int
    terminal_valid_abstention_count: int
    invalid_candidate_count: int
    duplicate_raw_response_groups: tuple[DuplicateRawResponseGroup, ...]
    duplicate_query_groups: tuple[DuplicateQueryGroup, ...]
    candidate_rows: tuple[CandidateDiagnosticRow, ...]
    candidate_1_identity: CandidateIdentity
    first_terminal_valid_identity: CandidateIdentity | None
    primary_selected_candidate_identity: CandidateIdentity | None
    run_disposition: TerminalRunDisposition
    selected_candidate_id: str | None
    selected_candidate_number: int | None
    selected_terminal_kind: TerminalCandidateKind | None
    selected_raw_response_sha256: str | None
    selected_query: str | None
    selected_query_sha256: str | None
    behavioral_credit_eligible: bool
    failed_candidate_diagnostic_order: tuple[int, ...]
    highest_ranked_diagnostic_failure_identity: CandidateIdentity | None
    custody: CandidateDiagnosticsCustody

    def __post_init__(self) -> None:
        if self.schema_version != 1 or self.diagnostics_version != 1:
            raise ValueError("candidate diagnostics schema and version must be 1")
        for field_name in ("diagnostics_id", "run_id"):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        _require_digest(
            self.environment_identity_sha256,
            field_name="environment_identity_sha256",
        )
        if self.configured_candidate_count <= 0:
            raise ValueError("configured_candidate_count must be positive")
        if len(self.candidate_rows) != self.configured_candidate_count:
            raise ValueError("candidate rows must cover configured candidate count")
        rows = tuple(
            sorted(self.candidate_rows, key=lambda row: row.identity.candidate_number)
        )
        if rows != self.candidate_rows:
            raise ValueError("candidate rows must be ordered by candidate number")
        numbers = tuple(row.identity.candidate_number for row in rows)
        if numbers != tuple(range(self.configured_candidate_count)):
            raise ValueError("candidate rows must be contiguous from zero")
        if len({row.identity.request_id for row in rows}) != len(rows):
            raise ValueError("candidate request IDs must be unique")
        expected_counts = _counts(rows)
        observed_counts = (
            self.provider_response_count,
            self.raw_response_unique_count,
            self.parsed_candidate_count,
            self.parsed_query_count,
            self.parsed_query_unique_count,
            self.terminal_valid_candidate_count,
            self.terminal_valid_executable_query_count,
            self.terminal_valid_abstention_count,
            self.invalid_candidate_count,
        )
        if observed_counts != expected_counts:
            raise ValueError("candidate diagnostic counts differ from candidate rows")
        expected_raw_groups = _raw_duplicate_groups(rows)
        expected_query_groups = _query_duplicate_groups(rows)
        if (
            self.duplicate_raw_response_groups != expected_raw_groups
            or self.duplicate_query_groups != expected_query_groups
        ):
            raise ValueError("candidate duplicate groups differ from candidate rows")
        if self.candidate_1_identity != rows[0].identity:
            raise ValueError("candidate 1 identity differs")
        terminal_rows = tuple(row for row in rows if row.terminal_valid)
        expected_first = terminal_rows[0].identity if terminal_rows else None
        if self.first_terminal_valid_identity != expected_first:
            raise ValueError("first terminal-valid identity differs")
        row_by_number = {row.identity.candidate_number: row for row in rows}
        if self.selected_candidate_number is None:
            expected_primary = None
        else:
            expected_primary = row_by_number[self.selected_candidate_number].identity
        if self.primary_selected_candidate_identity != expected_primary:
            raise ValueError("primary selected-candidate identity differs")
        invalid_numbers = {
            row.identity.candidate_number for row in rows if not row.terminal_valid
        }
        if (
            len(set(self.failed_candidate_diagnostic_order))
            != len(self.failed_candidate_diagnostic_order)
            or set(self.failed_candidate_diagnostic_order) != invalid_numbers
        ):
            raise ValueError("failed-candidate diagnostic order is incomplete")
        expected_highest = (
            row_by_number[self.failed_candidate_diagnostic_order[0]].identity
            if self.failed_candidate_diagnostic_order
            else None
        )
        if self.highest_ranked_diagnostic_failure_identity != expected_highest:
            raise ValueError("highest-ranked diagnostic failure differs")
        self._validate_selection(row_by_number)

    def _validate_selection(
        self,
        row_by_number: Mapping[int, CandidateDiagnosticRow],
    ) -> None:
        selected_summary = (
            self.selected_candidate_id,
            self.selected_candidate_number,
            self.selected_terminal_kind,
            self.selected_raw_response_sha256,
            self.selected_query,
            self.selected_query_sha256,
        )
        if self.run_disposition is (
            TerminalRunDisposition.ABSTAIN_NO_TERMINAL_VALID_CANDIDATE
        ):
            if any(value is not None for value in selected_summary):
                raise ValueError("all-failed diagnostics expose operational selection")
            if self.behavioral_credit_eligible:
                raise ValueError("all-failed diagnostics cannot receive credit")
            return
        if self.selected_candidate_number is None:
            raise ValueError("terminal-valid run requires selected candidate")
        selected = row_by_number[self.selected_candidate_number]
        identity = selected.identity
        if (
            not selected.terminal_valid
            or self.selected_candidate_id != identity.candidate_id
            or self.selected_terminal_kind is not identity.terminal_kind
            or self.selected_raw_response_sha256 != identity.raw_response_sha256
            or self.selected_query_sha256 != identity.query_sha256
            or not self.behavioral_credit_eligible
        ):
            raise ValueError("selected-candidate diagnostics differ")
        if identity.terminal_kind is TerminalCandidateKind.VALID_ABSTENTION:
            if (
                self.selected_query is not None
                or self.selected_query_sha256 is not None
            ):
                raise ValueError("valid abstention must have no selected query")
        else:
            if self.selected_query is None:
                raise ValueError("executable selection requires selected query")
            if (
                _sha256(self.selected_query.encode("utf-8"))
                != self.selected_query_sha256
            ):
                raise ValueError("selected query hash differs")


def derive_candidate_diagnostics(
    run: BaselineRunRecord,
    selection: TerminalCandidateSelectionRecord,
    *,
    requests: Sequence[GenerationRequest],
    raw_artifacts: Sequence[RawGenerationArtifact],
    environment_identity_sha256: str,
) -> CandidateDiagnostics:
    """Derive descriptive diagnostics from complete immutable candidate records."""
    _require_digest(
        environment_identity_sha256,
        field_name="environment_identity_sha256",
    )
    if (
        run.run_id != selection.run_id
        or run.method is not selection.method
        or run.case_id != selection.case_id
        or run.candidate_count != selection.candidate_count
    ):
        raise CandidateDiagnosticsError("run and selection identity differ")
    if run.provider_retry_count != 0 or any(
        attempt.retry_number != 0 for attempt in run.attempts
    ):
        raise CandidateDiagnosticsError(
            "scientific candidate diagnostics require the frozen zero-retry policy"
        )
    request_by_candidate = _requests_by_candidate(run, requests)
    raw_by_candidate = _raw_artifacts_by_candidate(run, raw_artifacts)
    terminal_attempts = {
        feature.candidate_number: next(
            attempt
            for attempt in run.attempts
            if attempt.candidate_number == feature.candidate_number
            and attempt.retry_number == feature.terminal_retry_number
        )
        for feature in selection.features
    }
    rows: list[CandidateDiagnosticRow] = []
    for feature in sorted(selection.features, key=lambda item: item.candidate_number):
        number = feature.candidate_number
        request = request_by_candidate[number]
        attempt = terminal_attempts[number]
        raw = raw_by_candidate.get(number)
        raw_sha256 = None if raw is None else raw.raw_response_sha256
        if raw is not None and raw.request != request:
            raise CandidateDiagnosticsError(
                "raw artifact request differs from recorded candidate request"
            )
        if attempt.raw_output is None:
            if raw is not None:
                raise CandidateDiagnosticsError(
                    "raw artifact exists without terminal run reference"
                )
        elif (
            raw is None
            or raw.raw_response_sha256 != attempt.raw_output.raw_response_sha256
            or _sha256(raw.result.raw_response_text.encode("utf-8"))
            != raw.raw_response_sha256
        ):
            raise CandidateDiagnosticsError("raw artifact custody differs from run")
        identity = CandidateIdentity(
            candidate_id=feature.candidate_id,
            candidate_number=number,
            generation_seed=feature.generation_seed,
            request_id=request.request_id,
            raw_response_sha256=raw_sha256,
            query_sha256=feature.query_sha256,
            terminal_kind=feature.terminal_kind,
        )
        rows.append(
            CandidateDiagnosticRow(
                identity=identity,
                attempt_status=feature.attempt_status,
                parse_disposition=_parse_disposition(feature.parse_success, raw),
                output_schema_disposition=_parse_disposition(
                    feature.output_schema_success, raw
                ),
                static_validation_disposition=_optional_bool_disposition(
                    feature.static_valid
                ),
                native_execution_disposition=_native_disposition(feature),
                terminal_valid=feature.terminal_valid,
            )
        )
    row_tuple = tuple(rows)
    selected_query = _selected_query(run, selection)
    row_by_number = {row.identity.candidate_number: row for row in row_tuple}
    selected_identity = (
        None
        if selection.selected_candidate_number is None
        else row_by_number[selection.selected_candidate_number].identity
    )
    terminal_rows = tuple(row for row in row_tuple if row.terminal_valid)
    failed_order = selection.failed_candidate_diagnostic_order
    return CandidateDiagnostics(
        schema_version=1,
        diagnostics_id=f"candidate-diagnostics-{run.run_id}-{run.method.value}-{run.case_id}",
        diagnostics_version=1,
        run_id=run.run_id,
        environment_identity_sha256=environment_identity_sha256,
        configured_candidate_count=run.candidate_count,
        provider_response_count=sum(
            row.identity.raw_response_sha256 is not None for row in row_tuple
        ),
        raw_response_unique_count=len(
            {
                row.identity.raw_response_sha256
                for row in row_tuple
                if row.identity.raw_response_sha256 is not None
            }
        ),
        parsed_candidate_count=sum(
            row.parse_disposition is CandidateDisposition.SUCCEEDED for row in row_tuple
        ),
        parsed_query_count=sum(
            row.identity.query_sha256 is not None for row in row_tuple
        ),
        parsed_query_unique_count=len(
            {
                row.identity.query_sha256
                for row in row_tuple
                if row.identity.query_sha256 is not None
            }
        ),
        terminal_valid_candidate_count=len(terminal_rows),
        terminal_valid_executable_query_count=sum(
            row.identity.terminal_kind is TerminalCandidateKind.EXECUTABLE_QUERY
            for row in row_tuple
        ),
        terminal_valid_abstention_count=sum(
            row.identity.terminal_kind is TerminalCandidateKind.VALID_ABSTENTION
            for row in row_tuple
        ),
        invalid_candidate_count=sum(not row.terminal_valid for row in row_tuple),
        duplicate_raw_response_groups=_raw_duplicate_groups(row_tuple),
        duplicate_query_groups=_query_duplicate_groups(row_tuple),
        candidate_rows=row_tuple,
        candidate_1_identity=row_tuple[0].identity,
        first_terminal_valid_identity=(
            terminal_rows[0].identity if terminal_rows else None
        ),
        primary_selected_candidate_identity=selected_identity,
        run_disposition=selection.run_disposition,
        selected_candidate_id=selection.selected_candidate_id,
        selected_candidate_number=selection.selected_candidate_number,
        selected_terminal_kind=selection.selected_terminal_kind,
        selected_raw_response_sha256=(
            None if selected_identity is None else selected_identity.raw_response_sha256
        ),
        selected_query=selected_query,
        selected_query_sha256=selection.selected_query_sha256,
        behavioral_credit_eligible=selection.behavioral_credit_eligible,
        failed_candidate_diagnostic_order=failed_order,
        highest_ranked_diagnostic_failure_identity=(
            row_by_number[failed_order[0]].identity if failed_order else None
        ),
        custody=CandidateDiagnosticsCustody.label_blind(),
    )


def candidate_diagnostics_to_payload(
    diagnostics: CandidateDiagnostics,
) -> dict[str, object]:
    """Serialize candidate diagnostics with exact machine-readable field names."""
    return {
        "schema_version": diagnostics.schema_version,
        "diagnostics_id": diagnostics.diagnostics_id,
        "diagnostics_version": diagnostics.diagnostics_version,
        "run_id": diagnostics.run_id,
        "environment_identity_sha256": diagnostics.environment_identity_sha256,
        "configured_candidate_count": diagnostics.configured_candidate_count,
        "provider_response_count": diagnostics.provider_response_count,
        "raw_response_unique_count": diagnostics.raw_response_unique_count,
        "parsed_candidate_count": diagnostics.parsed_candidate_count,
        "parsed_query_count": diagnostics.parsed_query_count,
        "parsed_query_unique_count": diagnostics.parsed_query_unique_count,
        "terminal_valid_candidate_count": (diagnostics.terminal_valid_candidate_count),
        "terminal_valid_executable_query_count": (
            diagnostics.terminal_valid_executable_query_count
        ),
        "terminal_valid_abstention_count": (
            diagnostics.terminal_valid_abstention_count
        ),
        "invalid_candidate_count": diagnostics.invalid_candidate_count,
        "duplicate_raw_response_groups": [
            {
                "raw_response_sha256": group.raw_response_sha256,
                "candidate_numbers": list(group.candidate_numbers),
                "count": group.count,
            }
            for group in diagnostics.duplicate_raw_response_groups
        ],
        "duplicate_query_groups": [
            {
                "query_sha256": group.query_sha256,
                "candidate_numbers": list(group.candidate_numbers),
                "count": group.count,
            }
            for group in diagnostics.duplicate_query_groups
        ],
        "candidate_rows": [_row_payload(row) for row in diagnostics.candidate_rows],
        "candidate_1_identity": _identity_payload(diagnostics.candidate_1_identity),
        "first_terminal_valid_identity": _optional_identity_payload(
            diagnostics.first_terminal_valid_identity
        ),
        "primary_selected_candidate_identity": _optional_identity_payload(
            diagnostics.primary_selected_candidate_identity
        ),
        "run_disposition": diagnostics.run_disposition.value,
        "selected_candidate_id": diagnostics.selected_candidate_id,
        "selected_candidate_number": diagnostics.selected_candidate_number,
        "selected_terminal_kind": (
            None
            if diagnostics.selected_terminal_kind is None
            else diagnostics.selected_terminal_kind.value
        ),
        "selected_raw_response_sha256": diagnostics.selected_raw_response_sha256,
        "selected_query": diagnostics.selected_query,
        "selected_query_sha256": diagnostics.selected_query_sha256,
        "behavioral_credit_eligible": diagnostics.behavioral_credit_eligible,
        "failed_candidate_diagnostic_order": list(
            diagnostics.failed_candidate_diagnostic_order
        ),
        "highest_ranked_diagnostic_failure_identity": _optional_identity_payload(
            diagnostics.highest_ranked_diagnostic_failure_identity
        ),
        "custody": {
            "hidden_anomaly_labels_used": diagnostics.custody.hidden_anomaly_labels_used,
            "expected_intervals_used": diagnostics.custody.expected_intervals_used,
            "native_result_rows_used": diagnostics.custody.native_result_rows_used,
            "accepted_canonical_queries_used": (
                diagnostics.custody.accepted_canonical_queries_used
            ),
            "evaluator_only_tolerances_used": (
                diagnostics.custody.evaluator_only_tolerances_used
            ),
            "correction_or_spillover_scores_used": (
                diagnostics.custody.correction_or_spillover_scores_used
            ),
            "precision_recall_or_false_alert_metrics_used": (
                diagnostics.custody.precision_recall_or_false_alert_metrics_used
            ),
            "test_split_behavior_evidence_used": (
                diagnostics.custody.test_split_behavior_evidence_used
            ),
            "model_prompt_visible": diagnostics.custody.model_prompt_visible,
            "primary_selector_input": diagnostics.custody.primary_selector_input,
        },
    }


def candidate_diagnostics_from_payload(
    payload: Mapping[str, object],
) -> CandidateDiagnostics:
    """Parse candidate diagnostics with a strict no-extra-field schema."""
    _expect_keys(
        payload,
        {
            "schema_version",
            "diagnostics_id",
            "diagnostics_version",
            "run_id",
            "environment_identity_sha256",
            "configured_candidate_count",
            "provider_response_count",
            "raw_response_unique_count",
            "parsed_candidate_count",
            "parsed_query_count",
            "parsed_query_unique_count",
            "terminal_valid_candidate_count",
            "terminal_valid_executable_query_count",
            "terminal_valid_abstention_count",
            "invalid_candidate_count",
            "duplicate_raw_response_groups",
            "duplicate_query_groups",
            "candidate_rows",
            "candidate_1_identity",
            "first_terminal_valid_identity",
            "primary_selected_candidate_identity",
            "run_disposition",
            "selected_candidate_id",
            "selected_candidate_number",
            "selected_terminal_kind",
            "selected_raw_response_sha256",
            "selected_query",
            "selected_query_sha256",
            "behavioral_credit_eligible",
            "failed_candidate_diagnostic_order",
            "highest_ranked_diagnostic_failure_identity",
            "custody",
        },
        label="candidate diagnostics",
    )
    raw_groups = tuple(
        _raw_duplicate_group(_object(item, label="raw duplicate group"))
        for item in _array(payload, "duplicate_raw_response_groups")
    )
    query_groups = tuple(
        _query_duplicate_group(_object(item, label="query duplicate group"))
        for item in _array(payload, "duplicate_query_groups")
    )
    rows = tuple(
        _row(_object(item, label="candidate diagnostic row"))
        for item in _array(payload, "candidate_rows")
    )
    custody = _custody(_object(payload.get("custody"), label="custody"))
    return CandidateDiagnostics(
        schema_version=_integer(payload, "schema_version"),
        diagnostics_id=_text(payload, "diagnostics_id"),
        diagnostics_version=_integer(payload, "diagnostics_version"),
        run_id=_text(payload, "run_id"),
        environment_identity_sha256=_text(payload, "environment_identity_sha256"),
        configured_candidate_count=_integer(payload, "configured_candidate_count"),
        provider_response_count=_integer(payload, "provider_response_count"),
        raw_response_unique_count=_integer(payload, "raw_response_unique_count"),
        parsed_candidate_count=_integer(payload, "parsed_candidate_count"),
        parsed_query_count=_integer(payload, "parsed_query_count"),
        parsed_query_unique_count=_integer(payload, "parsed_query_unique_count"),
        terminal_valid_candidate_count=_integer(
            payload, "terminal_valid_candidate_count"
        ),
        terminal_valid_executable_query_count=_integer(
            payload, "terminal_valid_executable_query_count"
        ),
        terminal_valid_abstention_count=_integer(
            payload, "terminal_valid_abstention_count"
        ),
        invalid_candidate_count=_integer(payload, "invalid_candidate_count"),
        duplicate_raw_response_groups=raw_groups,
        duplicate_query_groups=query_groups,
        candidate_rows=rows,
        candidate_1_identity=_identity(
            _object(payload.get("candidate_1_identity"), label="candidate 1 identity")
        ),
        first_terminal_valid_identity=_optional_identity(
            payload.get("first_terminal_valid_identity"),
            label="first terminal-valid identity",
        ),
        primary_selected_candidate_identity=_optional_identity(
            payload.get("primary_selected_candidate_identity"),
            label="primary selected-candidate identity",
        ),
        run_disposition=TerminalRunDisposition(_text(payload, "run_disposition")),
        selected_candidate_id=_optional_text(payload, "selected_candidate_id"),
        selected_candidate_number=_optional_integer(
            payload, "selected_candidate_number"
        ),
        selected_terminal_kind=_optional_terminal_kind(
            payload, "selected_terminal_kind"
        ),
        selected_raw_response_sha256=_optional_text(
            payload, "selected_raw_response_sha256"
        ),
        selected_query=_optional_text(payload, "selected_query"),
        selected_query_sha256=_optional_text(payload, "selected_query_sha256"),
        behavioral_credit_eligible=_boolean(payload, "behavioral_credit_eligible"),
        failed_candidate_diagnostic_order=tuple(
            _integer_value(item, label="failed candidate number")
            for item in _array(payload, "failed_candidate_diagnostic_order")
        ),
        highest_ranked_diagnostic_failure_identity=_optional_identity(
            payload.get("highest_ranked_diagnostic_failure_identity"),
            label="highest-ranked diagnostic failure identity",
        ),
        custody=custody,
    )


def candidate_diagnostics_json_bytes(diagnostics: CandidateDiagnostics) -> bytes:
    """Return deterministic pretty JSON bytes for one diagnostic record."""
    return (
        json.dumps(
            candidate_diagnostics_to_payload(diagnostics),
            indent=2,
            sort_keys=True,
            ensure_ascii=False,
        ).encode("utf-8")
        + b"\n"
    )


def candidate_diagnostics_payload_sha256(
    diagnostics: CandidateDiagnostics,
) -> str:
    """Hash canonical machine-readable diagnostic semantics."""
    payload = candidate_diagnostics_to_payload(diagnostics)
    return _sha256(_canonical_json_bytes(payload))


def _requests_by_candidate(
    run: BaselineRunRecord,
    requests: Sequence[GenerationRequest],
) -> dict[int, GenerationRequest]:
    if len(requests) != run.candidate_count:
        raise CandidateDiagnosticsError("one request per candidate is required")
    result: dict[int, GenerationRequest] = {}
    for request in requests:
        if request.candidate_number in result:
            raise CandidateDiagnosticsError("candidate request is duplicated")
        if (
            request.retry_number != 0
            or request.seed != run.generation_seed + request.candidate_number
            or request.response_schema_id != run.response_schema_id
            or request.decoding.temperature != run.temperature
            or request.decoding.top_p != run.top_p
            or request.decoding.do_sample != run.do_sample
            or request.decoding.max_output_tokens != run.max_output_tokens
        ):
            raise CandidateDiagnosticsError("candidate request differs from run policy")
        result[request.candidate_number] = request
    if set(result) != set(range(run.candidate_count)):
        raise CandidateDiagnosticsError("candidate requests are incomplete")
    return result


def _raw_artifacts_by_candidate(
    run: BaselineRunRecord,
    raw_artifacts: Sequence[RawGenerationArtifact],
) -> dict[int, RawGenerationArtifact]:
    result: dict[int, RawGenerationArtifact] = {}
    for raw in raw_artifacts:
        number = raw.request.candidate_number
        if number in result:
            raise CandidateDiagnosticsError("candidate raw artifact is duplicated")
        if (
            raw.run_id != run.run_id
            or raw.method is not run.method
            or raw.case_id != run.case_id
            or raw.request.retry_number != 0
            or raw.request.seed != run.generation_seed + number
            or raw.result.request_id != raw.request.request_id
            or raw.result.seed != raw.request.seed
            or raw.result.candidate_number != number
            or raw.result.retry_number != 0
        ):
            raise CandidateDiagnosticsError("raw artifact differs from candidate run")
        result[number] = raw
    return result


def _selected_query(
    run: BaselineRunRecord,
    selection: TerminalCandidateSelectionRecord,
) -> str | None:
    if selection.selected_candidate_number is None:
        return None
    feature = selection.features_by_number[selection.selected_candidate_number]
    attempt = next(
        item
        for item in run.attempts
        if item.candidate_number == feature.candidate_number
        and item.retry_number == feature.terminal_retry_number
    )
    if attempt.parsed_output is None:
        raise CandidateDiagnosticsError("selected candidate lacks parsed output")
    return attempt.parsed_output.revised_query


def _parse_disposition(
    success: bool,
    raw: RawGenerationArtifact | None,
) -> CandidateDisposition:
    if success:
        return CandidateDisposition.SUCCEEDED
    if raw is not None:
        return CandidateDisposition.FAILED
    return CandidateDisposition.NOT_APPLICABLE


def _optional_bool_disposition(value: bool | None) -> CandidateDisposition:
    if value is True:
        return CandidateDisposition.SUCCEEDED
    if value is False:
        return CandidateDisposition.FAILED
    return CandidateDisposition.NOT_APPLICABLE


def _native_disposition(feature: TerminalCandidateFeature) -> CandidateDisposition:
    if feature.execution_success:
        return CandidateDisposition.SUCCEEDED
    if (
        feature.static_valid is True
        and feature.attempt_status is AttemptStatus.EXECUTION_ERROR
    ):
        return CandidateDisposition.FAILED
    return CandidateDisposition.NOT_APPLICABLE


def _counts(rows: Sequence[CandidateDiagnosticRow]) -> tuple[int, ...]:
    raw_hashes = tuple(
        row.identity.raw_response_sha256
        for row in rows
        if row.identity.raw_response_sha256 is not None
    )
    query_hashes = tuple(
        row.identity.query_sha256
        for row in rows
        if row.identity.query_sha256 is not None
    )
    return (
        len(raw_hashes),
        len(set(raw_hashes)),
        sum(row.parse_disposition is CandidateDisposition.SUCCEEDED for row in rows),
        len(query_hashes),
        len(set(query_hashes)),
        sum(row.terminal_valid for row in rows),
        sum(
            row.identity.terminal_kind is TerminalCandidateKind.EXECUTABLE_QUERY
            for row in rows
        ),
        sum(
            row.identity.terminal_kind is TerminalCandidateKind.VALID_ABSTENTION
            for row in rows
        ),
        sum(not row.terminal_valid for row in rows),
    )


def _raw_duplicate_groups(
    rows: Sequence[CandidateDiagnosticRow],
) -> tuple[DuplicateRawResponseGroup, ...]:
    by_digest: dict[str, list[int]] = {}
    for row in rows:
        digest = row.identity.raw_response_sha256
        if digest is not None:
            by_digest.setdefault(digest, []).append(row.identity.candidate_number)
    return tuple(
        DuplicateRawResponseGroup(
            raw_response_sha256=digest,
            candidate_numbers=tuple(numbers),
            count=len(numbers),
        )
        for digest, numbers in sorted(by_digest.items())
        if len(numbers) > 1
    )


def _query_duplicate_groups(
    rows: Sequence[CandidateDiagnosticRow],
) -> tuple[DuplicateQueryGroup, ...]:
    by_digest: dict[str, list[int]] = {}
    for row in rows:
        digest = row.identity.query_sha256
        if digest is not None:
            by_digest.setdefault(digest, []).append(row.identity.candidate_number)
    return tuple(
        DuplicateQueryGroup(
            query_sha256=digest,
            candidate_numbers=tuple(numbers),
            count=len(numbers),
        )
        for digest, numbers in sorted(by_digest.items())
        if len(numbers) > 1
    )


def _validate_duplicate_group(
    digest: str,
    candidate_numbers: tuple[int, ...],
    count: int,
    *,
    field_name: str,
) -> None:
    _require_digest(digest, field_name=field_name)
    if count < 2 or count != len(candidate_numbers):
        raise ValueError("duplicate group count must match at least two candidates")
    if (
        tuple(sorted(candidate_numbers)) != candidate_numbers
        or len(set(candidate_numbers)) != count
        or any(number < 0 for number in candidate_numbers)
    ):
        raise ValueError("duplicate group candidate numbers differ")


def _identity_payload(identity: CandidateIdentity) -> dict[str, object]:
    return {
        "candidate_id": identity.candidate_id,
        "candidate_number": identity.candidate_number,
        "generation_seed": identity.generation_seed,
        "request_id": identity.request_id,
        "raw_response_sha256": identity.raw_response_sha256,
        "query_sha256": identity.query_sha256,
        "terminal_kind": identity.terminal_kind.value,
    }


def _optional_identity_payload(
    identity: CandidateIdentity | None,
) -> dict[str, object] | None:
    return None if identity is None else _identity_payload(identity)


def _row_payload(row: CandidateDiagnosticRow) -> dict[str, object]:
    return {
        "identity": _identity_payload(row.identity),
        "attempt_status": row.attempt_status.value,
        "parse_disposition": row.parse_disposition.value,
        "output_schema_disposition": row.output_schema_disposition.value,
        "static_validation_disposition": row.static_validation_disposition.value,
        "native_execution_disposition": row.native_execution_disposition.value,
        "terminal_valid": row.terminal_valid,
    }


def _identity(payload: Mapping[str, object]) -> CandidateIdentity:
    _expect_keys(
        payload,
        {
            "candidate_id",
            "candidate_number",
            "generation_seed",
            "request_id",
            "raw_response_sha256",
            "query_sha256",
            "terminal_kind",
        },
        label="candidate identity",
    )
    return CandidateIdentity(
        candidate_id=_text(payload, "candidate_id"),
        candidate_number=_integer(payload, "candidate_number"),
        generation_seed=_integer(payload, "generation_seed"),
        request_id=_text(payload, "request_id"),
        raw_response_sha256=_optional_text(payload, "raw_response_sha256"),
        query_sha256=_optional_text(payload, "query_sha256"),
        terminal_kind=TerminalCandidateKind(_text(payload, "terminal_kind")),
    )


def _optional_identity(value: object, *, label: str) -> CandidateIdentity | None:
    if value is None:
        return None
    return _identity(_object(value, label=label))


def _row(payload: Mapping[str, object]) -> CandidateDiagnosticRow:
    _expect_keys(
        payload,
        {
            "identity",
            "attempt_status",
            "parse_disposition",
            "output_schema_disposition",
            "static_validation_disposition",
            "native_execution_disposition",
            "terminal_valid",
        },
        label="candidate diagnostic row",
    )
    return CandidateDiagnosticRow(
        identity=_identity(_object(payload.get("identity"), label="identity")),
        attempt_status=AttemptStatus(_text(payload, "attempt_status")),
        parse_disposition=CandidateDisposition(_text(payload, "parse_disposition")),
        output_schema_disposition=CandidateDisposition(
            _text(payload, "output_schema_disposition")
        ),
        static_validation_disposition=CandidateDisposition(
            _text(payload, "static_validation_disposition")
        ),
        native_execution_disposition=CandidateDisposition(
            _text(payload, "native_execution_disposition")
        ),
        terminal_valid=_boolean(payload, "terminal_valid"),
    )


def _raw_duplicate_group(
    payload: Mapping[str, object],
) -> DuplicateRawResponseGroup:
    _expect_keys(
        payload,
        {"raw_response_sha256", "candidate_numbers", "count"},
        label="raw duplicate group",
    )
    return DuplicateRawResponseGroup(
        raw_response_sha256=_text(payload, "raw_response_sha256"),
        candidate_numbers=tuple(
            _integer_value(item, label="candidate number")
            for item in _array(payload, "candidate_numbers")
        ),
        count=_integer(payload, "count"),
    )


def _query_duplicate_group(payload: Mapping[str, object]) -> DuplicateQueryGroup:
    _expect_keys(
        payload,
        {"query_sha256", "candidate_numbers", "count"},
        label="query duplicate group",
    )
    return DuplicateQueryGroup(
        query_sha256=_text(payload, "query_sha256"),
        candidate_numbers=tuple(
            _integer_value(item, label="candidate number")
            for item in _array(payload, "candidate_numbers")
        ),
        count=_integer(payload, "count"),
    )


def _custody(payload: Mapping[str, object]) -> CandidateDiagnosticsCustody:
    fields = {
        "hidden_anomaly_labels_used",
        "expected_intervals_used",
        "native_result_rows_used",
        "accepted_canonical_queries_used",
        "evaluator_only_tolerances_used",
        "correction_or_spillover_scores_used",
        "precision_recall_or_false_alert_metrics_used",
        "test_split_behavior_evidence_used",
        "model_prompt_visible",
        "primary_selector_input",
    }
    _expect_keys(payload, fields, label="diagnostics custody")
    return CandidateDiagnosticsCustody(
        hidden_anomaly_labels_used=_boolean(payload, "hidden_anomaly_labels_used"),
        expected_intervals_used=_boolean(payload, "expected_intervals_used"),
        native_result_rows_used=_boolean(payload, "native_result_rows_used"),
        accepted_canonical_queries_used=_boolean(
            payload, "accepted_canonical_queries_used"
        ),
        evaluator_only_tolerances_used=_boolean(
            payload, "evaluator_only_tolerances_used"
        ),
        correction_or_spillover_scores_used=_boolean(
            payload, "correction_or_spillover_scores_used"
        ),
        precision_recall_or_false_alert_metrics_used=_boolean(
            payload, "precision_recall_or_false_alert_metrics_used"
        ),
        test_split_behavior_evidence_used=_boolean(
            payload, "test_split_behavior_evidence_used"
        ),
        model_prompt_visible=_boolean(payload, "model_prompt_visible"),
        primary_selector_input=_boolean(payload, "primary_selector_input"),
    )


def _expect_keys(
    payload: Mapping[str, object],
    expected: set[str],
    *,
    label: str,
) -> None:
    if set(payload) != expected:
        raise CandidateDiagnosticsError(f"{label} keys differ")


def _object(value: object, *, label: str) -> dict[str, object]:
    if not isinstance(value, dict) or any(not isinstance(key, str) for key in value):
        raise CandidateDiagnosticsError(f"{label} must be an object")
    return cast(dict[str, object], value)


def _array(payload: Mapping[str, object], key: str) -> list[object]:
    value = payload.get(key)
    if not isinstance(value, list):
        raise CandidateDiagnosticsError(f"{key} must be an array")
    return cast(list[object], value)


def _text(payload: Mapping[str, object], key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value:
        raise CandidateDiagnosticsError(f"{key} must be non-empty text")
    return value


def _optional_text(payload: Mapping[str, object], key: str) -> str | None:
    value = payload.get(key)
    if value is None:
        return None
    if not isinstance(value, str) or not value:
        raise CandidateDiagnosticsError(f"{key} must be null or non-empty text")
    return value


def _integer(payload: Mapping[str, object], key: str) -> int:
    return _integer_value(payload.get(key), label=key)


def _optional_integer(payload: Mapping[str, object], key: str) -> int | None:
    value = payload.get(key)
    if value is None:
        return None
    return _integer_value(value, label=key)


def _integer_value(value: object, *, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise CandidateDiagnosticsError(f"{label} must be an integer")
    return value


def _boolean(payload: Mapping[str, object], key: str) -> bool:
    value = payload.get(key)
    if not isinstance(value, bool):
        raise CandidateDiagnosticsError(f"{key} must be a boolean")
    return value


def _optional_terminal_kind(
    payload: Mapping[str, object], key: str
) -> TerminalCandidateKind | None:
    value = payload.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise CandidateDiagnosticsError(f"{key} must be null or text")
    return TerminalCandidateKind(value)


def _canonical_json_bytes(value: Mapping[str, object]) -> bytes:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")


def _sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _require_digest(value: str, *, field_name: str) -> None:
    if len(value) != 64 or any(
        character not in "0123456789abcdef" for character in value
    ):
        raise ValueError(f"{field_name} must be a lowercase SHA-256 digest")
