"""Fail-closed literal-anchor engine for controlled native-KQL mutations."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

from cvf_iotql.backends.kql.validation import validate_kql
from cvf_iotql.domain import QueryArtifact
from cvf_iotql.domain._validation import require_non_empty, require_non_empty_items
from cvf_iotql.mutations.models import (
    MutatedQuery,
    MutationCode,
    MutationDiagnosis,
    MutationProvenance,
    SourcePreconditions,
)
from cvf_iotql.query_fixtures.normalization import normalized_kql_sha256


class MutationError(ValueError):
    """Raised when a controlled mutation cannot be safely applied."""


@dataclass(frozen=True, slots=True)
class Replacement:
    """One exact source fragment and its native-KQL replacement."""

    source: str
    replacement: str

    def __post_init__(self) -> None:
        require_non_empty(self.source, field_name="replacement.source")
        require_non_empty(self.replacement, field_name="replacement.replacement")
        if self.source == self.replacement:
            raise ValueError("replacement must change its source fragment")


@dataclass(frozen=True, slots=True)
class ReplacementVariant:
    """A named, behaviorally equivalent replacement set."""

    variant_id: str
    replacements: tuple[Replacement, ...]

    def __post_init__(self) -> None:
        require_non_empty(self.variant_id, field_name="variant_id")
        if not self.replacements:
            raise ValueError("replacement variant must contain a replacement")
        sources = [replacement.source for replacement in self.replacements]
        if len(set(sources)) != len(sources):
            raise ValueError("replacement sources must be unique within a variant")


@dataclass(frozen=True, slots=True)
class LiteralKqlMutation:
    """One allowlisted KQL transformation with deterministic variant selection."""

    code: MutationCode
    diagnosis: MutationDiagnosis
    source_preconditions: SourcePreconditions
    expected_behavioral_failure: str
    operator_id: str
    variants: tuple[ReplacementVariant, ...]
    mutation_version: str = "kql-mutations-0.1"

    def __post_init__(self) -> None:
        require_non_empty(
            self.expected_behavioral_failure,
            field_name="expected_behavioral_failure",
        )
        require_non_empty(self.operator_id, field_name="operator_id")
        require_non_empty(self.mutation_version, field_name="mutation_version")
        if not self.variants:
            raise ValueError("mutation must define at least one variant")
        variant_ids = [variant.variant_id for variant in self.variants]
        require_non_empty_items(variant_ids, field_name="variant_ids")
        if len(set(variant_ids)) != len(variant_ids):
            raise ValueError("mutation variant IDs must be unique")
        required = set(self.source_preconditions.required_fragments)
        for variant in self.variants:
            replacement_sources = {
                replacement.source for replacement in variant.replacements
            }
            if not replacement_sources.issubset(required):
                raise ValueError(
                    "every replacement source must be a required source fragment"
                )

    def applicable(self, source: QueryArtifact) -> bool:
        """Return whether source identity, structure, and policy all permit use."""
        return (
            source.backend == "kql"
            and source.schema_profile == "adx-iot-telemetry-v1"
            and self.source_preconditions.matches(source)
            and validate_kql(source.query_text).valid
        )

    def apply(self, source: QueryArtifact, *, seed: int) -> MutatedQuery:
        """Apply exactly one deterministic variant or raise ``MutationError``."""
        if seed < 0:
            raise MutationError("mutation seed must be non-negative")
        source_validation = validate_kql(source.query_text)
        if not source_validation.valid:
            details = "; ".join(issue.message for issue in source_validation.issues)
            raise MutationError(f"source query violates KQL policy: {details}")
        if not self.source_preconditions.matches(source):
            raise MutationError(
                f"source query does not satisfy preconditions for {self.code.value}"
            )
        if source.schema_profile != "adx-iot-telemetry-v1":
            raise MutationError("source query uses an unsupported schema profile")

        source_hash = normalized_kql_sha256(source.query_text)
        variant = self.variants[
            _variant_index(
                code=self.code,
                normalized_source_sha256=source_hash,
                seed=seed,
                variant_count=len(self.variants),
            )
        ]
        mutated_text = source.query_text
        for replacement in variant.replacements:
            if mutated_text.count(replacement.source) != 1:
                raise MutationError(
                    f"replacement anchor is not unique for {self.code.value}"
                )
            mutated_text = mutated_text.replace(
                replacement.source, replacement.replacement, 1
            )
        if mutated_text == source.query_text:
            raise MutationError("mutation did not change the source query")

        output_validation = validate_kql(mutated_text)
        if not output_validation.valid:
            details = "; ".join(issue.message for issue in output_validation.issues)
            raise MutationError(f"mutated query violates KQL policy: {details}")
        mutated_hash = normalized_kql_sha256(mutated_text)
        identity = _identity_hash(
            code=self.code,
            source_hash=source_hash,
            mutated_hash=mutated_hash,
            seed=seed,
            variant_id=variant.variant_id,
            mutation_version=self.mutation_version,
        )
        artifact = QueryArtifact(
            artifact_id=(f"mutation-{self.code.value.lower()}-{identity[:16]}"),
            backend="kql",
            query_text=mutated_text,
            schema_profile=source.schema_profile,
            source_episode_id=source.source_episode_id,
        )
        return MutatedQuery(
            artifact=artifact,
            code=self.code,
            diagnosis=self.diagnosis,
            source_preconditions=self.source_preconditions,
            expected_behavioral_failure=self.expected_behavioral_failure,
            provenance=MutationProvenance(
                mutation_version=self.mutation_version,
                operator_id=self.operator_id,
                seed=seed,
                variant_id=variant.variant_id,
                source_fixture_id=source.artifact_id,
                normalized_source_sha256=source_hash,
                mutated_query_sha256=mutated_hash,
            ),
        )


def _variant_index(
    *,
    code: MutationCode,
    normalized_source_sha256: str,
    seed: int,
    variant_count: int,
) -> int:
    payload = json.dumps(
        {
            "code": code.value,
            "seed": seed,
            "normalized_source_sha256": normalized_source_sha256,
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return int.from_bytes(hashlib.sha256(payload).digest()[:8], "big") % variant_count


def _identity_hash(
    *,
    code: MutationCode,
    source_hash: str,
    mutated_hash: str,
    seed: int,
    variant_id: str,
    mutation_version: str,
) -> str:
    payload = json.dumps(
        {
            "code": code.value,
            "mutated_hash": mutated_hash,
            "mutation_version": mutation_version,
            "seed": seed,
            "source_hash": source_hash,
            "variant_id": variant_id,
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()
