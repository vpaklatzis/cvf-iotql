"""Terminal-valid candidate selection with abstention-neutral failure handling."""

from __future__ import annotations

import hashlib
import json
import math
import re
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path, PurePosixPath
from typing import Protocol, cast

from cvf_iotql.baselines.artifacts import BaselineArtifactError
from cvf_iotql.baselines.config import (
    BaselineGenerationConfig,
    load_baseline_config,
)
from cvf_iotql.baselines.models import (
    AttemptStatus,
    BaselineAttempt,
    BaselineManifestReference,
    BaselineMethod,
    BaselineRunRecord,
)
from cvf_iotql.baselines.reranking import (
    CandidateBehaviorEvidence,
    CandidateRerankingMode,
)
from cvf_iotql.baselines.serialization import baseline_run_json_bytes
from cvf_iotql.compiler import DatasetSplit
from cvf_iotql.domain._validation import require_non_empty, require_utc

DEFAULT_TERMINAL_GENERATION_CONFIG = Path("configs/baselines/pilot-rerank-v2.toml")
DEFAULT_TERMINAL_LABEL_BLIND_POLICY = Path(
    "configs/evaluation/candidate-reranking-terminal-valid-label-blind-v2.toml"
)

_GENERATION_SELECTION_ORDER = (
    "terminal_valid",
    "response_form_neutrality",
    "query_complexity_within_query_only_terminal_set",
    "candidate_number_ascending",
)
_DIAGNOSTIC_ORDER = (
    "parse_success",
    "output_schema_success",
    "well_formed_abstention",
    "static_valid",
    "execution_success",
    "query_present",
    "negative_pipe_operator_count",
    "negative_non_empty_line_count",
    "negative_character_count",
    "negative_candidate_number",
)
_QUERY_ONLY_LABEL_BLIND_ORDER = (
    "negative_pipe_operator_count",
    "negative_non_empty_line_count",
    "negative_character_count",
    "negative_candidate_number",
)
_QUERY_ONLY_BEHAVIOR_ORDER = (
    "behavior_score",
    *_QUERY_ONLY_LABEL_BLIND_ORDER,
)


class TerminalRerankingError(ValueError):
    """Raised when terminal-valid selection is incomplete, stale, or leaky."""


class TerminalCandidateKind(StrEnum):
    """Mutually exclusive candidate terminal states."""

    INVALID = "invalid"
    EXECUTABLE_QUERY = "executable_query"
    VALID_ABSTENTION = "valid_abstention"


class TerminalRunDisposition(StrEnum):
    """Operational disposition of a complete candidate set."""

    SELECTED_TERMINAL_VALID_CANDIDATE = "selected_terminal_valid_candidate"
    ABSTAIN_NO_TERMINAL_VALID_CANDIDATE = "abstain_no_terminal_valid_candidate"


class TerminalSelectionBasis(StrEnum):
    """Recorded set-level ordering rule used for terminal-valid candidates."""

    QUERY_ONLY_SIMPLICITY = "query_only_simplicity"
    QUERY_ONLY_BEHAVIOR_THEN_SIMPLICITY = "query_only_behavior_then_simplicity"
    ABSTENTION_ONLY_CANDIDATE_NUMBER = "abstention_only_candidate_number"
    MIXED_TERMINAL_KINDS_CANDIDATE_NUMBER = "mixed_terminal_kinds_candidate_number"
    NO_TERMINAL_VALID_DIAGNOSTIC_ONLY = "no_terminal_valid_diagnostic_only"


@dataclass(frozen=True, slots=True)
class TerminalRerankingPolicy:
    """Strict version-2 selection and all-failure policy."""

    schema_version: int
    policy_id: str
    policy_version: int
    mode: CandidateRerankingMode
    candidate_count: int
    terminal_validity_policy_id: str
    all_failure_disposition: TerminalRunDisposition
    mixed_terminal_kind_tie_breaker: str
    query_complexity_scope: str
    allowed_behavior_evidence_splits: tuple[DatasetSplit, ...]
    diagnostic_order: tuple[str, ...]
    query_only_selection_order: tuple[str, ...]
    config_sha256: str

    def __post_init__(self) -> None:
        if self.schema_version != 2 or self.policy_version != 2:
            raise ValueError("terminal reranking schema and policy version must be 2")
        require_non_empty(self.policy_id, field_name="policy_id")
        if self.candidate_count != 4:
            raise ValueError("terminal reranking requires exactly four candidates")
        if (
            self.terminal_validity_policy_id
            != "query-or-structured-abstention-terminal-valid-v1"
        ):
            raise ValueError("terminal validity policy differs")
        if (
            self.all_failure_disposition
            is not TerminalRunDisposition.ABSTAIN_NO_TERMINAL_VALID_CANDIDATE
        ):
            raise ValueError("all-failure disposition differs")
        if self.mixed_terminal_kind_tie_breaker != "candidate_number_ascending":
            raise ValueError("mixed terminal-kind tie-breaker differs")
        if (
            self.query_complexity_scope
            != "terminal_valid_queries_only_when_no_valid_abstention"
        ):
            raise ValueError("query complexity scope differs")
        if self.diagnostic_order != _DIAGNOSTIC_ORDER:
            raise ValueError("diagnostic order differs")
        if self.mode is CandidateRerankingMode.LABEL_BLIND:
            if self.policy_id != "terminal-valid-label-blind-v2":
                raise ValueError("label-blind terminal policy identity differs")
            if self.allowed_behavior_evidence_splits:
                raise ValueError("label-blind policy cannot allow behavior evidence")
            if self.query_only_selection_order != _QUERY_ONLY_LABEL_BLIND_ORDER:
                raise ValueError("label-blind query-only order differs")
        else:
            if self.policy_id != "terminal-valid-behavior-development-v2":
                raise ValueError("behavior terminal policy identity differs")
            if self.allowed_behavior_evidence_splits != (
                DatasetSplit.TRAIN,
                DatasetSplit.VALIDATION,
            ):
                raise ValueError("behavior evidence must be train/validation only")
            if self.query_only_selection_order != _QUERY_ONLY_BEHAVIOR_ORDER:
                raise ValueError("behavior query-only order differs")
        _require_digest(self.config_sha256, field_name="config_sha256")


