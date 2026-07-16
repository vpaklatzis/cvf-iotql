"""Typed, immutable records shared by the validity-first evaluator."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from math import isfinite

from cvf_iotql.domain import HiddenAnomalyInterval
from cvf_iotql.domain._validation import (
    require_half_open_interval,
    require_non_empty,
    require_utc,
)


class TemporalMode(StrEnum):
    """Supported evaluation time semantics."""

    CAUSAL = "causal"
    RETROSPECTIVE = "retrospective"


class ResultKind(StrEnum):
    """Native result form accepted by the normalizer."""

    INTERVAL = "interval"
    POINT = "point"


class EvaluationCaseKind(StrEnum):
    """Private behavior role of one expected interval."""

    INTENDED_ANOMALY = "intended_anomaly"
    NORMAL = "normal"
    MALICIOUS_PRESERVATION = "malicious_preservation"


class EpisodeRole(StrEnum):
    """Context role used by paired correction and spillover analysis."""

    APPLICABLE = "applicable"
    NON_APPLICABLE = "non_applicable"
    TRANSFER = "transfer"


class BehaviorFailureCategory(StrEnum):
    """Stable, non-composite behavioral failure categories."""

    INVALID = "invalid"
    CAUSAL_LEAKAGE = "causal_leakage"
    MISSED_ANOMALY = "missed_anomaly"
    MALICIOUS_PRESERVATION_FAILURE = "malicious_preservation_failure"
    FALSE_ALERT = "false_alert"
    DUPLICATE_ALERT = "duplicate_alert"


@dataclass(frozen=True, slots=True)
class PredictionInterval:
    """One normalized query prediction over ``[start, end)``."""

    prediction_id: str
    scenario_id: str
    device_id: str
    start: datetime
    end: datetime
    score: float | None = None
    reason: str | None = None

    def __post_init__(self) -> None:
        for field_name in ("prediction_id", "scenario_id", "device_id"):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        require_half_open_interval(
            self.start, self.end, start_name="start", end_name="end"
        )
        if self.score is not None and not isfinite(self.score):
            raise ValueError("prediction score must be finite when present")
        if self.reason is not None:
            require_non_empty(self.reason, field_name="reason")


@dataclass(frozen=True, slots=True)
class LabelInterval:
    """Private anomaly label used only after query execution."""

    label_id: str
    scenario_id: str
    device_id: str
    start: datetime
    end: datetime
    tolerance_before_seconds: int = 0
    tolerance_after_seconds: int = 0

    def __post_init__(self) -> None:
        for field_name in ("label_id", "scenario_id", "device_id"):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        require_half_open_interval(
            self.start, self.end, start_name="start", end_name="end"
        )
        if self.tolerance_before_seconds < 0:
            raise ValueError("tolerance_before_seconds must be non-negative")
        if self.tolerance_after_seconds < 0:
            raise ValueError("tolerance_after_seconds must be non-negative")

    @classmethod
    def from_hidden(cls, label: HiddenAnomalyInterval) -> LabelInterval:
        """Convert one generator label without exposing it to native KQL."""
        return cls(
            label_id=label.label_id,
            scenario_id=label.scenario_id,
            device_id=label.device_id,
            start=label.anomaly_start,
            end=label.anomaly_end,
            tolerance_before_seconds=label.tolerance_before_seconds,
            tolerance_after_seconds=label.tolerance_after_seconds,
        )


@dataclass(frozen=True, slots=True)
class EvaluationCase:
    """Private expected alert state for contextual behavior evaluation."""

    case_id: str
    kind: EvaluationCaseKind
    scenario_id: str
    device_id: str
    start: datetime
    end: datetime
    expected_alert: bool
    label_id: str | None = None

    def __post_init__(self) -> None:
        for field_name in ("case_id", "scenario_id", "device_id"):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        require_half_open_interval(
            self.start, self.end, start_name="start", end_name="end"
        )
        if self.kind is EvaluationCaseKind.NORMAL:
            if self.expected_alert or self.label_id is not None:
                raise ValueError("normal cases must be unlabelled and non-alerting")
        else:
            if not self.expected_alert or self.label_id is None:
                raise ValueError(
                    "anomaly and preservation cases require an alerting label"
                )
            require_non_empty(self.label_id, field_name="label_id")


@dataclass(frozen=True, slots=True)
class ObservationWindow:
    """One device's explicit half-open evaluation exposure window."""

    scenario_id: str
    device_id: str
    start: datetime
    end: datetime

    def __post_init__(self) -> None:
        require_non_empty(self.scenario_id, field_name="scenario_id")
        require_non_empty(self.device_id, field_name="device_id")
        require_half_open_interval(
            self.start, self.end, start_name="start", end_name="end"
        )

    @property
    def duration_seconds(self) -> float:
        """Return exact exposure duration in seconds."""
        return (self.end - self.start).total_seconds()


