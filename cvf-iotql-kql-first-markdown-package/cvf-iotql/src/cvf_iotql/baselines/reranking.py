"""Native-execution candidate reranking without final-test label access."""

from __future__ import annotations

import hashlib
import json
import math
import re
import tomllib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path, PurePosixPath
from typing import Protocol, cast

from cvf_iotql.baselines.artifacts import (
    BaselineArtifactError,
    BaselineManifestRecorder,
    RawOutputRecorder,
)
from cvf_iotql.baselines.config import BaselineGenerationConfig
from cvf_iotql.baselines.models import (
    AttemptStatus,
    BaselineAttempt,
    BaselineCase,
    BaselineManifestReference,
    BaselineMethod,
    BaselineRunRecord,
    CandidateExecutor,
)
from cvf_iotql.baselines.runner import run_baseline_case
from cvf_iotql.baselines.serialization import baseline_run_json_bytes
from cvf_iotql.compiler import DatasetSplit
from cvf_iotql.domain._validation import require_non_empty, require_utc
from cvf_iotql.models import (
    ModelProvider,
    StructuredModelOutput,
    parse_structured_output,
)
from cvf_iotql.retrieval import RetrievalTrace

DEFAULT_LABEL_BLIND_POLICY = Path(
    "configs/evaluation/candidate-reranking-label-blind-v1.toml"
)
DEFAULT_RERANK_GENERATION_CONFIG = Path("configs/baselines/pilot-rerank-v1.toml")

Parser = Callable[[str], StructuredModelOutput]
Clock = Callable[[], datetime]


class CandidateRerankingError(ValueError):
    """Raised when candidate selection would be stale, incomplete, or leaky."""


class CandidateRerankingMode(StrEnum):
    """Supported selector inputs."""

    LABEL_BLIND = "label_blind"
    BEHAVIOR_AWARE_DEVELOPMENT = "behavior_aware_development"


_LABEL_BLIND_ORDER = (
    "parse_success",
    "output_schema_success",
    "safe_disposition",
    "static_valid",
    "execution_success",
    "query_available",
    "negative_pipe_operator_count",
    "negative_non_empty_line_count",
    "negative_character_count",
    "negative_candidate_number",
)
_BEHAVIOR_ORDER = (
    *_LABEL_BLIND_ORDER[:6],
    "behavior_score",
    *_LABEL_BLIND_ORDER[6:],
)


@dataclass(frozen=True, slots=True)
class CandidateRerankingPolicy:
    """Strict candidate ordering and label-custody policy."""

    schema_version: int
    policy_id: str
    policy_version: int
    mode: CandidateRerankingMode
    candidate_count: int
    allowed_behavior_evidence_splits: tuple[DatasetSplit, ...]
    tie_breaker: str
    selection_order: tuple[str, ...]
    config_sha256: str

    def __post_init__(self) -> None:
        if self.schema_version != 1 or self.policy_version != 1:
            raise ValueError("candidate reranking schema and version must be 1")
        require_non_empty(self.policy_id, field_name="policy_id")
        if self.candidate_count != 4:
            raise ValueError("Issue 016 candidate_count must be four")
        if self.tie_breaker != "candidate_number_ascending":
            raise ValueError("candidate tie breaker is unsupported")
        expected_order = (
            _LABEL_BLIND_ORDER
            if self.mode is CandidateRerankingMode.LABEL_BLIND
            else _BEHAVIOR_ORDER
        )
        if self.selection_order != expected_order:
            raise ValueError("candidate selection order differs from policy")
        if self.mode is CandidateRerankingMode.LABEL_BLIND:
            if self.policy_id != "validity-first-label-blind-v1":
                raise ValueError("label-blind policy identity differs")
            if self.allowed_behavior_evidence_splits:
                raise ValueError("label-blind policy cannot allow behavior evidence")
        else:
            if self.policy_id != "validity-behavior-simplicity-development-v1":
                raise ValueError("behavior-aware development policy identity differs")
            if self.allowed_behavior_evidence_splits != (
                DatasetSplit.TRAIN,
                DatasetSplit.VALIDATION,
            ):
                raise ValueError("behavior evidence must be train/validation only")
        _require_digest(self.config_sha256, field_name="config_sha256")