@dataclass(frozen=True, slots=True)
class TerminalCandidateFeature:
    """Complete label-blind terminal and diagnostic facts for one candidate."""

    candidate_id: str
    candidate_number: int
    terminal_retry_number: int
    generation_seed: int
    attempt_status: AttemptStatus
    raw_output_recorded: bool
    parse_success: bool
    output_schema_success: bool
    abstained: bool
    abstain_reason_non_empty: bool
    query_present: bool
    static_valid: bool | None
    execution_success: bool
    terminal_valid: bool
    terminal_kind: TerminalCandidateKind
    query_sha256: str | None
    execution_error_code: str | None
    pipe_operator_count: int | None
    non_empty_line_count: int | None
    character_count: int | None
    behavior_score: float | None
    behavior_evidence_record_id: str | None
    behavior_evidence_sha256: str | None
    behavior_evidence_split: DatasetSplit | None
    behavior_metric_policy_id: str | None
    diagnostic_rank_components: tuple[tuple[str, float], ...]

    def __post_init__(self) -> None:
        if (
            min(
                self.candidate_number,
                self.terminal_retry_number,
                self.generation_seed,
            )
            < 0
        ):
            raise ValueError("candidate feature ordinals must be non-negative")
        if self.candidate_id != f"candidate-{self.candidate_number + 1}":
            raise ValueError("candidate_id differs from candidate number")
        if self.output_schema_success != self.parse_success:
            raise ValueError("strict parse and output-schema success must agree")
        if self.parse_success and not self.raw_output_recorded:
            raise ValueError("parsed candidate requires a recorded raw output")
        if self.abstained and not self.parse_success:
            raise ValueError("unparsed candidate cannot abstain")
        if self.abstain_reason_non_empty != self.abstained:
            raise ValueError("valid structured abstention requires a non-empty reason")
        if self.query_present != (self.query_sha256 is not None):
            raise ValueError("query presence and query hash differ")
        if self.query_sha256 is not None:
            _require_digest(self.query_sha256, field_name="query_sha256")
        complexity = (
            self.pipe_operator_count,
            self.non_empty_line_count,
            self.character_count,
        )
        if self.query_present:
            if (
                self.pipe_operator_count is None
                or self.pipe_operator_count < 0
                or self.non_empty_line_count is None
                or self.non_empty_line_count <= 0
                or self.character_count is None
                or self.character_count <= 0
            ):
                raise ValueError("query candidate requires complexity features")
        elif any(value is not None for value in complexity):
            raise ValueError("query-free candidate cannot carry query complexity")
        executable = (
            self.parse_success
            and self.output_schema_success
            and not self.abstained
            and self.query_present
            and self.static_valid is True
            and self.execution_success
        )
        abstention = (
            self.parse_success
            and self.output_schema_success
            and self.abstained
            and self.abstain_reason_non_empty
            and not self.query_present
            and self.static_valid is None
            and not self.execution_success
        )
        expected_kind = (
            TerminalCandidateKind.EXECUTABLE_QUERY
            if executable
            else (
                TerminalCandidateKind.VALID_ABSTENTION
                if abstention
                else TerminalCandidateKind.INVALID
            )
        )
        if self.terminal_kind is not expected_kind:
            raise ValueError("terminal candidate kind differs from observable facts")
        if self.terminal_valid != (executable or abstention):
            raise ValueError("terminal_valid differs from observable facts")
        if self.execution_success and self.static_valid is not True:
            raise ValueError("execution success requires static validity")
        evidence = (
            self.behavior_score,
            self.behavior_evidence_record_id,
            self.behavior_evidence_sha256,
            self.behavior_evidence_split,
            self.behavior_metric_policy_id,
        )
        if any(value is None for value in evidence) and any(
            value is not None for value in evidence
        ):
            raise ValueError("behavior evidence fields must appear together")
        if self.behavior_score is not None:
            if (
                not math.isfinite(self.behavior_score)
                or not 0.0 <= self.behavior_score <= 1.0
                or self.terminal_kind is not TerminalCandidateKind.EXECUTABLE_QUERY
            ):
                raise ValueError("behavior score requires a terminal-valid query")
            assert self.behavior_evidence_sha256 is not None
            _require_digest(
                self.behavior_evidence_sha256,
                field_name="behavior_evidence_sha256",
            )
            if self.behavior_evidence_split not in {
                DatasetSplit.TRAIN,
                DatasetSplit.VALIDATION,
            }:
                raise ValueError("behavior evidence split is protected")
        expected_components = _diagnostic_components(self)
        if self.diagnostic_rank_components != expected_components:
            raise ValueError("diagnostic rank components differ from candidate facts")


@dataclass(frozen=True, slots=True)
class SensitivityCandidateReference:
    """One post-hoc strategy reference into the unchanged candidate set."""

    strategy: str
    candidate_id: str | None
    candidate_number: int | None
    query_sha256: str | None
    terminal_kind: TerminalCandidateKind | None
    attempt_status: AttemptStatus | None

    def __post_init__(self) -> None:
        if self.strategy not in {
            "candidate_1",
            "first_terminal_valid_candidate",
            "selected_label_blind_candidate",
        }:
            raise ValueError("sensitivity strategy is unsupported")
        values = (
            self.candidate_id,
            self.candidate_number,
            self.terminal_kind,
            self.attempt_status,
        )
        if any(value is None for value in values) and any(
            value is not None for value in values
        ):
            raise ValueError("sensitivity candidate identity must appear together")
        if self.candidate_number is not None:
            if self.candidate_number < 0:
                raise ValueError("sensitivity candidate number must be non-negative")
            if self.candidate_id != f"candidate-{self.candidate_number + 1}":
                raise ValueError("sensitivity candidate ID differs")
        if self.query_sha256 is not None:
            _require_digest(self.query_sha256, field_name="query_sha256")


@dataclass(frozen=True, slots=True)
class TerminalCandidateSelectionRecord:
    """Version-2 selection with nullable all-failure operational output."""

    schema_version: int
    selection_record_id: str
    selection_record_version: int
    created_at_utc: str
    run_id: str
    method: BaselineMethod
    case_id: str
    split: DatasetSplit
    source_run_manifest_id: str
    source_run_manifest_sha256: str
    generation_policy_id: str
    generation_policy_version: int
    generation_config_sha256: str
    reranking_policy_id: str
    reranking_policy_version: int
    reranking_config_sha256: str
    terminal_validity_policy_id: str
    mode: CandidateRerankingMode
    candidate_count: int
    run_disposition: TerminalRunDisposition
    selection_basis: TerminalSelectionBasis
    ordered_candidate_numbers: tuple[int, ...]
    failed_candidate_diagnostic_order: tuple[int, ...]
    terminal_valid_candidate_numbers: tuple[int, ...]
    selected_candidate_id: str | None
    selected_candidate_number: int | None
    selected_attempt_status: AttemptStatus | None
    selected_terminal_kind: TerminalCandidateKind | None
    selected_query_sha256: str | None
    selected_candidate_executed: bool | None
    behavioral_credit_eligible: bool
    behavior_evidence_supplied: bool
    behavior_evidence_used: bool
    features: tuple[TerminalCandidateFeature, ...]
    sensitivity_references: tuple[SensitivityCandidateReference, ...]
    final_test_labels_used: bool
    hidden_labels_available_to_model: bool
    native_result_rows_available_to_selector: bool
    accepted_canonical_queries_available_to_selector: bool
    evaluator_tolerances_available_to_selector: bool
    correction_or_spillover_scores_available_to_selector: bool
    native_result_rows_returned_to_model: bool
    behavior_aware_checkpoint_selection_eligible: bool
    behavior_aware_early_stopping_eligible: bool
    behavior_aware_hyperparameter_selection_eligible: bool
    behavior_aware_final_test_selection_eligible: bool
    engineering_only: bool
    scientific_comparison_eligible: bool
    warm_start_eligible: bool
    performance_benchmark: bool

    def __post_init__(self) -> None:
        if self.schema_version != 2 or self.selection_record_version != 2:
            raise ValueError("terminal selection schema and record version must be 2")
        for field_name in (
            "selection_record_id",
            "run_id",
            "case_id",
            "source_run_manifest_id",
            "generation_policy_id",
            "reranking_policy_id",
            "terminal_validity_policy_id",
        ):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        _require_utc_text(self.created_at_utc, field_name="created_at_utc")
        for field_name in (
            "source_run_manifest_sha256",
            "generation_config_sha256",
            "reranking_config_sha256",
        ):
            _require_digest(getattr(self, field_name), field_name=field_name)
        if self.candidate_count != 4 or len(self.features) != 4:
            raise ValueError("terminal selection requires four features")
        feature_by_number = self.features_by_number
        expected_numbers = tuple(range(self.candidate_count))
        if tuple(sorted(feature_by_number)) != expected_numbers:
            raise ValueError("terminal selection features are incomplete")
        if tuple(sorted(self.ordered_candidate_numbers)) != expected_numbers:
            raise ValueError("ordered candidates must be a complete permutation")
        expected_valid = tuple(
            feature.candidate_number
            for feature in self.features
            if feature.terminal_valid
        )
        if self.terminal_valid_candidate_numbers != expected_valid:
            raise ValueError("terminal-valid candidate list differs")
        expected_failed = tuple(
            feature.candidate_number
            for feature in sorted(
                (item for item in self.features if not item.terminal_valid),
                key=_diagnostic_sort_key,
                reverse=True,
            )
        )
        if self.failed_candidate_diagnostic_order != expected_failed:
            raise ValueError("failed-candidate diagnostic order differs")
        expected_order, expected_basis = _selection_order(
            self.features,
            mode=self.mode,
        )
        if (
            self.ordered_candidate_numbers != expected_order
            or self.selection_basis is not expected_basis
        ):
            raise ValueError("recorded candidate selection order differs")
        expected_evidence_supplied = any(
            feature.behavior_score is not None for feature in self.features
        )
        expected_evidence_used = (
            expected_evidence_supplied
            and expected_basis
            is TerminalSelectionBasis.QUERY_ONLY_BEHAVIOR_THEN_SIMPLICITY
        )
        if (
            self.behavior_evidence_supplied != expected_evidence_supplied
            or self.behavior_evidence_used != expected_evidence_used
        ):
            raise ValueError("behavior-evidence disposition differs")
        if not expected_valid:
            if (
                self.run_disposition
                is not TerminalRunDisposition.ABSTAIN_NO_TERMINAL_VALID_CANDIDATE
                or any(
                    value is not None
                    for value in (
                        self.selected_candidate_id,
                        self.selected_candidate_number,
                        self.selected_attempt_status,
                        self.selected_terminal_kind,
                        self.selected_query_sha256,
                        self.selected_candidate_executed,
                    )
                )
                or self.behavioral_credit_eligible
            ):
                raise ValueError("all-failure run exposes an operational selection")
        else:
            selected_number = expected_order[0]
            selected = feature_by_number[selected_number]
            if (
                self.run_disposition
                is not TerminalRunDisposition.SELECTED_TERMINAL_VALID_CANDIDATE
                or self.selected_candidate_id != selected.candidate_id
                or self.selected_candidate_number != selected_number
                or self.selected_attempt_status is not selected.attempt_status
                or self.selected_terminal_kind is not selected.terminal_kind
                or self.selected_query_sha256 != selected.query_sha256
                or self.selected_candidate_executed != selected.execution_success
                or not self.behavioral_credit_eligible
            ):
                raise ValueError("selected terminal-valid candidate summary differs")
        expected_sensitivity = _sensitivity_references(
            self.features,
            selected_label_blind_number=(
                None
                if not expected_valid
                else _selection_order(
                    self.features,
                    mode=CandidateRerankingMode.LABEL_BLIND,
                )[0][0]
            ),
        )
        if self.sensitivity_references != expected_sensitivity:
            raise ValueError("sensitivity references differ from candidate set")
        if (
            self.final_test_labels_used
            or self.hidden_labels_available_to_model
            or self.native_result_rows_available_to_selector
            or self.accepted_canonical_queries_available_to_selector
            or self.evaluator_tolerances_available_to_selector
            or self.correction_or_spillover_scores_available_to_selector
            or self.native_result_rows_returned_to_model
            or self.behavior_aware_checkpoint_selection_eligible
            or self.behavior_aware_early_stopping_eligible
            or self.behavior_aware_hyperparameter_selection_eligible
            or self.behavior_aware_final_test_selection_eligible
            or not self.engineering_only
            or self.scientific_comparison_eligible
            or self.warm_start_eligible
            or self.performance_benchmark
        ):
            raise ValueError("terminal selection violates label custody")

    @property
    def features_by_number(self) -> dict[int, TerminalCandidateFeature]:
        return {feature.candidate_number: feature for feature in self.features}


