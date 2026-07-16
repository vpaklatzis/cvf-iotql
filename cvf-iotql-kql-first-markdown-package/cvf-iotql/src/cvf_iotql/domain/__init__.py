"""Typed domain placeholders for the repository bootstrap."""

from cvf_iotql.domain.feedback import FeedbackEpisode
from cvf_iotql.domain.manifests import ExperimentManifest, ManifestStatus
from cvf_iotql.domain.queries import QueryArtifact, QueryBackend, QueryExecutionResult
from cvf_iotql.domain.scenarios import (
    AnomalyType,
    HiddenAnomalyInterval,
    OperatingStateInterval,
)
from cvf_iotql.domain.telemetry import DeviceContext, DeviceProfile, TelemetryEvent

__all__ = [
    "AnomalyType",
    "DeviceContext",
    "DeviceProfile",
    "ExperimentManifest",
    "FeedbackEpisode",
    "HiddenAnomalyInterval",
    "ManifestStatus",
    "OperatingStateInterval",
    "QueryArtifact",
    "QueryBackend",
    "QueryExecutionResult",
    "TelemetryEvent",
]