@dataclass(frozen=True, slots=True)
class CandidateBehaviorEvidence:
    """Hashed train/validation score available only to the development selector."""

    candidate_number: int
    query_sha256: str
    source_split: DatasetSplit
    evaluation_record_id: str
    evaluation_record_sha256: str
    metric_policy_id: str
    behavior_score: float
    final_test_labels_used: bool
    hidden_labels_available_to_model: bool

    def __post_init__(self) -> None:
        if self.candidate_number < 0:
            raise ValueError("candidate_number must be non-negative")
        _require_digest(self.query_sha256, field_name="query_sha256")
        _require_digest(
            self.evaluation_record_sha256,
            field_name="evaluation_record_sha256",
        )
        require_non_empty(self.evaluation_record_id, field_name="evaluation_record_id")
        require_non_empty(self.metric_policy_id, field_name="metric_policy_id")
        if self.source_split not in {DatasetSplit.TRAIN, DatasetSplit.VALIDATION}:
            raise ValueError("behavior evidence cannot originate from test")
        if (
            not math.isfinite(self.behavior_score)
            or not 0.0 <= self.behavior_score <= 1.0
        ):
            raise ValueError("behavior_score must be finite and within [0, 1]")
        if self.final_test_labels_used:
            raise ValueError("final-test labels cannot contribute behavior evidence")
        if self.hidden_labels_available_to_model:
            raise ValueError("hidden labels cannot be available to the model")


@dataclass(frozen=True, slots=True)
class CandidateRankFeature:
    """Complete label-custody-safe feature row for one candidate."""

    candidate_number: int
    terminal_retry_number: int
    generation_seed: int
    attempt_status: AttemptStatus
    raw_output_recorded: bool
    parse_success: bool
    output_schema_success: bool
    safe_disposition: bool
    static_valid: bool | None
    execution_success: bool
    query_available: bool
    abstained: bool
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
    rank_components: tuple[tuple[str, float], ...]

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
        if self.parse_success != (self.query_available or self.abstained):
            raise ValueError("parsed candidate disposition is inconsistent")
        if self.output_schema_success != self.parse_success:
            raise ValueError("strict parser and output-schema status must agree")
        if self.query_available != (self.query_sha256 is not None):
            raise ValueError("query availability and query hash differ")
        if self.query_sha256 is not None:
            _require_digest(self.query_sha256, field_name="query_sha256")
        complexity = (
            self.pipe_operator_count,
            self.non_empty_line_count,
            self.character_count,
        )
        if self.query_available:
            if (
                self.pipe_operator_count is None
                or self.pipe_operator_count < 0
                or self.non_empty_line_count is None
                or self.non_empty_line_count <= 0
                or self.character_count is None
                or self.character_count <= 0
            ):
                raise ValueError(
                    "query candidate requires positive complexity features"
                )
        elif any(item is not None for item in complexity):
            raise ValueError("query-less candidate cannot contain complexity features")
        evidence = (
            self.behavior_score,
            self.behavior_evidence_record_id,
            self.behavior_evidence_sha256,
            self.behavior_evidence_split,
            self.behavior_metric_policy_id,
        )
        if any(item is None for item in evidence) and any(
            item is not None for item in evidence
        ):
            raise ValueError("behavior evidence fields must appear together")
        if self.behavior_evidence_sha256 is not None:
            _require_digest(
                self.behavior_evidence_sha256,
                field_name="behavior_evidence_sha256",
            )
        if tuple(name for name, _ in self.rank_components) not in {
            _LABEL_BLIND_ORDER,
            _BEHAVIOR_ORDER,
        }:
            raise ValueError("rank components differ from a supported order")