@dataclass(frozen=True, slots=True)
class TerminalSelectionReference:
    """Immutable location and SHA-256 of one terminal selection record."""

    selection_record_id: str
    relative_path: PurePosixPath
    file_sha256: str

    def __post_init__(self) -> None:
        require_non_empty(self.selection_record_id, field_name="selection_record_id")
        if self.relative_path.is_absolute() or ".." in self.relative_path.parts:
            raise ValueError("terminal selection path must stay inside output root")
        _require_digest(self.file_sha256, field_name="file_sha256")


class TerminalSelectionRecorder(Protocol):
    """Persistence boundary for a complete terminal-valid ordering."""

    def record(
        self,
        selection: TerminalCandidateSelectionRecord,
    ) -> TerminalSelectionReference: ...


class LocalTerminalSelectionRecorder:
    """Write-once local recorder for terminal-valid selection records."""

    def __init__(self, output_root: Path) -> None:
        _require_safe_output_root(output_root)
        self._output_root = output_root

    def record(
        self,
        selection: TerminalCandidateSelectionRecord,
    ) -> TerminalSelectionReference:
        for field_name, value in (
            ("run_id", selection.run_id),
            ("case_id", selection.case_id),
        ):
            if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", value) is None:
                raise BaselineArtifactError(f"{field_name} is not path-safe")
        relative_path = PurePosixPath(
            selection.run_id,
            selection.method.value,
            selection.case_id,
            "terminal-selection.json",
        )
        path = self._output_root.joinpath(*relative_path.parts)
        data = terminal_selection_json_bytes(selection)
        _write_exact(path, data)
        if load_terminal_selection(path) != selection:
            raise BaselineArtifactError("terminal selection did not round-trip")
        return TerminalSelectionReference(
            selection_record_id=selection.selection_record_id,
            relative_path=relative_path,
            file_sha256=hashlib.sha256(data).hexdigest(),
        )


def load_terminal_generation_config(
    path: Path = DEFAULT_TERMINAL_GENERATION_CONFIG,
) -> BaselineGenerationConfig:
    """Load and fail closed on the exact v2 generation policy."""
    config = load_baseline_config(path)
    observed = (
        config.policy_id,
        config.policy_version,
        config.response_schema_id,
        config.generation_seed,
        config.candidate_count,
        config.provider_retry_count,
        config.syntax_repair_attempts,
        config.temperature,
        config.top_p,
        config.do_sample,
        config.max_input_tokens,
        config.max_output_tokens,
        config.thinking_enabled,
        config.execution_timeout_seconds,
        config.selection_policy_id,
        config.selection_order,
    )
    expected = (
        "pilot-terminal-valid-rerank-generation-v2",
        2,
        "cvf-iotql-model-output-v1",
        16001,
        4,
        0,
        0,
        0.2,
        0.95,
        True,
        4096,
        768,
        False,
        30.0,
        "terminal-valid-label-blind-v2",
        _GENERATION_SELECTION_ORDER,
    )
    if observed != expected:
        raise TerminalRerankingError("terminal generation policy values differ")
    return config


def load_terminal_reranking_policy(
    path: Path = DEFAULT_TERMINAL_LABEL_BLIND_POLICY,
) -> TerminalRerankingPolicy:
    """Load one strict terminal-valid policy and hash its resolved semantics."""
    try:
        data = path.read_bytes()
    except OSError as error:
        raise TerminalRerankingError(
            f"cannot read terminal reranking policy {path}: {error}"
        ) from error
    try:
        raw = cast(Mapping[str, object], tomllib.loads(data.decode("utf-8")))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise TerminalRerankingError(
            f"invalid terminal reranking TOML: {error}"
        ) from error
    expected_keys = {
        "schema_version",
        "policy_id",
        "policy_version",
        "mode",
        "candidate_count",
        "terminal_validity_policy_id",
        "all_failure_disposition",
        "mixed_terminal_kind_tie_breaker",
        "query_complexity_scope",
        "allowed_behavior_evidence_splits",
        "diagnostic_order",
        "query_only_selection_order",
    }
    if set(raw) != expected_keys:
        raise TerminalRerankingError("terminal reranking policy keys differ")
    resolved: dict[str, object] = {
        "schema_version": _integer(raw, "schema_version"),
        "policy_id": _string(raw, "policy_id"),
        "policy_version": _integer(raw, "policy_version"),
        "mode": _string(raw, "mode"),
        "candidate_count": _integer(raw, "candidate_count"),
        "terminal_validity_policy_id": _string(raw, "terminal_validity_policy_id"),
        "all_failure_disposition": _string(raw, "all_failure_disposition"),
        "mixed_terminal_kind_tie_breaker": _string(
            raw, "mixed_terminal_kind_tie_breaker"
        ),
        "query_complexity_scope": _string(raw, "query_complexity_scope"),
        "allowed_behavior_evidence_splits": list(
            _strings(raw, "allowed_behavior_evidence_splits")
        ),
        "diagnostic_order": list(_strings(raw, "diagnostic_order")),
        "query_only_selection_order": list(_strings(raw, "query_only_selection_order")),
    }
    config_sha256 = hashlib.sha256(_canonical_json_bytes(resolved)).hexdigest()
    try:
        return TerminalRerankingPolicy(
            schema_version=cast(int, resolved["schema_version"]),
            policy_id=cast(str, resolved["policy_id"]),
            policy_version=cast(int, resolved["policy_version"]),
            mode=CandidateRerankingMode(cast(str, resolved["mode"])),
            candidate_count=cast(int, resolved["candidate_count"]),
            terminal_validity_policy_id=cast(
                str, resolved["terminal_validity_policy_id"]
            ),
            all_failure_disposition=TerminalRunDisposition(
                cast(str, resolved["all_failure_disposition"])
            ),
            mixed_terminal_kind_tie_breaker=cast(
                str, resolved["mixed_terminal_kind_tie_breaker"]
            ),
            query_complexity_scope=cast(str, resolved["query_complexity_scope"]),
            allowed_behavior_evidence_splits=tuple(
                DatasetSplit(item)
                for item in cast(
                    list[str], resolved["allowed_behavior_evidence_splits"]
                )
            ),
            diagnostic_order=tuple(cast(list[str], resolved["diagnostic_order"])),
            query_only_selection_order=tuple(
                cast(list[str], resolved["query_only_selection_order"])
            ),
            config_sha256=config_sha256,
        )
    except ValueError as error:
        raise TerminalRerankingError(
            f"invalid terminal reranking policy: {error}"
        ) from error


