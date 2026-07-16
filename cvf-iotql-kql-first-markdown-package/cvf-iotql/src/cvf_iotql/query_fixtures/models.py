"""Typed records for named and versioned canonical native-KQL fixtures."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from cvf_iotql.domain import QueryArtifact
from cvf_iotql.domain._validation import require_non_empty
from cvf_iotql.generation import ScenarioFamily


class FixtureRole(StrEnum):
    """Research role of one canonical query fixture."""

    KNOWN_GOOD = "known_good"
    KNOWN_DEFECTIVE = "known_defective"


@dataclass(frozen=True, slots=True)
class CanonicalQueryFixture:
    """One hash-pinned canonical KQL artifact and its declared semantics."""

    fixture_id: str
    fixture_version: int
    scenario_family: ScenarioFamily
    role: FixtureRole
    artifact: QueryArtifact
    normalized_source_sha256: str
    diagnosis: str | None = None

    def __post_init__(self) -> None:
        require_non_empty(self.fixture_id, field_name="fixture_id")
        if self.fixture_version <= 0:
            raise ValueError("fixture_version must be positive")
        if self.artifact.artifact_id != self.fixture_id:
            raise ValueError("artifact_id must equal fixture_id")
        if self.artifact.schema_profile != "adx-iot-telemetry-v1":
            raise ValueError("canonical fixture uses an unsupported schema profile")
        digest = self.normalized_source_sha256
        if len(digest) != 64 or any(
            character not in "0123456789abcdef" for character in digest
        ):
            raise ValueError(
                "normalized_source_sha256 must be a lowercase SHA-256 digest"
            )
        if self.role is FixtureRole.KNOWN_GOOD and self.diagnosis is not None:
            raise ValueError("known-good fixture cannot declare a diagnosis")
        if self.role is FixtureRole.KNOWN_DEFECTIVE:
            if self.diagnosis is None:
                raise ValueError("known-defective fixture requires a diagnosis")
            require_non_empty(self.diagnosis, field_name="diagnosis")