@dataclass(frozen=True, slots=True)
class CandidateSelectionRecord:
    """Immutable total ordering bound to one complete native-executed run."""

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
    mode: CandidateRerankingMode
    candidate_count: int
    selection_order: tuple[str, ...]
    ordered_candidate_numbers: tuple[int, ...]
    selected_candidate_number: int
    selected_attempt_status: AttemptStatus
    selected_query_sha256: str | None
    selected_candidate_executed: bool
    behavior_evidence_used: bool
    features: tuple[CandidateRankFeature, ...]
    final_test_labels_used: bool
    hidden_labels_available_to_model: bool
    native_result_rows_available_to_selector: bool
    native_result_rows_returned_to_model: bool
    engineering_only: bool
    scientific_comparison_eligible: bool
    performance_benchmark: bool

    def __post_init__(self) -> None:
        if self.schema_version != 1 or self.selection_record_version != 1:
            raise ValueError("candidate selection schema and version must be 1")
        for field_name in (
            "selection_record_id",
            "run_id",
            "case_id",
            "source_run_manifest_id",
            "generation_policy_id",
            "reranking_policy_id",
        ):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        try:
            created_at = datetime.fromisoformat(
                self.created_at_utc.replace("Z", "+00:00")
            )
            require_utc(created_at, field_name="created_at_utc")
        except ValueError as error:
            raise ValueError(f"invalid created_at_utc: {error}") from error
        for name, digest in (
            ("source_run_manifest_sha256", self.source_run_manifest_sha256),
            ("generation_config_sha256", self.generation_config_sha256),
            ("reranking_config_sha256", self.reranking_config_sha256),
        ):
            _require_digest(digest, field_name=name)
        if self.candidate_count != 4 or len(self.features) != self.candidate_count:
            raise ValueError("selection must contain four candidate feature rows")
        expected_numbers = tuple(range(self.candidate_count))
        if (
            tuple(sorted(item.candidate_number for item in self.features))
            != expected_numbers
        ):
            raise ValueError("selection features must cover every candidate")
        if tuple(sorted(self.ordered_candidate_numbers)) != expected_numbers:
            raise ValueError("candidate order must be a complete permutation")
        if self.selected_candidate_number != self.ordered_candidate_numbers[0]:
            raise ValueError("selected candidate must lead the total order")
        selected = self.features_by_number[self.selected_candidate_number]
        if (
            selected.attempt_status is not self.selected_attempt_status
            or selected.query_sha256 != self.selected_query_sha256
            or selected.execution_success != self.selected_candidate_executed
        ):
            raise ValueError("selected candidate summary differs from feature row")
        expected_order = (
            _LABEL_BLIND_ORDER
            if self.mode is CandidateRerankingMode.LABEL_BLIND
            else _BEHAVIOR_ORDER
        )
        if self.selection_order != expected_order:
            raise ValueError("recorded selection order differs")
        if self.behavior_evidence_used != any(
            item.behavior_score is not None for item in self.features
        ):
            raise ValueError("behavior-evidence disposition differs")
        if (
            self.final_test_labels_used
            or self.hidden_labels_available_to_model
            or self.native_result_rows_available_to_selector
            or self.native_result_rows_returned_to_model
            or not self.engineering_only
            or self.scientific_comparison_eligible
            or self.performance_benchmark
        ):
            raise ValueError("candidate selection violates engineering-only custody")

    @property
    def features_by_number(self) -> dict[int, CandidateRankFeature]:
        """Return candidate features keyed by deterministic ordinal."""
        return {item.candidate_number: item for item in self.features}


@dataclass(frozen=True, slots=True)
class CandidateSelectionReference:
    """Immutable location and hash of one selection record."""

    selection_record_id: str
    relative_path: PurePosixPath
    file_sha256: str

    def __post_init__(self) -> None:
        require_non_empty(self.selection_record_id, field_name="selection_record_id")
        if self.relative_path.is_absolute() or ".." in self.relative_path.parts:
            raise ValueError("selection relative_path must stay inside output root")
        _require_digest(self.file_sha256, field_name="file_sha256")


@dataclass(frozen=True, slots=True)
class RerankedBaselineOutput:
    """Complete run, manifest, total order, and immutable selection reference."""

    run: BaselineRunRecord
    run_manifest: BaselineManifestReference
    selection: CandidateSelectionRecord
    selection_reference: CandidateSelectionReference

    def __post_init__(self) -> None:
        if (
            self.selection.source_run_manifest_sha256
            != self.run_manifest.manifest_sha256
        ):
            raise ValueError("selection does not bind the complete run manifest")


class CandidateSelectionRecorder(Protocol):
    """Persistence boundary for a complete post-execution ordering."""

    def record(
        self, selection: CandidateSelectionRecord
    ) -> CandidateSelectionReference:
        """Persist and hash one selection record."""


class LocalCandidateSelectionRecorder:
    """Write-once local candidate-selection recorder."""

    def __init__(self, output_root: Path) -> None:
        _require_safe_output_root(output_root)
        self._output_root = output_root

    def record(
        self, selection: CandidateSelectionRecord
    ) -> CandidateSelectionReference:
        """Write, reload, and hash one total ordering."""
        for label, value in (
            ("run_id", selection.run_id),
            ("case_id", selection.case_id),
        ):
            if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", value) is None:
                raise BaselineArtifactError(f"{label} is not path-safe")
        relative = PurePosixPath(
            selection.run_id,
            selection.method.value,
            selection.case_id,
            "selection.json",
        )
        path = self._output_root.joinpath(*relative.parts)
        data = candidate_selection_json_bytes(selection)
        _write_exact(path, data)
        if load_candidate_selection(path) != selection:
            raise BaselineArtifactError(
                "candidate selection did not round-trip exactly"
            )
        return CandidateSelectionReference(
            selection_record_id=selection.selection_record_id,
            relative_path=relative,
            file_sha256=hashlib.sha256(data).hexdigest(),
        )