def rerank_terminal_baseline_run(
    record: BaselineRunRecord,
    *,
    source_run_manifest: BaselineManifestReference,
    policy: TerminalRerankingPolicy,
    behavior_evidence: Sequence[CandidateBehaviorEvidence] = (),
    created_at: datetime | None = None,
) -> TerminalCandidateSelectionRecord:
    """Create a nullable terminal-valid selection after all executions finish."""
    if record.schema_version != 2 or record.native_evaluation is None:
        raise TerminalRerankingError("terminal reranking requires a native v2 run")
    if record.candidate_count != policy.candidate_count:
        raise TerminalRerankingError("run and terminal policy counts differ")
    if (
        record.selection_policy_id != policy.policy_id
        and policy.mode is CandidateRerankingMode.LABEL_BLIND
    ):
        raise TerminalRerankingError("run and primary terminal policy differ")
    observed_run_sha256 = hashlib.sha256(baseline_run_json_bytes(record)).hexdigest()
    if observed_run_sha256 != source_run_manifest.manifest_sha256:
        raise TerminalRerankingError("source run manifest SHA-256 differs")
    expected_manifest_id = (
        f"manifest-{record.run_id}-{record.method.value}-{record.case_id}"
    )
    if source_run_manifest.manifest_id != expected_manifest_id:
        raise TerminalRerankingError("source run manifest identity differs")
    if policy.mode is CandidateRerankingMode.LABEL_BLIND and behavior_evidence:
        raise TerminalRerankingError("label-blind selector rejects behavior evidence")
    if (
        policy.mode is CandidateRerankingMode.BEHAVIOR_AWARE_DEVELOPMENT
        and record.split is DatasetSplit.TEST
    ):
        raise TerminalRerankingError("behavior-aware selector is forbidden on test")

    terminals = _terminal_attempts(record)
    evidence_by_number: dict[int, CandidateBehaviorEvidence] = {}
    for evidence in behavior_evidence:
        if evidence.candidate_number in evidence_by_number:
            raise TerminalRerankingError("duplicate behavior evidence")
        if evidence.source_split not in policy.allowed_behavior_evidence_splits:
            raise TerminalRerankingError("behavior evidence split is not allowed")
        evidence_by_number[evidence.candidate_number] = evidence
    executed_numbers = {
        number
        for number, attempt in terminals.items()
        if attempt.execution is not None and attempt.execution.executed
    }
    if policy.mode is CandidateRerankingMode.BEHAVIOR_AWARE_DEVELOPMENT:
        if set(evidence_by_number) != executed_numbers:
            raise TerminalRerankingError(
                "behavior selector requires evidence for every executed candidate"
            )
    elif evidence_by_number:
        raise TerminalRerankingError("unexpected behavior evidence")

    features = tuple(
        _candidate_feature(
            terminals[number],
            behavior_evidence=evidence_by_number.get(number),
        )
        for number in range(record.candidate_count)
    )
    ordered, basis = _selection_order(features, mode=policy.mode)
    valid_numbers = tuple(
        feature.candidate_number for feature in features if feature.terminal_valid
    )
    failed_order = tuple(
        feature.candidate_number
        for feature in sorted(
            (item for item in features if not item.terminal_valid),
            key=_diagnostic_sort_key,
            reverse=True,
        )
    )
    selected = (
        None
        if not valid_numbers
        else {item.candidate_number: item for item in features}[ordered[0]]
    )
    label_blind_order, _ = _selection_order(
        features,
        mode=CandidateRerankingMode.LABEL_BLIND,
    )
    timestamp = datetime.now(UTC) if created_at is None else created_at
    require_utc(timestamp, field_name="created_at")
    evidence_supplied = bool(evidence_by_number)
    evidence_used = (
        evidence_supplied
        and basis is TerminalSelectionBasis.QUERY_ONLY_BEHAVIOR_THEN_SIMPLICITY
    )
    return TerminalCandidateSelectionRecord(
        schema_version=2,
        selection_record_id=(
            f"terminal-selection-{record.run_id}-{record.method.value}-{record.case_id}"
        ),
        selection_record_version=2,
        created_at_utc=_utc_text(timestamp),
        run_id=record.run_id,
        method=record.method,
        case_id=record.case_id,
        split=record.split,
        source_run_manifest_id=source_run_manifest.manifest_id,
        source_run_manifest_sha256=source_run_manifest.manifest_sha256,
        generation_policy_id=record.generation_policy_id,
        generation_policy_version=record.generation_policy_version,
        generation_config_sha256=record.generation_config_sha256,
        reranking_policy_id=policy.policy_id,
        reranking_policy_version=policy.policy_version,
        reranking_config_sha256=policy.config_sha256,
        terminal_validity_policy_id=policy.terminal_validity_policy_id,
        mode=policy.mode,
        candidate_count=record.candidate_count,
        run_disposition=(
            TerminalRunDisposition.ABSTAIN_NO_TERMINAL_VALID_CANDIDATE
            if selected is None
            else TerminalRunDisposition.SELECTED_TERMINAL_VALID_CANDIDATE
        ),
        selection_basis=basis,
        ordered_candidate_numbers=ordered,
        failed_candidate_diagnostic_order=failed_order,
        terminal_valid_candidate_numbers=valid_numbers,
        selected_candidate_id=None if selected is None else selected.candidate_id,
        selected_candidate_number=(
            None if selected is None else selected.candidate_number
        ),
        selected_attempt_status=(None if selected is None else selected.attempt_status),
        selected_terminal_kind=(None if selected is None else selected.terminal_kind),
        selected_query_sha256=None if selected is None else selected.query_sha256,
        selected_candidate_executed=(
            None if selected is None else selected.execution_success
        ),
        behavioral_credit_eligible=selected is not None,
        behavior_evidence_supplied=evidence_supplied,
        behavior_evidence_used=evidence_used,
        features=features,
        sensitivity_references=_sensitivity_references(
            features,
            selected_label_blind_number=(
                None if not valid_numbers else label_blind_order[0]
            ),
        ),
        final_test_labels_used=False,
        hidden_labels_available_to_model=False,
        native_result_rows_available_to_selector=False,
        accepted_canonical_queries_available_to_selector=False,
        evaluator_tolerances_available_to_selector=False,
        correction_or_spillover_scores_available_to_selector=False,
        native_result_rows_returned_to_model=False,
        behavior_aware_checkpoint_selection_eligible=False,
        behavior_aware_early_stopping_eligible=False,
        behavior_aware_hyperparameter_selection_eligible=False,
        behavior_aware_final_test_selection_eligible=False,
        engineering_only=True,
        scientific_comparison_eligible=False,
        warm_start_eligible=False,
        performance_benchmark=False,
    )


