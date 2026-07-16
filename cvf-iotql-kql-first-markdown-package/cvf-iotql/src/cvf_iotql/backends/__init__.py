"""SDK-neutral backend contracts."""

from cvf_iotql.backends.base import (
    BackendError,
    BackendErrorCode,
    DatasetArtifact,
    HealthStatus,
    IngestionResult,
    QueryBackend,
    QueryResult,
    ValidationIssue,
    ValidationResult,
)

__all__ = [
    "BackendError",
    "BackendErrorCode",
    "DatasetArtifact",
    "HealthStatus",
    "IngestionResult",
    "QueryBackend",
    "QueryResult",
    "ValidationIssue",
    "ValidationResult",
]