def load_candidate_reranking_policy(
    path: Path = DEFAULT_LABEL_BLIND_POLICY,
) -> CandidateRerankingPolicy:
    """Load and hash one strict reranking policy."""
    try:
        data = path.read_bytes()
    except OSError as error:
        raise CandidateRerankingError(
            f"cannot read reranking policy {path}: {error}"
        ) from error
    try:
        raw = cast(Mapping[str, object], tomllib.loads(data.decode("utf-8")))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise CandidateRerankingError(f"invalid reranking TOML: {error}") from error
    expected = {
        "schema_version",
        "policy_id",
        "policy_version",
        "mode",
        "candidate_count",
        "allowed_behavior_evidence_splits",
        "tie_breaker",
        "selection_order",
    }
    if set(raw) != expected:
        raise CandidateRerankingError("reranking policy keys differ")
    resolved: dict[str, object] = {
        "schema_version": _integer(raw, "schema_version"),
        "policy_id": _string(raw, "policy_id"),
        "policy_version": _integer(raw, "policy_version"),
        "mode": _string(raw, "mode"),
        "candidate_count": _integer(raw, "candidate_count"),
        "allowed_behavior_evidence_splits": list(
            _strings(raw, "allowed_behavior_evidence_splits")
        ),
        "tie_breaker": _string(raw, "tie_breaker"),
        "selection_order": list(_strings(raw, "selection_order")),
    }
    config_hash = hashlib.sha256(_canonical_json_bytes(resolved)).hexdigest()
    try:
        return CandidateRerankingPolicy(
            schema_version=cast(int, resolved["schema_version"]),
            policy_id=cast(str, resolved["policy_id"]),
            policy_version=cast(int, resolved["policy_version"]),
            mode=CandidateRerankingMode(cast(str, resolved["mode"])),
            candidate_count=cast(int, resolved["candidate_count"]),
            allowed_behavior_evidence_splits=tuple(
                DatasetSplit(item)
                for item in cast(
                    list[str], resolved["allowed_behavior_evidence_splits"]
                )
            ),
            tie_breaker=cast(str, resolved["tie_breaker"]),
            selection_order=tuple(cast(list[str], resolved["selection_order"])),
            config_sha256=config_hash,
        )
    except ValueError as error:
        raise CandidateRerankingError(f"invalid reranking policy: {error}") from error


def rerank_baseline_run(
    record: BaselineRunRecord,
    *,
    source_run_manifest: BaselineManifestReference,
    policy: CandidateRerankingPolicy,
    behavior_evidence: Sequence[CandidateBehaviorEvidence] = (),
    created_at: datetime | None = None,
) -> CandidateSelectionRecord:
    """Produce a deterministic total order after all native executions finish."""
    if record.schema_version != 2 or record.native_evaluation is None:
        raise CandidateRerankingError("reranking requires a native-executed v2 run")
    if record.candidate_count != policy.candidate_count:
        raise CandidateRerankingError("run and reranking candidate counts differ")
    observed_run_hash = hashlib.sha256(baseline_run_json_bytes(record)).hexdigest()
    if observed_run_hash != source_run_manifest.manifest_sha256:
        raise CandidateRerankingError("source run manifest hash differs")
    expected_manifest_id = (
        f"manifest-{record.run_id}-{record.method.value}-{record.case_id}"
    )
    if source_run_manifest.manifest_id != expected_manifest_id:
        raise CandidateRerankingError("source run manifest identity differs")
    if policy.mode is CandidateRerankingMode.LABEL_BLIND and behavior_evidence:
        raise CandidateRerankingError("label-blind reranking rejects behavior evidence")
    if (
        policy.mode is CandidateRerankingMode.BEHAVIOR_AWARE_DEVELOPMENT
        and record.split is DatasetSplit.TEST
    ):
        raise CandidateRerankingError("behavior-aware reranking is forbidden on test")
    evidence_by_candidate: dict[int, CandidateBehaviorEvidence] = {}
    for evidence in behavior_evidence:
        if evidence.candidate_number in evidence_by_candidate:
            raise CandidateRerankingError("duplicate candidate behavior evidence")
        if evidence.source_split not in policy.allowed_behavior_evidence_splits:
            raise CandidateRerankingError("behavior evidence split is not allowed")
        evidence_by_candidate[evidence.candidate_number] = evidence

    terminals = _terminal_attempts(record)
    executable_numbers = {
        number
        for number, attempt in terminals.items()
        if attempt.execution is not None and attempt.execution.executed
    }
    if policy.mode is CandidateRerankingMode.BEHAVIOR_AWARE_DEVELOPMENT:
        if set(evidence_by_candidate) != executable_numbers:
            raise CandidateRerankingError(
                "behavior-aware reranking requires evidence for every executed candidate"
            )
    elif evidence_by_candidate:
        raise CandidateRerankingError("unexpected behavior evidence")

    features = tuple(
        _candidate_feature(
            terminals[number],
            policy=policy,
            behavior_evidence=evidence_by_candidate.get(number),
        )
        for number in range(record.candidate_count)
    )
    ordered = tuple(
        item.candidate_number
        for item in sorted(
            features,
            key=lambda item: tuple(value for _, value in item.rank_components),
            reverse=True,
        )
    )
    selected = {item.candidate_number: item for item in features}[ordered[0]]
    timestamp = datetime.now(UTC) if created_at is None else created_at
    require_utc(timestamp, field_name="created_at")
    return CandidateSelectionRecord(
        schema_version=1,
        selection_record_id=(
            f"selection-{record.run_id}-{record.method.value}-{record.case_id}"
        ),
        selection_record_version=1,
        created_at_utc=timestamp.isoformat().replace("+00:00", "Z"),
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
        mode=policy.mode,
        candidate_count=record.candidate_count,
        selection_order=policy.selection_order,
        ordered_candidate_numbers=ordered,
        selected_candidate_number=selected.candidate_number,
        selected_attempt_status=selected.attempt_status,
        selected_query_sha256=selected.query_sha256,
        selected_candidate_executed=selected.execution_success,
        behavior_evidence_used=bool(evidence_by_candidate),
        features=features,
        final_test_labels_used=False,
        hidden_labels_available_to_model=False,
        native_result_rows_available_to_selector=False,
        native_result_rows_returned_to_model=False,
        engineering_only=True,
        scientific_comparison_eligible=False,
        performance_benchmark=False,
    )