def terminal_selection_to_payload(
    selection: TerminalCandidateSelectionRecord,
) -> dict[str, object]:
    """Return a canonical machine-readable terminal selection payload."""
    return {
        "accepted_canonical_queries_available_to_selector": (
            selection.accepted_canonical_queries_available_to_selector
        ),
        "behavior_aware_checkpoint_selection_eligible": (
            selection.behavior_aware_checkpoint_selection_eligible
        ),
        "behavior_aware_early_stopping_eligible": (
            selection.behavior_aware_early_stopping_eligible
        ),
        "behavior_aware_final_test_selection_eligible": (
            selection.behavior_aware_final_test_selection_eligible
        ),
        "behavior_aware_hyperparameter_selection_eligible": (
            selection.behavior_aware_hyperparameter_selection_eligible
        ),
        "behavior_evidence_supplied": selection.behavior_evidence_supplied,
        "behavior_evidence_used": selection.behavior_evidence_used,
        "behavioral_credit_eligible": selection.behavioral_credit_eligible,
        "candidate_count": selection.candidate_count,
        "case_id": selection.case_id,
        "correction_or_spillover_scores_available_to_selector": (
            selection.correction_or_spillover_scores_available_to_selector
        ),
        "created_at_utc": selection.created_at_utc,
        "engineering_only": selection.engineering_only,
        "evaluator_tolerances_available_to_selector": (
            selection.evaluator_tolerances_available_to_selector
        ),
        "failed_candidate_diagnostic_order": list(
            selection.failed_candidate_diagnostic_order
        ),
        "features": [_feature_payload(feature) for feature in selection.features],
        "final_test_labels_used": selection.final_test_labels_used,
        "generation_config_sha256": selection.generation_config_sha256,
        "generation_policy_id": selection.generation_policy_id,
        "generation_policy_version": selection.generation_policy_version,
        "hidden_labels_available_to_model": selection.hidden_labels_available_to_model,
        "method": selection.method.value,
        "mode": selection.mode.value,
        "native_result_rows_available_to_selector": (
            selection.native_result_rows_available_to_selector
        ),
        "native_result_rows_returned_to_model": (
            selection.native_result_rows_returned_to_model
        ),
        "ordered_candidate_numbers": list(selection.ordered_candidate_numbers),
        "performance_benchmark": selection.performance_benchmark,
        "reranking_config_sha256": selection.reranking_config_sha256,
        "reranking_policy_id": selection.reranking_policy_id,
        "reranking_policy_version": selection.reranking_policy_version,
        "run_disposition": selection.run_disposition.value,
        "run_id": selection.run_id,
        "schema_version": selection.schema_version,
        "scientific_comparison_eligible": selection.scientific_comparison_eligible,
        "selected_attempt_status": (
            None
            if selection.selected_attempt_status is None
            else selection.selected_attempt_status.value
        ),
        "selected_candidate_executed": selection.selected_candidate_executed,
        "selected_candidate_id": selection.selected_candidate_id,
        "selected_candidate_number": selection.selected_candidate_number,
        "selected_query_sha256": selection.selected_query_sha256,
        "selected_terminal_kind": (
            None
            if selection.selected_terminal_kind is None
            else selection.selected_terminal_kind.value
        ),
        "selection_basis": selection.selection_basis.value,
        "selection_record_id": selection.selection_record_id,
        "selection_record_version": selection.selection_record_version,
        "sensitivity_references": [
            _sensitivity_payload(reference)
            for reference in selection.sensitivity_references
        ],
        "source_run_manifest_id": selection.source_run_manifest_id,
        "source_run_manifest_sha256": selection.source_run_manifest_sha256,
        "split": selection.split.value,
        "terminal_valid_candidate_numbers": list(
            selection.terminal_valid_candidate_numbers
        ),
        "terminal_validity_policy_id": selection.terminal_validity_policy_id,
        "warm_start_eligible": selection.warm_start_eligible,
    }


def terminal_selection_from_payload(
    value: object,
) -> TerminalCandidateSelectionRecord:
    """Parse one strict terminal-valid selection payload."""
    raw = _mapping(value, location="terminal_selection")
    expected_keys = set(terminal_selection_to_payload(_placeholder_selection()))
    _require_keys(raw, expected_keys, location="terminal_selection")
    selected_status = _optional_string(raw, "selected_attempt_status")
    selected_kind = _optional_string(raw, "selected_terminal_kind")
    try:
        return TerminalCandidateSelectionRecord(
            schema_version=_integer(raw, "schema_version"),
            selection_record_id=_string(raw, "selection_record_id"),
            selection_record_version=_integer(raw, "selection_record_version"),
            created_at_utc=_string(raw, "created_at_utc"),
            run_id=_string(raw, "run_id"),
            method=BaselineMethod(_string(raw, "method")),
            case_id=_string(raw, "case_id"),
            split=DatasetSplit(_string(raw, "split")),
            source_run_manifest_id=_string(raw, "source_run_manifest_id"),
            source_run_manifest_sha256=_string(raw, "source_run_manifest_sha256"),
            generation_policy_id=_string(raw, "generation_policy_id"),
            generation_policy_version=_integer(raw, "generation_policy_version"),
            generation_config_sha256=_string(raw, "generation_config_sha256"),
            reranking_policy_id=_string(raw, "reranking_policy_id"),
            reranking_policy_version=_integer(raw, "reranking_policy_version"),
            reranking_config_sha256=_string(raw, "reranking_config_sha256"),
            terminal_validity_policy_id=_string(raw, "terminal_validity_policy_id"),
            mode=CandidateRerankingMode(_string(raw, "mode")),
            candidate_count=_integer(raw, "candidate_count"),
            run_disposition=TerminalRunDisposition(_string(raw, "run_disposition")),
            selection_basis=TerminalSelectionBasis(_string(raw, "selection_basis")),
            ordered_candidate_numbers=_integer_tuple(
                raw["ordered_candidate_numbers"], "ordered_candidate_numbers"
            ),
            failed_candidate_diagnostic_order=_integer_tuple(
                raw["failed_candidate_diagnostic_order"],
                "failed_candidate_diagnostic_order",
            ),
            terminal_valid_candidate_numbers=_integer_tuple(
                raw["terminal_valid_candidate_numbers"],
                "terminal_valid_candidate_numbers",
            ),
            selected_candidate_id=_optional_string(raw, "selected_candidate_id"),
            selected_candidate_number=_optional_integer(
                raw, "selected_candidate_number"
            ),
            selected_attempt_status=(
                None if selected_status is None else AttemptStatus(selected_status)
            ),
            selected_terminal_kind=(
                None if selected_kind is None else TerminalCandidateKind(selected_kind)
            ),
            selected_query_sha256=_optional_string(raw, "selected_query_sha256"),
            selected_candidate_executed=_optional_boolean(
                raw, "selected_candidate_executed"
            ),
            behavioral_credit_eligible=_boolean(raw, "behavioral_credit_eligible"),
            behavior_evidence_supplied=_boolean(raw, "behavior_evidence_supplied"),
            behavior_evidence_used=_boolean(raw, "behavior_evidence_used"),
            features=tuple(
                _feature_from_payload(item, index=index)
                for index, item in enumerate(_list(raw["features"], "features"))
            ),
            sensitivity_references=tuple(
                _sensitivity_from_payload(item, index=index)
                for index, item in enumerate(
                    _list(raw["sensitivity_references"], "sensitivity_references")
                )
            ),
            final_test_labels_used=_boolean(raw, "final_test_labels_used"),
            hidden_labels_available_to_model=_boolean(
                raw, "hidden_labels_available_to_model"
            ),
            native_result_rows_available_to_selector=_boolean(
                raw, "native_result_rows_available_to_selector"
            ),
            accepted_canonical_queries_available_to_selector=_boolean(
                raw, "accepted_canonical_queries_available_to_selector"
            ),
            evaluator_tolerances_available_to_selector=_boolean(
                raw, "evaluator_tolerances_available_to_selector"
            ),
            correction_or_spillover_scores_available_to_selector=_boolean(
                raw, "correction_or_spillover_scores_available_to_selector"
            ),
            native_result_rows_returned_to_model=_boolean(
                raw, "native_result_rows_returned_to_model"
            ),
            behavior_aware_checkpoint_selection_eligible=_boolean(
                raw, "behavior_aware_checkpoint_selection_eligible"
            ),
            behavior_aware_early_stopping_eligible=_boolean(
                raw, "behavior_aware_early_stopping_eligible"
            ),
            behavior_aware_hyperparameter_selection_eligible=_boolean(
                raw, "behavior_aware_hyperparameter_selection_eligible"
            ),
            behavior_aware_final_test_selection_eligible=_boolean(
                raw, "behavior_aware_final_test_selection_eligible"
            ),
            engineering_only=_boolean(raw, "engineering_only"),
            scientific_comparison_eligible=_boolean(
                raw, "scientific_comparison_eligible"
            ),
            warm_start_eligible=_boolean(raw, "warm_start_eligible"),
            performance_benchmark=_boolean(raw, "performance_benchmark"),
        )
    except ValueError as error:
        raise TerminalRerankingError(f"invalid terminal selection: {error}") from error


def terminal_selection_json_bytes(
    selection: TerminalCandidateSelectionRecord,
) -> bytes:
    return _canonical_json_bytes(terminal_selection_to_payload(selection)) + b"\n"


