"""Machine-readable evaluation records and deterministic JSON Lines output."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, fields, is_dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path

from cvf_iotql.domain._validation import require_non_empty
from cvf_iotql.evaluation.causal import ExecutionAttempt
from cvf_iotql.evaluation.contextual_metrics import (
    EpisodeOutcome,
    evaluate_contextual_behavior,
    invalid_contextual_assessment,
)
from cvf_iotql.evaluation.interval_metrics import compute_interval_metrics
from cvf_iotql.evaluation.models import (
    BehaviorFailureCategory,
    CausalAuditRecord,
    ContextualAssessment,
    EpisodeRole,
    EvaluationCase,
    IntervalMetrics,
    LabelInterval,
    ObservationWindow,
    PointKey,
    PointMetrics,
    PredictionInterval,
    ResultKind,
    ValidityStatus,
)
from cvf_iotql.evaluation.normalization import (
    ResultSchemaError,
    normalize_query_result,
)
from cvf_iotql.evaluation.point_metrics import compute_point_metrics
from cvf_iotql.evaluation.policy import EvaluationPolicy
from cvf_iotql.evaluation.validity import assess_validity


@dataclass(frozen=True, slots=True)
class EvaluationIdentity:
    """Stable episode, method, query, and seed identity for one record."""

    record_id: str
    experiment_id: str
    episode_id: str
    pair_id: str
    method: str
    model_id: str
    training_seed: int | None
    generation_seed: int
    query_artifact_id: str
    feedback_principle: str
    episode_role: EpisodeRole

    def __post_init__(self) -> None:
        for field_name in (
            "record_id",
            "experiment_id",
            "episode_id",
            "pair_id",
            "method",
            "model_id",
            "query_artifact_id",
            "feedback_principle",
        ):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        if self.training_seed is not None and self.training_seed < 0:
            raise ValueError("training_seed must be null or non-negative")
        if self.generation_seed < 0:
            raise ValueError("generation_seed must be non-negative")


@dataclass(frozen=True, slots=True)
class EvaluationRecord:
    """Validity and behavior fields for one evaluated output, never composite."""

    schema_version: int
    identity: EvaluationIdentity
    evaluator_version: str
    policy_id: str
    policy_version: int
    policy_sha256: str
    query_sha256: str | None
    validity: ValidityStatus
    behavioral_credit_eligible: bool
    behavior_correct: bool
    correction_success: bool | None
    spillover_event: bool | None
    feedback_import_consistent: bool
    interval_metrics: IntervalMetrics | None
    point_metrics: PointMetrics | None
    contextual_assessment: ContextualAssessment
    causal_audit: CausalAuditRecord | None
    abstained: bool
    artifact_paths: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        if self.schema_version != 1:
            raise ValueError("evaluation record schema_version must be 1")
        for field_name in ("evaluator_version", "policy_id"):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        if self.policy_version <= 0:
            raise ValueError("policy_version must be positive")
        if len(self.policy_sha256) != 64:
            raise ValueError("policy_sha256 must contain 64 characters")
        if self.interval_metrics is not None and self.point_metrics is not None:
            raise ValueError("one record cannot contain point and interval metrics")
        if not self.behavioral_credit_eligible:
            if self.behavior_correct or self.correction_success is True:
                raise ValueError("ineligible records cannot receive behavioral credit")
            if self.interval_metrics is not None or self.point_metrics is not None:
                raise ValueError("ineligible records cannot contain behavior metrics")
        if self.behavior_correct is not self.contextual_assessment.behavior_correct:
            raise ValueError("record and contextual behavior flags differ")
        if self.correction_success is True and not self.behavior_correct:
            raise ValueError("correction success requires correct behavior")
        if (
            self.identity.episode_role is EpisodeRole.NON_APPLICABLE
            and self.correction_success is not None
        ):
            raise ValueError("non-applicable records cannot claim correction success")
        if (
            self.identity.episode_role is not EpisodeRole.NON_APPLICABLE
            and self.spillover_event is not None
        ):
            raise ValueError("spillover_event belongs only to non-applicable records")
        keys = tuple(key for key, _ in self.artifact_paths)
        if len(set(keys)) != len(keys):
            raise ValueError("artifact path keys must be unique")
        for key, path in self.artifact_paths:
            require_non_empty(key, field_name="artifact_path key")
            require_non_empty(path, field_name=f"artifact_paths[{key}]")

    def as_dict(self) -> dict[str, object]:
        """Return the required flat fields plus detailed nested evidence."""
        interval = self.interval_metrics
        return {
            "schema_version": self.schema_version,
            "record_id": self.identity.record_id,
            "experiment_id": self.identity.experiment_id,
            "episode_id": self.identity.episode_id,
            "pair_id": self.identity.pair_id,
            "method": self.identity.method,
            "model_id": self.identity.model_id,
            "training_seed": self.identity.training_seed,
            "generation_seed": self.identity.generation_seed,
            "query_artifact_id": self.identity.query_artifact_id,
            "feedback_principle": self.identity.feedback_principle,
            "episode_role": self.identity.episode_role.value,
            "query_valid": self.validity.query_valid,
            "execution_valid": self.validity.execution_valid,
            "output_schema_valid": self.validity.output_schema_valid,
            "correction_success": self.correction_success,
            "spillover_event": self.spillover_event,
            "interval_precision": (
                None if interval is None else interval.interval_precision
            ),
            "interval_recall": (None if interval is None else interval.interval_recall),
            "detection_delay_seconds": (
                None if interval is None else interval.mean_detection_delay_seconds
            ),
            "false_alerts_per_device_day": (
                (
                    None
                    if self.point_metrics is None
                    else self.point_metrics.false_alerts_per_device_day
                )
                if interval is None
                else interval.false_alerts_per_device_day
            ),
            "abstained": self.abstained,
            "artifact_paths": dict(self.artifact_paths),
            "evaluator_version": self.evaluator_version,
            "policy_id": self.policy_id,
            "policy_version": self.policy_version,
            "policy_sha256": self.policy_sha256,
            "query_sha256": self.query_sha256,
            "behavioral_credit_eligible": self.behavioral_credit_eligible,
            "behavior_correct": self.behavior_correct,
            "feedback_import_consistent": self.feedback_import_consistent,
            "validity": _machine_value(self.validity),
            "interval_metrics": _machine_value(self.interval_metrics),
            "point_metrics": _machine_value(self.point_metrics),
            "contextual_assessment": _machine_value(self.contextual_assessment),
            "causal_audit": _machine_value(self.causal_audit),
        }

    def episode_outcome(self) -> EpisodeOutcome:
        """Return the minimal paired-metric projection of this record."""
        return EpisodeOutcome(
            record_id=self.identity.record_id,
            episode_id=self.identity.episode_id,
            pair_id=self.identity.pair_id,
            method=self.identity.method,
            feedback_principle=self.identity.feedback_principle,
            role=self.identity.episode_role,
            valid=self.behavioral_credit_eligible,
            behavior_correct=self.behavior_correct,
            feedback_import_consistent=self.feedback_import_consistent,
        )


def evaluate_interval_attempt(
    identity: EvaluationIdentity,
    attempt: ExecutionAttempt,
    *,
    scenario_id: str,
    labels: tuple[LabelInterval, ...],
    cases: tuple[EvaluationCase, ...],
    observation_windows: tuple[ObservationWindow, ...],
    policy: EvaluationPolicy,
    causal_audit: CausalAuditRecord | None,
    feedback_import_consistent: bool = False,
    spillover_event: bool | None = None,
    artifact_paths: tuple[tuple[str, str], ...] = (),
) -> EvaluationRecord:
    """Normalize and score one interval attempt only after every hard gate."""
    predictions: tuple[PredictionInterval, ...] = ()
    schema_valid = False
    schema_issue: str | None = None
    if attempt.execution_valid and attempt.result is not None:
        try:
            predictions = normalize_query_result(
                attempt.result,
                query_artifact_id=identity.query_artifact_id,
                scenario_id=scenario_id,
                result_kind=ResultKind.INTERVAL,
                policy=policy,
            )
        except ResultSchemaError as error:
            schema_issue = str(error)
        else:
            schema_valid = True
    validity = assess_validity(
        attempt,
        output_schema_valid=schema_valid,
        policy=policy,
        causal_audit=causal_audit,
        schema_issue=schema_issue,
    )
    eligible = validity.grants_behavioral_credit(
        require_post_cutoff_audit=policy.require_post_cutoff_perturbation
    )
    metrics: IntervalMetrics | None = None
    if eligible:
        metrics = compute_interval_metrics(
            predictions,
            labels,
            policy,
            observation_windows=observation_windows,
        )
        contextual = evaluate_contextual_behavior(
            predictions, labels, cases, metrics, policy
        )
    else:
        contextual = invalid_contextual_assessment(
            causal_leakage=validity.error_category == "causal_leakage"
        )
    correction_success = (
        contextual.behavior_correct
        if identity.episode_role is EpisodeRole.APPLICABLE
        else None
    )
    return EvaluationRecord(
        schema_version=1,
        identity=identity,
        evaluator_version=policy.evaluator_version,
        policy_id=policy.policy_id,
        policy_version=policy.policy_version,
        policy_sha256=policy.config_sha256,
        query_sha256=attempt.query_sha256,
        validity=validity,
        behavioral_credit_eligible=eligible,
        behavior_correct=contextual.behavior_correct,
        correction_success=correction_success,
        spillover_event=spillover_event,
        feedback_import_consistent=feedback_import_consistent,
        interval_metrics=metrics,
        point_metrics=None,
        contextual_assessment=contextual,
        causal_audit=causal_audit,
        abstained=False,
        artifact_paths=artifact_paths,
    )


def evaluate_point_attempt(
    identity: EvaluationIdentity,
    attempt: ExecutionAttempt,
    *,
    scenario_id: str,
    labels: tuple[PointKey, ...],
    opportunities: tuple[PointKey, ...],
    observation_windows: tuple[ObservationWindow, ...],
    policy: EvaluationPolicy,
    causal_audit: CausalAuditRecord | None,
    feedback_import_consistent: bool = False,
    spillover_event: bool | None = None,
    artifact_paths: tuple[tuple[str, str], ...] = (),
) -> EvaluationRecord:
    """Normalize and score one point result after the same hard validity gates."""
    predicted_points: tuple[PointKey, ...] = ()
    schema_valid = False
    schema_issue: str | None = None
    if attempt.execution_valid and attempt.result is not None:
        try:
            normalized = normalize_query_result(
                attempt.result,
                query_artifact_id=identity.query_artifact_id,
                scenario_id=scenario_id,
                result_kind=ResultKind.POINT,
                policy=policy,
            )
        except ResultSchemaError as error:
            schema_issue = str(error)
        else:
            predicted_points = tuple(
                PointKey(
                    scenario_id=prediction.scenario_id,
                    device_id=prediction.device_id,
                    timestamp=prediction.start,
                )
                for prediction in normalized
            )
            schema_valid = True
    validity = assess_validity(
        attempt,
        output_schema_valid=schema_valid,
        policy=policy,
        causal_audit=causal_audit,
        schema_issue=schema_issue,
    )
    eligible = validity.grants_behavioral_credit(
        require_post_cutoff_audit=policy.require_post_cutoff_perturbation
    )
    metrics: PointMetrics | None = None
    if eligible:
        metrics = compute_point_metrics(
            predicted_points,
            labels,
            opportunities,
            observation_windows=observation_windows,
        )
        categories: list[BehaviorFailureCategory] = []
        if metrics.false_negative_count:
            categories.append(BehaviorFailureCategory.MISSED_ANOMALY)
        if metrics.false_positive_count:
            categories.append(BehaviorFailureCategory.FALSE_ALERT)
        contextual = ContextualAssessment(
            behavior_correct=not categories,
            failure_categories=tuple(
                sorted(categories, key=lambda category: category.value)
            ),
            cases=(),
        )
    else:
        contextual = invalid_contextual_assessment(
            causal_leakage=validity.error_category == "causal_leakage"
        )
    correction_success = (
        contextual.behavior_correct
        if identity.episode_role is EpisodeRole.APPLICABLE
        else None
    )
    return EvaluationRecord(
        schema_version=1,
        identity=identity,
        evaluator_version=policy.evaluator_version,
        policy_id=policy.policy_id,
        policy_version=policy.policy_version,
        policy_sha256=policy.config_sha256,
        query_sha256=attempt.query_sha256,
        validity=validity,
        behavioral_credit_eligible=eligible,
        behavior_correct=contextual.behavior_correct,
        correction_success=correction_success,
        spillover_event=spillover_event,
        feedback_import_consistent=feedback_import_consistent,
        interval_metrics=None,
        point_metrics=metrics,
        contextual_assessment=contextual,
        causal_audit=causal_audit,
        abstained=False,
        artifact_paths=artifact_paths,
    )


def canonical_json_bytes(value: object) -> bytes:
    """Serialize one machine record deterministically with a trailing newline."""
    payload = value.as_dict() if isinstance(value, EvaluationRecord) else value
    return (
        json.dumps(
            _machine_value(payload),
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        )
        + "\n"
    ).encode("utf-8")


def write_evaluation_jsonl(path: Path, records: Sequence[EvaluationRecord]) -> None:
    """Write deterministic machine-readable records to an explicit artifact."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"".join(canonical_json_bytes(record) for record in records))


def _machine_value(value: object) -> object:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, datetime):
        return value.isoformat(timespec="microseconds").replace("+00:00", "Z")
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Mapping):
        return {str(key): _machine_value(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_machine_value(item) for item in value]
    if is_dataclass(value) and not isinstance(value, type):
        return {
            field.name: _machine_value(getattr(value, field.name))
            for field in fields(value)
        }
    raise TypeError(f"cannot serialize machine value {type(value).__name__}")
