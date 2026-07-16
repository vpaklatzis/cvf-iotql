"""Typed placeholder for reproducible experiment identity and provenance."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from cvf_iotql.domain._validation import require_non_empty, require_utc

ManifestStatus = Literal["planned", "running", "completed", "failed", "cancelled"]


@dataclass(frozen=True, slots=True)
class ExperimentManifest:
    """Minimal manifest identity; result schemas belong to later issues."""

    experiment_id: str
    run_id: str
    created_at_utc: datetime
    status: ManifestStatus
    owner: str
    purpose: str
    git_commit: str
    git_dirty: bool
    python_version: str
    seeds: tuple[int, ...]
    synthetic_data_only: bool = True
    emulator_used: bool = False
    performance_benchmark: bool = False
    completed_at_utc: datetime | None = None

    def __post_init__(self) -> None:
        require_utc(self.created_at_utc, field_name="created_at_utc")
        if self.completed_at_utc is not None:
            require_utc(self.completed_at_utc, field_name="completed_at_utc")
            if self.completed_at_utc < self.created_at_utc:
                raise ValueError("completed_at_utc cannot precede created_at_utc")
        for field_name in (
            "experiment_id",
            "run_id",
            "owner",
            "purpose",
            "git_commit",
            "python_version",
        ):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        if not self.synthetic_data_only:
            raise ValueError("bootstrap manifests must use synthetic data only")
        if any(seed < 0 for seed in self.seeds):
            raise ValueError("seeds must be non-negative")
        if len(set(self.seeds)) != len(self.seeds):
            raise ValueError("seeds must be unique")
        if self.emulator_used and self.performance_benchmark:
            raise ValueError("the Kusto emulator cannot be used for benchmarking")
