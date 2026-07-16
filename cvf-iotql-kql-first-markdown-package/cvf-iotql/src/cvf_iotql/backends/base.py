"""SDK-neutral query-backend contracts."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from pathlib import Path, PurePosixPath
from typing import Literal, Protocol


class BackendErrorCode(StrEnum):
    """Stable error categories exposed by backend adapters."""

    CONFIGURATION = "configuration"
    UNAVAILABLE = "unavailable"
    TIMEOUT = "timeout"
    HTTP_ERROR = "http_error"
    QUERY_ERROR = "query_error"
    INVALID_RESPONSE = "invalid_response"
    VALIDATION = "validation"
    INGESTION = "ingestion"


class BackendError(RuntimeError):
    """Normalized backend failure that does not expose SDK-specific errors."""

    code: BackendErrorCode
    retryable: bool

    def __init__(
        self,
        code: BackendErrorCode,
        message: str,
        *,
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.retryable = retryable


@dataclass(frozen=True, slots=True)
class HealthStatus:
    """Reachability status for a configured backend endpoint."""

    healthy: bool
    endpoint: str
    detail: str


@dataclass(frozen=True, slots=True)
class ValidationIssue:
    """One static query-policy violation."""

    code: str
    message: str


@dataclass(frozen=True, slots=True)
class ValidationResult:
    """Static validation result for a native query artifact."""

    valid: bool
    issues: tuple[ValidationIssue, ...] = ()


@dataclass(frozen=True, slots=True)
class QueryResult:
    """Primary tabular result returned by a backend."""

    columns: tuple[str, ...]
    rows: tuple[Mapping[str, object], ...]
    request_id: str


@dataclass(frozen=True, slots=True)
class DatasetArtifact:
    """Verified local query-visible artifact available inside the emulator."""

    host_path: Path
    container_path: PurePosixPath
    table: str
    format: Literal["csv"]
    mapping_reference: str
    expected_rows: int
    sha256: str


@dataclass(frozen=True, slots=True)
class IngestionResult:
    """Observed ingestion outcome without performance measurements."""

    table: str
    source_sha256: str
    rows_ingested: int
    request_id: str


class QueryBackend(Protocol):
    """Structural interface implemented by native query backends."""

    def initialize(self, *, database: str | None = None) -> None:
        """Create or verify the backend schema."""

    def ingest(
        self,
        dataset: DatasetArtifact,
        *,
        database: str | None = None,
    ) -> IngestionResult:
        """Ingest one verified local artifact."""

    def execute(
        self,
        query: str,
        *,
        database: str | None = None,
        timeout_seconds: float | None = None,
        analysis_start: datetime | None = None,
        analysis_end: datetime | None = None,
    ) -> QueryResult:
        """Execute one read-only native query."""

    def validate(self, query: str) -> ValidationResult:
        """Apply static policy checks to a native query."""

    def healthcheck(self) -> HealthStatus:
        """Return endpoint reachability without raising connection errors."""