def load_terminal_selection(path: Path) -> TerminalCandidateSelectionRecord:
    try:
        data = path.read_bytes()
    except OSError as error:
        raise BaselineArtifactError(
            f"cannot read terminal selection {path}: {error}"
        ) from error
    if not data.endswith(b"\n"):
        raise BaselineArtifactError("terminal selection must end with a newline")
    try:
        return terminal_selection_from_payload(json.loads(data))
    except (json.JSONDecodeError, TerminalRerankingError) as error:
        raise BaselineArtifactError(
            f"invalid terminal selection {path}: {error}"
        ) from error


def _terminal_attempts(record: BaselineRunRecord) -> dict[int, BaselineAttempt]:
    grouped: dict[int, list[BaselineAttempt]] = {
        number: [] for number in range(record.candidate_count)
    }
    for attempt in record.attempts:
        grouped[attempt.candidate_number].append(attempt)
    terminals: dict[int, BaselineAttempt] = {}
    for number, attempts in grouped.items():
        if not attempts:
            raise TerminalRerankingError(f"candidate {number} has no attempt")
        ordered = sorted(attempts, key=lambda item: item.retry_number)
        if [item.retry_number for item in ordered] != list(range(len(ordered))):
            raise TerminalRerankingError("candidate retries are incomplete")
        terminal = ordered[-1]
        if terminal.status is AttemptStatus.PARSED_NOT_EXECUTED:
            raise TerminalRerankingError("parsed query was not natively executed")
        terminals[number] = terminal
    return terminals


def _candidate_feature(
    attempt: BaselineAttempt,
    *,
    behavior_evidence: CandidateBehaviorEvidence | None,
) -> TerminalCandidateFeature:
    parsed = attempt.parsed_output
    parse_success = parsed is not None
    abstained = False if parsed is None else parsed.abstain
    abstain_reason_non_empty = bool(
        parsed is not None
        and parsed.abstain
        and parsed.abstain_reason is not None
        and parsed.abstain_reason.strip()
    )
    query = None if parsed is None else parsed.revised_query
    query_sha256 = None if parsed is None else parsed.revised_query_sha256
    query_present = query is not None
    execution = attempt.execution
    static_valid = None if execution is None else execution.static_valid
    execution_success = False if execution is None else execution.executed
    executable = (
        parse_success
        and not abstained
        and query_present
        and static_valid is True
        and execution_success
    )
    valid_abstention = (
        parse_success
        and abstained
        and abstain_reason_non_empty
        and not query_present
        and static_valid is None
        and not execution_success
    )
    terminal_kind = (
        TerminalCandidateKind.EXECUTABLE_QUERY
        if executable
        else (
            TerminalCandidateKind.VALID_ABSTENTION
            if valid_abstention
            else TerminalCandidateKind.INVALID
        )
    )
    if behavior_evidence is not None:
        if terminal_kind is not TerminalCandidateKind.EXECUTABLE_QUERY:
            raise TerminalRerankingError(
                "behavior evidence requires a terminal-valid query"
            )
        if query_sha256 != behavior_evidence.query_sha256:
            raise TerminalRerankingError("behavior evidence query SHA-256 differs")
    complexity = _query_complexity(query)
    diagnostic_components = _diagnostic_components_from_values(
        candidate_number=attempt.candidate_number,
        parse_success=parse_success,
        output_schema_success=parse_success,
        abstained=abstained,
        abstain_reason_non_empty=abstain_reason_non_empty,
        static_valid=static_valid,
        execution_success=execution_success,
        query_present=query_present,
        pipe_operator_count=complexity[0],
        non_empty_line_count=complexity[1],
        character_count=complexity[2],
    )
    return TerminalCandidateFeature(
        candidate_id=f"candidate-{attempt.candidate_number + 1}",
        candidate_number=attempt.candidate_number,
        terminal_retry_number=attempt.retry_number,
        generation_seed=attempt.generation_seed,
        attempt_status=attempt.status,
        raw_output_recorded=attempt.raw_output is not None,
        parse_success=parse_success,
        output_schema_success=parse_success,
        abstained=abstained,
        abstain_reason_non_empty=abstain_reason_non_empty,
        query_present=query_present,
        static_valid=static_valid,
        execution_success=execution_success,
        terminal_valid=executable or valid_abstention,
        terminal_kind=terminal_kind,
        query_sha256=query_sha256,
        execution_error_code=None if execution is None else execution.error_code,
        pipe_operator_count=complexity[0],
        non_empty_line_count=complexity[1],
        character_count=complexity[2],
        behavior_score=(
            None if behavior_evidence is None else behavior_evidence.behavior_score
        ),
        behavior_evidence_record_id=(
            None
            if behavior_evidence is None
            else behavior_evidence.evaluation_record_id
        ),
        behavior_evidence_sha256=(
            None
            if behavior_evidence is None
            else behavior_evidence.evaluation_record_sha256
        ),
        behavior_evidence_split=(
            None if behavior_evidence is None else behavior_evidence.source_split
        ),
        behavior_metric_policy_id=(
            None if behavior_evidence is None else behavior_evidence.metric_policy_id
        ),
        diagnostic_rank_components=diagnostic_components,
    )


def _selection_order(
    features: Sequence[TerminalCandidateFeature],
    *,
    mode: CandidateRerankingMode,
) -> tuple[tuple[int, ...], TerminalSelectionBasis]:
    valid = tuple(feature for feature in features if feature.terminal_valid)
    invalid = tuple(feature for feature in features if not feature.terminal_valid)
    invalid_order = tuple(
        feature.candidate_number
        for feature in sorted(
            invalid,
            key=_diagnostic_sort_key,
            reverse=True,
        )
    )
    if not valid:
        return invalid_order, TerminalSelectionBasis.NO_TERMINAL_VALID_DIAGNOSTIC_ONLY
    kinds = {feature.terminal_kind for feature in valid}
    if len(kinds) > 1:
        valid_order = tuple(
            feature.candidate_number
            for feature in sorted(valid, key=lambda item: item.candidate_number)
        )
        basis = TerminalSelectionBasis.MIXED_TERMINAL_KINDS_CANDIDATE_NUMBER
    elif kinds == {TerminalCandidateKind.VALID_ABSTENTION}:
        valid_order = tuple(
            feature.candidate_number
            for feature in sorted(valid, key=lambda item: item.candidate_number)
        )
        basis = TerminalSelectionBasis.ABSTENTION_ONLY_CANDIDATE_NUMBER
    else:
        if mode is CandidateRerankingMode.BEHAVIOR_AWARE_DEVELOPMENT:
            if any(feature.behavior_score is None for feature in valid):
                raise TerminalRerankingError(
                    "query-only behavior selection lacks complete evidence"
                )
            valid_order = tuple(
                feature.candidate_number
                for feature in sorted(
                    valid,
                    key=lambda item: (
                        cast(float, item.behavior_score),
                        -cast(int, item.pipe_operator_count),
                        -cast(int, item.non_empty_line_count),
                        -cast(int, item.character_count),
                        -item.candidate_number,
                    ),
                    reverse=True,
                )
            )
            basis = TerminalSelectionBasis.QUERY_ONLY_BEHAVIOR_THEN_SIMPLICITY
        else:
            valid_order = tuple(
                feature.candidate_number
                for feature in sorted(
                    valid,
                    key=lambda item: (
                        -cast(int, item.pipe_operator_count),
                        -cast(int, item.non_empty_line_count),
                        -cast(int, item.character_count),
                        -item.candidate_number,
                    ),
                    reverse=True,
                )
            )
            basis = TerminalSelectionBasis.QUERY_ONLY_SIMPLICITY
    return (*valid_order, *invalid_order), basis


def _diagnostic_components(
    feature: TerminalCandidateFeature,
) -> tuple[tuple[str, float], ...]:
    return _diagnostic_components_from_values(
        candidate_number=feature.candidate_number,
        parse_success=feature.parse_success,
        output_schema_success=feature.output_schema_success,
        abstained=feature.abstained,
        abstain_reason_non_empty=feature.abstain_reason_non_empty,
        static_valid=feature.static_valid,
        execution_success=feature.execution_success,
        query_present=feature.query_present,
        pipe_operator_count=feature.pipe_operator_count,
        non_empty_line_count=feature.non_empty_line_count,
        character_count=feature.character_count,
    )


