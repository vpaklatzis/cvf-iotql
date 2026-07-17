"""Typed domain placeholders for the repository bootstrap."""

from cvf_iotql.domain.feedback import (
    AdjudicationDecision,
    AdjudicationRecord,
    AnnotationProvenance,
    AnnotationReview,
    AnnotationSource,
    AnnotationStatus,
    AnnotationTarget,
    AnnotationTargetKind,
    EvidenceKind,
    EvidenceReference,
    FeedbackDiagnosis,
    FeedbackEpisode,
    QueryRevisionReference,
    ReviewDecision,
    ReviewerKind,
)
from cvf_iotql.domain.manifests import ExperimentManifest, ManifestStatus
from cvf_iotql.domain.queries import QueryArtifact, QueryBackend, QueryExecutionResult
from cvf_iotql.domain.scenarios import (
    AnomalyType,
    HiddenAnomalyInterval,
    OperatingStateInterval,
)
from cvf_iotql.domain.telemetry import DeviceContext, DeviceProfile, TelemetryEvent

__all__ = [
    "AdjudicationDecision",
    "AdjudicationRecord",
    "AnnotationProvenance",
    "AnnotationReview",
    "AnnotationSource",
    "AnnotationStatus",
    "AnnotationTarget",
    "AnnotationTargetKind",
    "AnomalyType",
    "DeviceContext",
    "DeviceProfile",
    "EvidenceKind",
    "EvidenceReference",
    "ExperimentManifest",
    "FeedbackDiagnosis",
    "FeedbackEpisode",
    "HiddenAnomalyInterval",
    "ManifestStatus",
    "OperatingStateInterval",
    "QueryArtifact",
    "QueryBackend",
    "QueryExecutionResult",
    "QueryRevisionReference",
    "ReviewDecision",
    "ReviewerKind",
    "TelemetryEvent",
]