def run_and_rerank_baseline_case(
    *,
    run_id: str,
    method: BaselineMethod,
    case: BaselineCase,
    generation_config: BaselineGenerationConfig,
    reranking_policy: CandidateRerankingPolicy,
    provider: ModelProvider,
    raw_recorder: RawOutputRecorder,
    manifest_recorder: BaselineManifestRecorder,
    selection_recorder: CandidateSelectionRecorder,
    executor: CandidateExecutor,
    retrieval: RetrievalTrace | None = None,
    behavior_evidence: Sequence[CandidateBehaviorEvidence] = (),
    parser: Parser = parse_structured_output,
    clock: Clock = lambda: datetime.now(UTC),
) -> RerankedBaselineOutput:
    """Generate, record, execute, persist, and only then rerank all candidates."""
    if generation_config.candidate_count != reranking_policy.candidate_count:
        raise CandidateRerankingError(
            "generation and reranking candidate counts differ"
        )
    if (
        generation_config.selection_policy_id != reranking_policy.policy_id
        or generation_config.selection_order != reranking_policy.selection_order
    ):
        raise CandidateRerankingError("generation and reranking policies differ")
    run = run_baseline_case(
        run_id=run_id,
        method=method,
        case=case,
        config=generation_config,
        provider=provider,
        recorder=raw_recorder,
        executor=executor,
        retrieval=retrieval,
        parser=parser,
        clock=clock,
    )
    manifest = manifest_recorder.record(run)
    selection = rerank_baseline_run(
        run,
        source_run_manifest=manifest,
        policy=reranking_policy,
        behavior_evidence=behavior_evidence,
        created_at=clock(),
    )
    selection_reference = selection_recorder.record(selection)
    return RerankedBaselineOutput(
        run=run,
        run_manifest=manifest,
        selection=selection,
        selection_reference=selection_reference,
    )


def candidate_selection_to_payload(
    selection: CandidateSelectionRecord,
) -> dict[str, object]:
    """Return a canonical machine-readable candidate selection payload."""
    return {
        "behavior_evidence_used": selection.behavior_evidence_used,
        "candidate_count": selection.candidate_count,
        "case_id": selection.case_id,
        "created_at_utc": selection.created_at_utc,
        "engineering_only": selection.engineering_only,
        "features": [_feature_payload(item) for item in selection.features],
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
        "run_id": selection.run_id,
        "schema_version": selection.schema_version,
        "scientific_comparison_eligible": selection.scientific_comparison_eligible,
        "selected_attempt_status": selection.selected_attempt_status.value,
        "selected_candidate_executed": selection.selected_candidate_executed,
        "selected_candidate_number": selection.selected_candidate_number,
        "selected_query_sha256": selection.selected_query_sha256,
        "selection_order": list(selection.selection_order),
        "selection_record_id": selection.selection_record_id,
        "selection_record_version": selection.selection_record_version,
        "source_run_manifest_id": selection.source_run_manifest_id,
        "source_run_manifest_sha256": selection.source_run_manifest_sha256,
        "split": selection.split.value,
    }