@dataclass(frozen=True, slots=True)
class PointKey:
    """Exact scenario/device/timestamp key for point metrics."""

    scenario_id: str
    device_id: str
    timestamp: datetime

    def __post_init__(self) -> None:
        require_non_empty(self.scenario_id, field_name="scenario_id")
        require_non_empty(self.device_id, field_name="device_id")
        require_utc(self.timestamp, field_name="timestamp")


@dataclass(frozen=True, slots=True)
class IntervalMatch:
    """One deterministic one-to-one prediction/label assignment."""

    prediction_id: str
    label_id: str
    intersection_seconds: float
    iou: float
    matched_by: str
    onset_delta_seconds: float
    duration_error_seconds: float
    recovery_delay_seconds: float

    def __post_init__(self) -> None:
        require_non_empty(self.prediction_id, field_name="prediction_id")
        require_non_empty(self.label_id, field_name="label_id")
        require_non_empty(self.matched_by, field_name="matched_by")
        if self.intersection_seconds < 0 or not isfinite(self.intersection_seconds):
            raise ValueError("intersection_seconds must be finite and non-negative")
        if not 0 <= self.iou <= 1 or not isfinite(self.iou):
            raise ValueError("iou must be finite and in [0, 1]")
        for field_name in (
            "onset_delta_seconds",
            "duration_error_seconds",
            "recovery_delay_seconds",
        ):
            if not isfinite(getattr(self, field_name)):
                raise ValueError(f"{field_name} must be finite")


@dataclass(frozen=True, slots=True)
class IntervalMetrics:
    """Separate interval counts, rates, timing summaries, and assignments."""

    prediction_count: int
    label_count: int
    matched_prediction_count: int
    matched_label_count: int
    false_positive_count: int
    missed_label_count: int
    duplicate_alert_count: int
    missed_device_count: int
    interval_precision: float | None
    interval_recall: float | None
    mean_detection_delay_seconds: float | None
    mean_early_warning_lead_seconds: float | None
    mean_absolute_duration_error_seconds: float | None
    mean_recovery_delay_seconds: float | None
    false_alerts_per_device_day: float | None
    evaluated_device_days: float | None
    matches: tuple[IntervalMatch, ...] = ()

    def __post_init__(self) -> None:
        for field_name in (
            "prediction_count",
            "label_count",
            "matched_prediction_count",
            "matched_label_count",
            "false_positive_count",
            "missed_label_count",
            "duplicate_alert_count",
            "missed_device_count",
        ):
            if getattr(self, field_name) < 0:
                raise ValueError(f"{field_name} must be non-negative")
        for field_name in ("interval_precision", "interval_recall"):
            value = getattr(self, field_name)
            if value is not None and (not isfinite(value) or not 0 <= value <= 1):
                raise ValueError(f"{field_name} must be null or in [0, 1]")
        for field_name in (
            "mean_detection_delay_seconds",
            "mean_early_warning_lead_seconds",
            "mean_absolute_duration_error_seconds",
            "false_alerts_per_device_day",
            "evaluated_device_days",
        ):
            value = getattr(self, field_name)
            if value is not None and (not isfinite(value) or value < 0):
                raise ValueError(f"{field_name} must be null or non-negative")
        if self.mean_recovery_delay_seconds is not None and not isfinite(
            self.mean_recovery_delay_seconds
        ):
            raise ValueError("mean_recovery_delay_seconds must be null or finite")
        if len(self.matches) != self.matched_prediction_count:
            raise ValueError("match count must equal matched_prediction_count")
        if self.matched_prediction_count != self.matched_label_count:
            raise ValueError("one-to-one matched counts must be equal")
        if self.false_positive_count != (
            self.prediction_count - self.matched_prediction_count
        ):
            raise ValueError("false_positive_count is inconsistent")
        if self.missed_label_count != self.label_count - self.matched_label_count:
            raise ValueError("missed_label_count is inconsistent")