def _diagnostic_components_from_values(
    *,
    candidate_number: int,
    parse_success: bool,
    output_schema_success: bool,
    abstained: bool,
    abstain_reason_non_empty: bool,
    static_valid: bool | None,
    execution_success: bool,
    query_present: bool,
    pipe_operator_count: int | None,
    non_empty_line_count: int | None,
    character_count: int | None,
) -> tuple[tuple[str, float], ...]:
    values = {
        "parse_success": float(parse_success),
        "output_schema_success": float(output_schema_success),
        "well_formed_abstention": float(abstained and abstain_reason_non_empty),
        "static_valid": float(static_valid is True),
        "execution_success": float(execution_success),
        "query_present": float(query_present),
        "negative_pipe_operator_count": -float(pipe_operator_count or 0),
        "negative_non_empty_line_count": -float(non_empty_line_count or 0),
        "negative_character_count": -float(character_count or 0),
        "negative_candidate_number": -float(candidate_number),
    }
    return tuple((name, values[name]) for name in _DIAGNOSTIC_ORDER)


def _diagnostic_sort_key(feature: TerminalCandidateFeature) -> tuple[float, ...]:
    return tuple(value for _, value in feature.diagnostic_rank_components)


def _query_complexity(query: str | None) -> tuple[int | None, int | None, int | None]:
    if query is None:
        return None, None, None
    lines = tuple(line for line in query.splitlines() if line.strip())
    return query.count("|"), len(lines), len(query)


def _sensitivity_references(
    features: Sequence[TerminalCandidateFeature],
    *,
    selected_label_blind_number: int | None,
) -> tuple[SensitivityCandidateReference, ...]:
    by_number = {feature.candidate_number: feature for feature in features}
    first_valid_number = next(
        (number for number in sorted(by_number) if by_number[number].terminal_valid),
        None,
    )
    return (
        _sensitivity_reference("candidate_1", by_number[0]),
        _sensitivity_reference(
            "first_terminal_valid_candidate",
            None if first_valid_number is None else by_number[first_valid_number],
        ),
        _sensitivity_reference(
            "selected_label_blind_candidate",
            (
                None
                if selected_label_blind_number is None
                else by_number[selected_label_blind_number]
            ),
        ),
    )


def _sensitivity_reference(
    strategy: str,
    feature: TerminalCandidateFeature | None,
) -> SensitivityCandidateReference:
    return SensitivityCandidateReference(
        strategy=strategy,
        candidate_id=None if feature is None else feature.candidate_id,
        candidate_number=None if feature is None else feature.candidate_number,
        query_sha256=None if feature is None else feature.query_sha256,
        terminal_kind=None if feature is None else feature.terminal_kind,
        attempt_status=None if feature is None else feature.attempt_status,
    )


def _feature_payload(feature: TerminalCandidateFeature) -> dict[str, object]:
    return {
        "abstain_reason_non_empty": feature.abstain_reason_non_empty,
        "abstained": feature.abstained,
        "attempt_status": feature.attempt_status.value,
        "behavior_evidence_record_id": feature.behavior_evidence_record_id,
        "behavior_evidence_sha256": feature.behavior_evidence_sha256,
        "behavior_evidence_split": (
            None
            if feature.behavior_evidence_split is None
            else feature.behavior_evidence_split.value
        ),
        "behavior_metric_policy_id": feature.behavior_metric_policy_id,
        "behavior_score": feature.behavior_score,
        "candidate_id": feature.candidate_id,
        "candidate_number": feature.candidate_number,
        "character_count": feature.character_count,
        "diagnostic_rank_components": [
            {"name": name, "value": value}
            for name, value in feature.diagnostic_rank_components
        ],
        "execution_error_code": feature.execution_error_code,
        "execution_success": feature.execution_success,
        "generation_seed": feature.generation_seed,
        "non_empty_line_count": feature.non_empty_line_count,
        "output_schema_success": feature.output_schema_success,
        "parse_success": feature.parse_success,
        "pipe_operator_count": feature.pipe_operator_count,
        "query_present": feature.query_present,
        "query_sha256": feature.query_sha256,
        "raw_output_recorded": feature.raw_output_recorded,
        "static_valid": feature.static_valid,
        "terminal_kind": feature.terminal_kind.value,
        "terminal_retry_number": feature.terminal_retry_number,
        "terminal_valid": feature.terminal_valid,
    }


def _feature_from_payload(value: object, *, index: int) -> TerminalCandidateFeature:
    raw = _mapping(value, location=f"features[{index}]")
    expected_keys = set(_feature_payload(_placeholder_feature()))
    _require_keys(raw, expected_keys, location=f"features[{index}]")
    components = tuple(
        _rank_component(item, index=rank_index)
        for rank_index, item in enumerate(
            _list(raw["diagnostic_rank_components"], "diagnostic_rank_components")
        )
    )
    evidence_split = _optional_string(raw, "behavior_evidence_split")
    return TerminalCandidateFeature(
        candidate_id=_string(raw, "candidate_id"),
        candidate_number=_integer(raw, "candidate_number"),
        terminal_retry_number=_integer(raw, "terminal_retry_number"),
        generation_seed=_integer(raw, "generation_seed"),
        attempt_status=AttemptStatus(_string(raw, "attempt_status")),
        raw_output_recorded=_boolean(raw, "raw_output_recorded"),
        parse_success=_boolean(raw, "parse_success"),
        output_schema_success=_boolean(raw, "output_schema_success"),
        abstained=_boolean(raw, "abstained"),
        abstain_reason_non_empty=_boolean(raw, "abstain_reason_non_empty"),
        query_present=_boolean(raw, "query_present"),
        static_valid=_optional_boolean(raw, "static_valid"),
        execution_success=_boolean(raw, "execution_success"),
        terminal_valid=_boolean(raw, "terminal_valid"),
        terminal_kind=TerminalCandidateKind(_string(raw, "terminal_kind")),
        query_sha256=_optional_string(raw, "query_sha256"),
        execution_error_code=_optional_string(raw, "execution_error_code"),
        pipe_operator_count=_optional_integer(raw, "pipe_operator_count"),
        non_empty_line_count=_optional_integer(raw, "non_empty_line_count"),
        character_count=_optional_integer(raw, "character_count"),
        behavior_score=_optional_number(raw, "behavior_score"),
        behavior_evidence_record_id=_optional_string(
            raw, "behavior_evidence_record_id"
        ),
        behavior_evidence_sha256=_optional_string(raw, "behavior_evidence_sha256"),
        behavior_evidence_split=(
            None if evidence_split is None else DatasetSplit(evidence_split)
        ),
        behavior_metric_policy_id=_optional_string(raw, "behavior_metric_policy_id"),
        diagnostic_rank_components=components,
    )


def _sensitivity_payload(
    reference: SensitivityCandidateReference,
) -> dict[str, object]:
    return {
        "attempt_status": (
            None if reference.attempt_status is None else reference.attempt_status.value
        ),
        "candidate_id": reference.candidate_id,
        "candidate_number": reference.candidate_number,
        "query_sha256": reference.query_sha256,
        "strategy": reference.strategy,
        "terminal_kind": (
            None if reference.terminal_kind is None else reference.terminal_kind.value
        ),
    }


def _sensitivity_from_payload(
    value: object,
    *,
    index: int,
) -> SensitivityCandidateReference:
    raw = _mapping(value, location=f"sensitivity_references[{index}]")
    expected = set(
        _sensitivity_payload(
            SensitivityCandidateReference(
                strategy="candidate_1",
                candidate_id=None,
                candidate_number=None,
                query_sha256=None,
                terminal_kind=None,
                attempt_status=None,
            )
        )
    )
    _require_keys(raw, expected, location=f"sensitivity_references[{index}]")
    terminal_kind = _optional_string(raw, "terminal_kind")
    attempt_status = _optional_string(raw, "attempt_status")
    return SensitivityCandidateReference(
        strategy=_string(raw, "strategy"),
        candidate_id=_optional_string(raw, "candidate_id"),
        candidate_number=_optional_integer(raw, "candidate_number"),
        query_sha256=_optional_string(raw, "query_sha256"),
        terminal_kind=(
            None if terminal_kind is None else TerminalCandidateKind(terminal_kind)
        ),
        attempt_status=(
            None if attempt_status is None else AttemptStatus(attempt_status)
        ),
    )