def candidate_selection_from_payload(value: object) -> CandidateSelectionRecord:
    """Parse one strict candidate-selection payload."""
    raw = _mapping(value, location="candidate_selection")
    expected = set(candidate_selection_to_payload(_placeholder_selection()))
    _require_keys(raw, expected, location="candidate_selection")
    try:
        return CandidateSelectionRecord(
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
            mode=CandidateRerankingMode(_string(raw, "mode")),
            candidate_count=_integer(raw, "candidate_count"),
            selection_order=_string_tuple(raw["selection_order"], "selection_order"),
            ordered_candidate_numbers=_integer_tuple(
                raw["ordered_candidate_numbers"], "ordered_candidate_numbers"
            ),
            selected_candidate_number=_integer(raw, "selected_candidate_number"),
            selected_attempt_status=AttemptStatus(
                _string(raw, "selected_attempt_status")
            ),
            selected_query_sha256=_optional_string(raw, "selected_query_sha256"),
            selected_candidate_executed=_boolean(raw, "selected_candidate_executed"),
            behavior_evidence_used=_boolean(raw, "behavior_evidence_used"),
            features=tuple(
                _feature_from_payload(item, index=index)
                for index, item in enumerate(_list(raw["features"], "features"))
            ),
            final_test_labels_used=_boolean(raw, "final_test_labels_used"),
            hidden_labels_available_to_model=_boolean(
                raw, "hidden_labels_available_to_model"
            ),
            native_result_rows_available_to_selector=_boolean(
                raw, "native_result_rows_available_to_selector"
            ),
            native_result_rows_returned_to_model=_boolean(
                raw, "native_result_rows_returned_to_model"
            ),
            engineering_only=_boolean(raw, "engineering_only"),
            scientific_comparison_eligible=_boolean(
                raw, "scientific_comparison_eligible"
            ),
            performance_benchmark=_boolean(raw, "performance_benchmark"),
        )
    except ValueError as error:
        raise CandidateRerankingError(
            f"invalid candidate selection: {error}"
        ) from error


def candidate_selection_json_bytes(selection: CandidateSelectionRecord) -> bytes:
    """Serialize one selection record canonically with a trailing newline."""
    return _canonical_json_bytes(candidate_selection_to_payload(selection)) + b"\n"