@dataclass(frozen=True, slots=True)
class PointMetrics:
    """Point confusion counts and separate rates over an explicit grid."""

    prediction_count: int
    label_count: int
    opportunity_count: int
    true_positive_count: int
    false_positive_count: int
    false_negative_count: int
    true_negative_count: int
    precision: float | None
    recall: float | None
    f1: float | None
    false_positive_rate: float | None
    false_alerts_per_device_day: float | None
    evaluated_device_days: float | None

    def __post_init__(self) -> None:
        for field_name in (
            "prediction_count",
            "label_count",
            "opportunity_count",
            "true_positive_count",
            "false_positive_count",
            "false_negative_count",
            "true_negative_count",
        ):
            if getattr(self, field_name) < 0:
                raise ValueError(f"{field_name} must be non-negative")
        for field_name in ("precision", "recall", "f1", "false_positive_rate"):
            value = getattr(self, field_name)
            if value is not None and (not isfinite(value) or not 0 <= value <= 1):
                raise ValueError(f"{field_name} must be null or in [0, 1]")
        for field_name in (
            "false_alerts_per_device_day",
            "evaluated_device_days",
        ):
            value = getattr(self, field_name)
            if value is not None and (not isfinite(value) or value < 0):
                raise ValueError(f"{field_name} must be null or non-negative")


@dataclass(frozen=True, slots=True)
class CaseOutcome:
    """Observed alert state for one private contextual case."""

    case_id: str
    kind: EvaluationCaseKind
    expected_alert: bool
    observed_alert: bool
    correct: bool

    def __post_init__(self) -> None:
        require_non_empty(self.case_id, field_name="case_id")
        if self.correct is not (self.expected_alert is self.observed_alert):
            raise ValueError("case correctness is inconsistent")


@dataclass(frozen=True, slots=True)
class ContextualAssessment:
    """Non-composite contextual correctness and failure categories."""

    behavior_correct: bool
    failure_categories: tuple[BehaviorFailureCategory, ...]
    cases: tuple[CaseOutcome, ...]

    def __post_init__(self) -> None:
        if len(set(self.failure_categories)) != len(self.failure_categories):
            raise ValueError("failure_categories must be unique")
        if self.behavior_correct is bool(self.failure_categories):
            raise ValueError("behavior_correct is inconsistent with failures")
        if any(case.correct is False for case in self.cases) and not (
            self.failure_categories
        ):
            raise ValueError("incorrect cases require a failure category")


@dataclass(frozen=True, slots=True)
class ValidityStatus:
    """Every hard validity gate, reported independently."""

    output_envelope_valid: bool
    static_policy_valid: bool
    query_valid: bool
    execution_valid: bool
    output_schema_valid: bool
    causal_bounds_valid: bool
    post_cutoff_audit_valid: bool | None
    error_category: str | None = None
    issues: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.execution_valid and not self.query_valid:
            raise ValueError("execution_valid requires query_valid")
        if self.output_schema_valid and not self.execution_valid:
            raise ValueError("output_schema_valid requires execution_valid")
        if self.error_category is not None:
            require_non_empty(self.error_category, field_name="error_category")
        for index, issue in enumerate(self.issues):
            require_non_empty(issue, field_name=f"issues[{index}]")

    def grants_behavioral_credit(self, *, require_post_cutoff_audit: bool) -> bool:
        """Return whether all hard gates permit behavioral evaluation."""
        gates = (
            self.output_envelope_valid,
            self.static_policy_valid,
            self.query_valid,
            self.execution_valid,
            self.output_schema_valid,
            self.causal_bounds_valid,
        )
        if not all(gates):
            return False
        return not require_post_cutoff_audit or self.post_cutoff_audit_valid is True


@dataclass(frozen=True, slots=True)
class CausalAuditRecord:
    """Before/after hashes for one meaningful post-cutoff perturbation."""

    analysis_start: datetime
    analysis_end: datetime
    earliest_perturbation_time: datetime
    baseline_causal_sha256: str
    perturbed_causal_sha256: str
    baseline_retrospective_sha256: str
    perturbed_retrospective_sha256: str
    causal_result_unchanged: bool
    retrospective_control_changed: bool
    passed: bool

    def __post_init__(self) -> None:
        require_half_open_interval(
            self.analysis_start,
            self.analysis_end,
            start_name="analysis_start",
            end_name="analysis_end",
        )
        require_utc(
            self.earliest_perturbation_time,
            field_name="earliest_perturbation_time",
        )
        if self.earliest_perturbation_time <= self.analysis_end:
            raise ValueError("perturbation rows must be strictly post-cutoff")
        for field_name in (
            "baseline_causal_sha256",
            "perturbed_causal_sha256",
            "baseline_retrospective_sha256",
            "perturbed_retrospective_sha256",
        ):
            _require_digest(getattr(self, field_name), field_name=field_name)
        expected_pass = (
            self.causal_result_unchanged and self.retrospective_control_changed
        )
        if self.passed is not expected_pass:
            raise ValueError("causal audit pass flag is inconsistent")


def _require_digest(value: str, *, field_name: str) -> None:
    if len(value) != 64 or any(
        character not in "0123456789abcdef" for character in value
    ):
        raise ValueError(f"{field_name} must be a lowercase SHA-256 digest")