def _placeholder_feature(candidate_number: int = 0) -> TerminalCandidateFeature:
    diagnostic_components = _diagnostic_components_from_values(
        candidate_number=candidate_number,
        parse_success=False,
        output_schema_success=False,
        abstained=False,
        abstain_reason_non_empty=False,
        static_valid=None,
        execution_success=False,
        query_present=False,
        pipe_operator_count=None,
        non_empty_line_count=None,
        character_count=None,
    )
    return TerminalCandidateFeature(
        candidate_id=f"candidate-{candidate_number + 1}",
        candidate_number=candidate_number,
        terminal_retry_number=0,
        generation_seed=0,
        attempt_status=AttemptStatus.PARSE_ERROR,
        raw_output_recorded=True,
        parse_success=False,
        output_schema_success=False,
        abstained=False,
        abstain_reason_non_empty=False,
        query_present=False,
        static_valid=None,
        execution_success=False,
        terminal_valid=False,
        terminal_kind=TerminalCandidateKind.INVALID,
        query_sha256=None,
        execution_error_code=None,
        pipe_operator_count=None,
        non_empty_line_count=None,
        character_count=None,
        behavior_score=None,
        behavior_evidence_record_id=None,
        behavior_evidence_sha256=None,
        behavior_evidence_split=None,
        behavior_metric_policy_id=None,
        diagnostic_rank_components=diagnostic_components,
    )


def _placeholder_selection() -> TerminalCandidateSelectionRecord:
    features = tuple(_placeholder_feature(number) for number in range(4))
    digest = "0" * 64
    ordered, basis = _selection_order(
        features,
        mode=CandidateRerankingMode.LABEL_BLIND,
    )
    return TerminalCandidateSelectionRecord(
        schema_version=2,
        selection_record_id="placeholder-terminal-selection",
        selection_record_version=2,
        created_at_utc="2026-01-01T00:00:00Z",
        run_id="placeholder-run",
        method=BaselineMethod.FROZEN,
        case_id="placeholder-case",
        split=DatasetSplit.TRAIN,
        source_run_manifest_id="placeholder-manifest",
        source_run_manifest_sha256=digest,
        generation_policy_id="pilot-terminal-valid-rerank-generation-v2",
        generation_policy_version=2,
        generation_config_sha256=digest,
        reranking_policy_id="terminal-valid-label-blind-v2",
        reranking_policy_version=2,
        reranking_config_sha256=digest,
        terminal_validity_policy_id=(
            "query-or-structured-abstention-terminal-valid-v1"
        ),
        mode=CandidateRerankingMode.LABEL_BLIND,
        candidate_count=4,
        run_disposition=(TerminalRunDisposition.ABSTAIN_NO_TERMINAL_VALID_CANDIDATE),
        selection_basis=basis,
        ordered_candidate_numbers=ordered,
        failed_candidate_diagnostic_order=ordered,
        terminal_valid_candidate_numbers=(),
        selected_candidate_id=None,
        selected_candidate_number=None,
        selected_attempt_status=None,
        selected_terminal_kind=None,
        selected_query_sha256=None,
        selected_candidate_executed=None,
        behavioral_credit_eligible=False,
        behavior_evidence_supplied=False,
        behavior_evidence_used=False,
        features=features,
        sensitivity_references=_sensitivity_references(
            features,
            selected_label_blind_number=None,
        ),
        final_test_labels_used=False,
        hidden_labels_available_to_model=False,
        native_result_rows_available_to_selector=False,
        accepted_canonical_queries_available_to_selector=False,
        evaluator_tolerances_available_to_selector=False,
        correction_or_spillover_scores_available_to_selector=False,
        native_result_rows_returned_to_model=False,
        behavior_aware_checkpoint_selection_eligible=False,
        behavior_aware_early_stopping_eligible=False,
        behavior_aware_hyperparameter_selection_eligible=False,
        behavior_aware_final_test_selection_eligible=False,
        engineering_only=True,
        scientific_comparison_eligible=False,
        warm_start_eligible=False,
        performance_benchmark=False,
    )


def _rank_component(value: object, *, index: int) -> tuple[str, float]:
    raw = _mapping(value, location=f"rank_components[{index}]")
    _require_keys(raw, {"name", "value"}, location=f"rank_components[{index}]")
    return _string(raw, "name"), _number(raw, "value")


def _canonical_json_bytes(value: object) -> bytes:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")


def _write_exact(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.read_bytes() != data:
            raise BaselineArtifactError(
                f"refusing to overwrite terminal selection: {path}"
            )
        return
    path.write_bytes(data)


def _require_safe_output_root(path: Path) -> None:
    if path == Path("."):
        raise ValueError("output root must identify a named child directory")
    resolved = path.resolve()
    private_root = Path("data/labels").resolve()
    if resolved == private_root or private_root in resolved.parents:
        raise ValueError("terminal selections cannot be written under private labels")


def _require_digest(value: str, *, field_name: str) -> None:
    if re.fullmatch(r"[a-f0-9]{64}", value) is None:
        raise ValueError(f"{field_name} must be a SHA-256 digest")


def _require_utc_text(value: str, *, field_name: str) -> None:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        require_utc(parsed, field_name=field_name)
    except ValueError as error:
        raise ValueError(f"invalid {field_name}: {error}") from error


def _utc_text(value: datetime) -> str:
    return value.isoformat().replace("+00:00", "Z")


def _mapping(value: object, *, location: str) -> Mapping[str, object]:
    if not isinstance(value, Mapping) or any(not isinstance(key, str) for key in value):
        raise TerminalRerankingError(f"{location} must be an object")
    return cast(Mapping[str, object], value)


def _require_keys(
    value: Mapping[str, object],
    expected: set[str],
    *,
    location: str,
) -> None:
    if set(value) != expected:
        raise TerminalRerankingError(f"{location} keys differ")


def _string(value: Mapping[str, object], key: str) -> str:
    item = value.get(key)
    if not isinstance(item, str) or not item:
        raise TerminalRerankingError(f"{key} must be non-empty text")
    return item


def _optional_string(value: Mapping[str, object], key: str) -> str | None:
    item = value.get(key)
    if item is None:
        return None
    if not isinstance(item, str) or not item:
        raise TerminalRerankingError(f"{key} must be null or non-empty text")
    return item


def _integer(value: Mapping[str, object], key: str) -> int:
    item = value.get(key)
    if isinstance(item, bool) or not isinstance(item, int):
        raise TerminalRerankingError(f"{key} must be an integer")
    return item


def _optional_integer(value: Mapping[str, object], key: str) -> int | None:
    item = value.get(key)
    if item is None:
        return None
    if isinstance(item, bool) or not isinstance(item, int):
        raise TerminalRerankingError(f"{key} must be null or an integer")
    return item


def _boolean(value: Mapping[str, object], key: str) -> bool:
    item = value.get(key)
    if not isinstance(item, bool):
        raise TerminalRerankingError(f"{key} must be a boolean")
    return item


def _optional_boolean(value: Mapping[str, object], key: str) -> bool | None:
    item = value.get(key)
    if item is None:
        return None
    if not isinstance(item, bool):
        raise TerminalRerankingError(f"{key} must be null or a boolean")
    return item


def _number(value: Mapping[str, object], key: str) -> float:
    item = value.get(key)
    if isinstance(item, bool) or not isinstance(item, int | float):
        raise TerminalRerankingError(f"{key} must be numeric")
    number = float(item)
    if not math.isfinite(number):
        raise TerminalRerankingError(f"{key} must be finite")
    return number


def _optional_number(value: Mapping[str, object], key: str) -> float | None:
    if value.get(key) is None:
        return None
    return _number(value, key)


def _list(value: object, location: str) -> list[object]:
    if not isinstance(value, list):
        raise TerminalRerankingError(f"{location} must be a list")
    return cast(list[object], value)


def _strings(value: Mapping[str, object], key: str) -> tuple[str, ...]:
    items = _list(value.get(key), key)
    if any(not isinstance(item, str) or not item for item in items):
        raise TerminalRerankingError(f"{key} must contain non-empty text")
    return tuple(cast(list[str], items))


def _integer_tuple(value: object, location: str) -> tuple[int, ...]:
    items = _list(value, location)
    if any(isinstance(item, bool) or not isinstance(item, int) for item in items):
        raise TerminalRerankingError(f"{location} must contain integers")
    return tuple(cast(list[int], items))