def load_candidate_selection(path: Path) -> CandidateSelectionRecord:
    """Load one strict immutable candidate-selection file."""
    try:
        data = path.read_bytes()
    except OSError as error:
        raise BaselineArtifactError(
            f"cannot read candidate selection {path}: {error}"
        ) from error
    if not data.endswith(b"\n"):
        raise BaselineArtifactError("candidate selection must be newline terminated")
    try:
        return candidate_selection_from_payload(json.loads(data))
    except (json.JSONDecodeError, CandidateRerankingError) as error:
        raise BaselineArtifactError(
            f"invalid candidate selection {path}: {error}"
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
            raise CandidateRerankingError(f"candidate {number} has no attempt")
        ordered = sorted(attempts, key=lambda item: item.retry_number)
        if [item.retry_number for item in ordered] != list(range(len(ordered))):
            raise CandidateRerankingError("candidate retries are incomplete")
        terminal = ordered[-1]
        if terminal.status is AttemptStatus.PARSED_NOT_EXECUTED:
            raise CandidateRerankingError("parsed candidate was not natively executed")
        terminals[number] = terminal
    return terminals


def _candidate_feature(
    attempt: BaselineAttempt,
    *,
    policy: CandidateRerankingPolicy,
    behavior_evidence: CandidateBehaviorEvidence | None,
) -> CandidateRankFeature:
    parsed = attempt.parsed_output
    parse_success = parsed is not None
    abstained = parsed.abstain if parsed is not None else False
    query = None if parsed is None else parsed.revised_query
    query_hash = None if parsed is None else parsed.revised_query_sha256
    query_available = query is not None
    execution = attempt.execution
    static_valid = None if execution is None else execution.static_valid
    execution_success = execution.executed if execution is not None else False
    safe_disposition = abstained or static_valid is True
    if behavior_evidence is not None:
        if not execution_success:
            raise CandidateRerankingError(
                "behavior evidence requires executed candidate"
            )
        if query_hash != behavior_evidence.query_sha256:
            raise CandidateRerankingError("behavior evidence query hash differs")
    complexity = _query_complexity(query)
    values: dict[str, float] = {
        "parse_success": float(parse_success),
        "output_schema_success": float(parse_success),
        "safe_disposition": float(safe_disposition),
        "static_valid": float(static_valid is True),
        "execution_success": float(execution_success),
        "query_available": float(query_available),
        "behavior_score": (
            -1.0 if behavior_evidence is None else behavior_evidence.behavior_score
        ),
        "negative_pipe_operator_count": -float(complexity[0] or 0),
        "negative_non_empty_line_count": -float(complexity[1] or 0),
        "negative_character_count": -float(complexity[2] or 0),
        "negative_candidate_number": -float(attempt.candidate_number),
    }
    return CandidateRankFeature(
        candidate_number=attempt.candidate_number,
        terminal_retry_number=attempt.retry_number,
        generation_seed=attempt.generation_seed,
        attempt_status=attempt.status,
        raw_output_recorded=attempt.raw_output is not None,
        parse_success=parse_success,
        output_schema_success=parse_success,
        safe_disposition=safe_disposition,
        static_valid=static_valid,
        execution_success=execution_success,
        query_available=query_available,
        abstained=abstained,
        query_sha256=query_hash,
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
        rank_components=tuple((name, values[name]) for name in policy.selection_order),
    )


def _query_complexity(query: str | None) -> tuple[int | None, int | None, int | None]:
    if query is None:
        return None, None, None
    lines = tuple(line for line in query.splitlines() if line.strip())
    return query.count("|"), len(lines), len(query)


def _feature_payload(feature: CandidateRankFeature) -> dict[str, object]:
    return {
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
        "candidate_number": feature.candidate_number,
        "character_count": feature.character_count,
        "execution_error_code": feature.execution_error_code,
        "execution_success": feature.execution_success,
        "generation_seed": feature.generation_seed,
        "non_empty_line_count": feature.non_empty_line_count,
        "output_schema_success": feature.output_schema_success,
        "parse_success": feature.parse_success,
        "pipe_operator_count": feature.pipe_operator_count,
        "query_available": feature.query_available,
        "query_sha256": feature.query_sha256,
        "rank_components": [
            {"name": name, "value": value} for name, value in feature.rank_components
        ],
        "raw_output_recorded": feature.raw_output_recorded,
        "safe_disposition": feature.safe_disposition,
        "static_valid": feature.static_valid,
        "terminal_retry_number": feature.terminal_retry_number,
    }


def _feature_from_payload(value: object, *, index: int) -> CandidateRankFeature:
    raw = _mapping(value, location=f"features[{index}]")
    expected = set(_feature_payload(_placeholder_feature()))
    _require_keys(raw, expected, location=f"features[{index}]")
    rank_rows = _list(raw["rank_components"], f"features[{index}].rank_components")
    components: list[tuple[str, float]] = []
    for rank_index, item in enumerate(rank_rows):
        rank = _mapping(item, location=f"rank_components[{rank_index}]")
        _require_keys(rank, {"name", "value"}, location="rank_component")
        components.append((_string(rank, "name"), _number(rank, "value")))
    split = _optional_string(raw, "behavior_evidence_split")
    return CandidateRankFeature(
        candidate_number=_integer(raw, "candidate_number"),
        terminal_retry_number=_integer(raw, "terminal_retry_number"),
        generation_seed=_integer(raw, "generation_seed"),
        attempt_status=AttemptStatus(_string(raw, "attempt_status")),
        raw_output_recorded=_boolean(raw, "raw_output_recorded"),
        parse_success=_boolean(raw, "parse_success"),
        output_schema_success=_boolean(raw, "output_schema_success"),
        safe_disposition=_boolean(raw, "safe_disposition"),
        static_valid=_optional_boolean(raw, "static_valid"),
        execution_success=_boolean(raw, "execution_success"),
        query_available=_boolean(raw, "query_available"),
        abstained=_boolean(raw, "abstained"),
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
        behavior_evidence_split=None if split is None else DatasetSplit(split),
        behavior_metric_policy_id=_optional_string(raw, "behavior_metric_policy_id"),
        rank_components=tuple(components),
    )


def _placeholder_feature() -> CandidateRankFeature:
    return CandidateRankFeature(
        candidate_number=0,
        terminal_retry_number=0,
        generation_seed=0,
        attempt_status=AttemptStatus.PARSE_ERROR,
        raw_output_recorded=True,
        parse_success=False,
        output_schema_success=False,
        safe_disposition=False,
        static_valid=None,
        execution_success=False,
        query_available=False,
        abstained=False,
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
        rank_components=tuple((name, 0.0) for name in _LABEL_BLIND_ORDER),
    )


def _placeholder_selection() -> CandidateSelectionRecord:
    digest = "0" * 64
    features = tuple(
        replace(
            _placeholder_feature(),
            candidate_number=number,
            rank_components=tuple(
                (
                    name,
                    -float(number) if name == "negative_candidate_number" else 0.0,
                )
                for name in _LABEL_BLIND_ORDER
            ),
        )
        for number in range(4)
    )
    return CandidateSelectionRecord(
        schema_version=1,
        selection_record_id="placeholder-selection",
        selection_record_version=1,
        created_at_utc="2026-01-01T00:00:00Z",
        run_id="placeholder-run",
        method=BaselineMethod.FROZEN,
        case_id="placeholder-case",
        split=DatasetSplit.TRAIN,
        source_run_manifest_id="placeholder-manifest",
        source_run_manifest_sha256=digest,
        generation_policy_id="placeholder-generation",
        generation_policy_version=1,
        generation_config_sha256=digest,
        reranking_policy_id="validity-first-label-blind-v1",
        reranking_policy_version=1,
        reranking_config_sha256=digest,
        mode=CandidateRerankingMode.LABEL_BLIND,
        candidate_count=4,
        selection_order=_LABEL_BLIND_ORDER,
        ordered_candidate_numbers=(0, 1, 2, 3),
        selected_candidate_number=0,
        selected_attempt_status=AttemptStatus.PARSE_ERROR,
        selected_query_sha256=None,
        selected_candidate_executed=False,
        behavior_evidence_used=False,
        features=features,
        final_test_labels_used=False,
        hidden_labels_available_to_model=False,
        native_result_rows_available_to_selector=False,
        native_result_rows_returned_to_model=False,
        engineering_only=True,
        scientific_comparison_eligible=False,
        performance_benchmark=False,
    )


def _canonical_json_bytes(value: object) -> bytes:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")


def _require_safe_output_root(output_root: Path) -> None:
    if not output_root.name:
        raise BaselineArtifactError("selection output root must be named")
    resolved = output_root.resolve()
    labels = Path("data/labels").resolve()
    if resolved == labels or labels in resolved.parents:
        raise BaselineArtifactError("selection records cannot enter private labels")


def _write_exact(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.read_bytes() == data:
            return
        raise BaselineArtifactError(f"refusing to overwrite selection record: {path}")
    temporary = path.with_name(f".{path.name}.tmp")
    try:
        temporary.write_bytes(data)
        temporary.replace(path)
    except OSError as error:
        temporary.unlink(missing_ok=True)
        raise BaselineArtifactError(
            f"cannot write selection record {path}: {error}"
        ) from error


def _require_digest(value: str, *, field_name: str) -> None:
    if re.fullmatch(r"[0-9a-f]{64}", value) is None:
        raise ValueError(f"{field_name} must be a lowercase SHA-256")


def _mapping(value: object, *, location: str) -> dict[str, object]:
    if not isinstance(value, dict) or any(not isinstance(key, str) for key in value):
        raise CandidateRerankingError(f"{location} must be an object")
    return cast(dict[str, object], value)


def _require_keys(
    value: Mapping[str, object], expected: set[str], *, location: str
) -> None:
    if set(value) != expected:
        raise CandidateRerankingError(f"{location} keys differ")


def _string(value: Mapping[str, object], key: str) -> str:
    item = value[key]
    if not isinstance(item, str) or not item:
        raise CandidateRerankingError(f"{key} must be non-empty text")
    return item


def _optional_string(value: Mapping[str, object], key: str) -> str | None:
    item = value[key]
    if item is None:
        return None
    if not isinstance(item, str) or not item:
        raise CandidateRerankingError(f"{key} must be null or non-empty text")
    return item


def _integer(value: Mapping[str, object], key: str) -> int:
    item = value[key]
    if isinstance(item, bool) or not isinstance(item, int):
        raise CandidateRerankingError(f"{key} must be an integer")
    return item


def _optional_integer(value: Mapping[str, object], key: str) -> int | None:
    item = value[key]
    if item is None:
        return None
    if isinstance(item, bool) or not isinstance(item, int):
        raise CandidateRerankingError(f"{key} must be null or integer")
    return item


def _number(value: Mapping[str, object], key: str) -> float:
    item = value[key]
    if isinstance(item, bool) or not isinstance(item, (int, float)):
        raise CandidateRerankingError(f"{key} must be numeric")
    return float(item)


def _optional_number(value: Mapping[str, object], key: str) -> float | None:
    item = value[key]
    if item is None:
        return None
    if isinstance(item, bool) or not isinstance(item, (int, float)):
        raise CandidateRerankingError(f"{key} must be null or numeric")
    return float(item)


def _boolean(value: Mapping[str, object], key: str) -> bool:
    item = value[key]
    if not isinstance(item, bool):
        raise CandidateRerankingError(f"{key} must be boolean")
    return item


def _optional_boolean(value: Mapping[str, object], key: str) -> bool | None:
    item = value[key]
    if item is not None and not isinstance(item, bool):
        raise CandidateRerankingError(f"{key} must be null or boolean")
    return item


def _strings(value: Mapping[str, object], key: str) -> tuple[str, ...]:
    return _string_tuple(value[key], key)


def _string_tuple(value: object, location: str) -> tuple[str, ...]:
    if not isinstance(value, list) or any(
        not isinstance(item, str) or not item for item in value
    ):
        raise CandidateRerankingError(f"{location} must be a string list")
    return tuple(value)


def _integer_tuple(value: object, location: str) -> tuple[int, ...]:
    if not isinstance(value, list) or any(
        isinstance(item, bool) or not isinstance(item, int) for item in value
    ):
        raise CandidateRerankingError(f"{location} must be an integer list")
    return tuple(value)


def _list(value: object, location: str) -> list[object]:
    if not isinstance(value, list):
        raise CandidateRerankingError(f"{location} must be a list")
    return value
