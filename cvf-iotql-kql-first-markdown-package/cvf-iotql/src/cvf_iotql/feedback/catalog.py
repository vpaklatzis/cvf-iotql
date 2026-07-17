"""Strict machine-readable feedback catalog loading and canonical hashing."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, fields, is_dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Final, cast

from cvf_iotql.domain import (
    ActiveContextReference,
    ActiveContextRole,
    AdjudicationDecision,
    AdjudicationRecord,
    AnalystCatalogReview,
    AnalystEpisodeAttestation,
    AnnotationProvenance,
    AnnotationReview,
    AnnotationSource,
    AnnotationStatus,
    AnnotationTarget,
    AnnotationTargetKind,
    EvidenceKind,
    EvidenceReference,
    ExecutionEvidenceRole,
    FeedbackDiagnosis,
    FeedbackEpisode,
    NativeExecutionEvidenceReference,
    QueryRevisionReference,
    ReviewDecision,
    ReviewerKind,
)
from cvf_iotql.domain._validation import require_non_empty
from cvf_iotql.feedback.contexts import (
    FEEDBACK_CONTEXT_BY_ID,
    QD07_MISSING_STATE_ABSTENTION_CONTEXT,
    context_sha256,
)
from cvf_iotql.feedback.native_evidence import (
    NativeEvidenceError,
    QueryEvidenceDisposition,
    load_native_evidence_report,
    native_case_evidence_sha256,
)

REVIEW_CANDIDATE_FEEDBACK_CATALOG: Final = Path(
    "data/annotations/pilot-feedback-review-candidate-v2.json"
)
FIRST_REVIEW_FEEDBACK_CATALOG: Final = Path(
    "data/annotations/pilot-feedback-review-state-v2-r1.json"
)
DEFAULT_FEEDBACK_CATALOG: Final = Path(
    "data/annotations/pilot-feedback-review-state-v2-r2.json"
)
SOURCE_FEEDBACK_CATALOG: Final = Path("data/annotations/pilot-feedback-drafts-v1.json")
QD08_DEFERRAL_REASON: Final = (
    "No maintenance-aware behavioral oracle exists in the frozen pilot dataset."
)
QD08_TRACKING_ISSUE: Final = "022"
QD08_DECISION_ID: Final = "adr-defer-qd-08-v1"

_MUTATION_CODE_PATTERN = re.compile(r"QD-[0-9]{2}\Z")


class FeedbackCatalogError(ValueError):
    """Raised when an annotation catalog is missing, malformed, or inconsistent."""


@dataclass(frozen=True, slots=True)
class DeferredMutationCoverage:
    """One planned mutation explicitly excluded from the current catalog scope."""

    mutation_code: str
    reason: str
    tracking_issue: str
    decision_id: str

    def __post_init__(self) -> None:
        _require_mutation_code(self.mutation_code)
        for field_name in ("reason", "tracking_issue", "decision_id"):
            require_non_empty(getattr(self, field_name), field_name=field_name)


@dataclass(frozen=True, slots=True)
class FeedbackCoverage:
    """Explicit implemented/deferred boundary and redundant scope counts."""

    implemented_mutation_codes: tuple[str, ...]
    deferred_mutation_codes: tuple[DeferredMutationCoverage, ...]
    episode_count: int
    unique_mutation_family_count: int
    abstention_episode_count: int

    def __post_init__(self) -> None:
        if not self.implemented_mutation_codes:
            raise ValueError("coverage must list implemented mutation codes")
        for mutation_code in self.implemented_mutation_codes:
            _require_mutation_code(mutation_code)
        _require_unique(
            self.implemented_mutation_codes,
            field_name="implemented mutation code",
        )
        deferred_codes = tuple(
            item.mutation_code for item in self.deferred_mutation_codes
        )
        _require_unique(deferred_codes, field_name="deferred mutation code")
        overlap = set(self.implemented_mutation_codes) & set(deferred_codes)
        if overlap:
            raise ValueError(
                "implemented and deferred mutation codes must be disjoint: "
                f"{sorted(overlap)}"
            )
        if self.episode_count <= 0:
            raise ValueError("coverage episode_count must be positive")
        if self.unique_mutation_family_count != len(self.implemented_mutation_codes):
            raise ValueError(
                "coverage unique_mutation_family_count must equal the number "
                "of implemented mutation codes"
            )
        if not 0 <= self.abstention_episode_count <= self.episode_count:
            raise ValueError(
                "coverage abstention_episode_count must be within episode_count"
            )

    @property
    def deferred_codes(self) -> tuple[str, ...]:
        """Return only deferred mutation identifiers in declared order."""
        return tuple(item.mutation_code for item in self.deferred_mutation_codes)


@dataclass(frozen=True, slots=True)
class FeedbackCatalog:
    """One versioned annotation collection with immutable review records."""

    schema_version: int
    catalog_id: str
    catalog_version: int
    source_catalog_id: str
    source_catalog_sha256: str
    policy_id: str
    policy_version: int
    policy_sha256: str
    native_evidence_report_id: str
    native_evidence_report_sha256: str
    coverage: FeedbackCoverage
    episodes: tuple[FeedbackEpisode, ...]
    analyst_reviews: tuple[AnalystCatalogReview, ...]
    reviews: tuple[AnnotationReview, ...]
    adjudications: tuple[AdjudicationRecord, ...]
    review_basis_sha256: str
    catalog_sha256: str

    def __post_init__(self) -> None:
        if self.schema_version != 2:
            raise ValueError("feedback catalog schema_version must be 2")
        for field_name in (
            "catalog_id",
            "source_catalog_id",
            "policy_id",
            "native_evidence_report_id",
        ):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        if self.catalog_version != 2:
            raise ValueError("review-candidate catalog_version must be 2")
        if self.policy_version <= 0:
            raise ValueError("policy_version must be positive")
        _require_digest(self.policy_sha256, field_name="policy_sha256")
        _require_digest(self.source_catalog_sha256, field_name="source_catalog_sha256")
        _require_digest(
            self.native_evidence_report_sha256,
            field_name="native_evidence_report_sha256",
        )
        _require_digest(self.review_basis_sha256, field_name="review_basis_sha256")
        _require_digest(self.catalog_sha256, field_name="catalog_sha256")
        if not self.episodes:
            raise ValueError("feedback catalog must contain at least one episode")
        observed_codes = {episode.query.mutation_code for episode in self.episodes}
        implemented_codes = set(self.coverage.implemented_mutation_codes)
        if observed_codes != implemented_codes:
            raise ValueError(
                "coverage implemented mutation codes must equal episode mutation codes"
            )
        if self.coverage.episode_count != len(self.episodes):
            raise ValueError("coverage episode_count differs from catalog episodes")
        abstention_count = sum(
            episode.target.kind is AnnotationTargetKind.ABSTAIN
            for episode in self.episodes
        )
        if self.coverage.abstention_episode_count != abstention_count:
            raise ValueError(
                "coverage abstention_episode_count differs from catalog episodes"
            )
        _require_unique(
            (episode.episode_id for episode in self.episodes),
            field_name="episode_id",
        )
        _require_unique(
            (review.review_id for review in self.analyst_reviews),
            field_name="analyst review_id",
        )
        _require_unique(
            (review.review_id for review in self.reviews), field_name="review_id"
        )
        if {review.review_id for review in self.analyst_reviews} & {
            review.review_id for review in self.reviews
        }:
            raise ValueError("analyst and episode review IDs must be disjoint")
        _require_unique(
            (adjudication.adjudication_id for adjudication in self.adjudications),
            field_name="adjudication_id",
        )


def load_feedback_catalog(path: Path = DEFAULT_FEEDBACK_CATALOG) -> FeedbackCatalog:
    """Load exact JSON records and attach a canonical content digest."""
    try:
        decoded = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise FeedbackCatalogError(
            f"feedback catalog does not exist: {path}"
        ) from error
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise FeedbackCatalogError(
            f"cannot load feedback catalog {path}: {error}"
        ) from error
    root = _mapping(decoded, location="catalog")
    _require_keys(
        root,
        {
            "schema_version",
            "catalog_id",
            "catalog_version",
            "source_catalog_id",
            "source_catalog_sha256",
            "policy_id",
            "policy_version",
            "policy_sha256",
            "native_evidence_report_id",
            "native_evidence_report_sha256",
            "coverage",
            "episodes",
            "analyst_reviews",
            "reviews",
            "adjudications",
        },
        location="catalog",
    )
    digest = canonical_sha256(root)
    review_basis_root = dict(root)
    review_basis_root["analyst_reviews"] = []
    review_basis_root["reviews"] = []
    review_basis_root["adjudications"] = []
    review_basis_digest = canonical_sha256(review_basis_root)
    try:
        catalog = FeedbackCatalog(
            schema_version=_integer(root, "schema_version", location="catalog"),
            catalog_id=_string(root, "catalog_id", location="catalog"),
            catalog_version=_integer(root, "catalog_version", location="catalog"),
            source_catalog_id=_string(root, "source_catalog_id", location="catalog"),
            source_catalog_sha256=_digest(
                root, "source_catalog_sha256", location="catalog"
            ),
            policy_id=_string(root, "policy_id", location="catalog"),
            policy_version=_integer(root, "policy_version", location="catalog"),
            policy_sha256=_digest(root, "policy_sha256", location="catalog"),
            native_evidence_report_id=_string(
                root, "native_evidence_report_id", location="catalog"
            ),
            native_evidence_report_sha256=_digest(
                root, "native_evidence_report_sha256", location="catalog"
            ),
            coverage=_parse_coverage(root["coverage"]),
            episodes=_parse_episodes(root["episodes"]),
            analyst_reviews=_parse_analyst_reviews(root["analyst_reviews"]),
            reviews=_parse_reviews(root["reviews"]),
            adjudications=_parse_adjudications(root["adjudications"]),
            review_basis_sha256=review_basis_digest,
            catalog_sha256=digest,
        )
    except ValueError as error:
        raise FeedbackCatalogError(f"invalid feedback catalog: {error}") from error
    _cross_validate_record_links(catalog)
    _cross_validate_source_links(catalog)
    _cross_validate_context_and_native_evidence(catalog)
    return catalog


def episode_sha256(episode: FeedbackEpisode) -> str:
    """Hash one resolved immutable episode independent of JSON whitespace."""
    return canonical_sha256(_machine_value(episode))


def canonical_sha256(value: object) -> str:
    """Return the canonical JSON SHA-256 for supported machine values."""
    encoded = json.dumps(
        _machine_value(value),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _parse_coverage(value: object) -> FeedbackCoverage:
    location = "coverage"
    raw = _mapping(value, location=location)
    _require_keys(
        raw,
        {
            "implemented_mutation_codes",
            "deferred_mutation_codes",
            "episode_count",
            "unique_mutation_family_count",
            "abstention_episode_count",
        },
        location=location,
    )
    deferred: list[DeferredMutationCoverage] = []
    for index, item in enumerate(
        _list(
            raw["deferred_mutation_codes"], location="coverage.deferred_mutation_codes"
        )
    ):
        item_location = f"coverage.deferred_mutation_codes[{index}]"
        item_raw = _mapping(item, location=item_location)
        _require_keys(
            item_raw,
            {"mutation_code", "reason", "tracking_issue", "decision_id"},
            location=item_location,
        )
        try:
            deferred.append(
                DeferredMutationCoverage(
                    mutation_code=_string(
                        item_raw, "mutation_code", location=item_location
                    ),
                    reason=_string(item_raw, "reason", location=item_location),
                    tracking_issue=_string(
                        item_raw, "tracking_issue", location=item_location
                    ),
                    decision_id=_string(
                        item_raw, "decision_id", location=item_location
                    ),
                )
            )
        except ValueError as error:
            raise FeedbackCatalogError(f"invalid {item_location}: {error}") from error
    try:
        return FeedbackCoverage(
            implemented_mutation_codes=_string_tuple(
                raw["implemented_mutation_codes"],
                location="coverage.implemented_mutation_codes",
            ),
            deferred_mutation_codes=tuple(deferred),
            episode_count=_integer(raw, "episode_count", location=location),
            unique_mutation_family_count=_integer(
                raw, "unique_mutation_family_count", location=location
            ),
            abstention_episode_count=_integer(
                raw, "abstention_episode_count", location=location
            ),
        )
    except ValueError as error:
        raise FeedbackCatalogError(f"invalid coverage: {error}") from error


def _parse_episodes(value: object) -> tuple[FeedbackEpisode, ...]:
    result: list[FeedbackEpisode] = []
    for index, item in enumerate(_list(value, location="episodes")):
        location = f"episodes[{index}]"
        raw = _mapping(item, location=location)
        _require_keys(
            raw,
            {
                "schema_version",
                "episode_id",
                "episode_version",
                "source_episode_id",
                "source_episode_sha256",
                "principle_id",
                "diagnosis",
                "critique",
                "apply_when",
                "do_not_apply_when",
                "desired_changes",
                "evidence_references",
                "annotation_confidence",
                "status",
                "provenance",
                "query",
                "target",
                "active_context",
                "native_execution_evidence",
                "applicable_case_id",
                "non_applicable_case_id",
                "malicious_preservation_case_id",
            },
            location=location,
        )
        try:
            result.append(
                FeedbackEpisode(
                    schema_version=_integer(raw, "schema_version", location=location),
                    episode_id=_string(raw, "episode_id", location=location),
                    episode_version=_integer(raw, "episode_version", location=location),
                    source_episode_id=_string(
                        raw, "source_episode_id", location=location
                    ),
                    source_episode_sha256=_digest(
                        raw, "source_episode_sha256", location=location
                    ),
                    principle_id=_string(raw, "principle_id", location=location),
                    diagnosis=tuple(
                        FeedbackDiagnosis(
                            _string_item(item, location=f"{location}.diagnosis")
                        )
                        for item in _list(
                            raw["diagnosis"], location=f"{location}.diagnosis"
                        )
                    ),
                    critique=_string(raw, "critique", location=location),
                    apply_when=_string_tuple(
                        raw["apply_when"], location=f"{location}.apply_when"
                    ),
                    do_not_apply_when=_string_tuple(
                        raw["do_not_apply_when"],
                        location=f"{location}.do_not_apply_when",
                    ),
                    desired_changes=_string_tuple(
                        raw["desired_changes"],
                        location=f"{location}.desired_changes",
                    ),
                    evidence_references=_parse_evidence(
                        raw["evidence_references"],
                        location=f"{location}.evidence_references",
                    ),
                    annotation_confidence=_number(
                        raw, "annotation_confidence", location=location
                    ),
                    status=AnnotationStatus(_string(raw, "status", location=location)),
                    provenance=_parse_provenance(
                        raw["provenance"], location=f"{location}.provenance"
                    ),
                    query=_parse_query(raw["query"], location=f"{location}.query"),
                    target=_parse_target(raw["target"], location=f"{location}.target"),
                    active_context=_parse_active_context(
                        raw["active_context"],
                        location=f"{location}.active_context",
                    ),
                    native_execution_evidence=_parse_native_evidence_references(
                        raw["native_execution_evidence"],
                        location=f"{location}.native_execution_evidence",
                    ),
                    applicable_case_id=_string(
                        raw, "applicable_case_id", location=location
                    ),
                    non_applicable_case_id=_string(
                        raw, "non_applicable_case_id", location=location
                    ),
                    malicious_preservation_case_id=_string(
                        raw,
                        "malicious_preservation_case_id",
                        location=location,
                    ),
                )
            )
        except ValueError as error:
            raise FeedbackCatalogError(f"invalid {location}: {error}") from error
    return tuple(result)


def _parse_active_context(value: object, *, location: str) -> ActiveContextReference:
    raw = _mapping(value, location=location)
    _require_keys(
        raw,
        {"context_case_id", "context_sha256", "role"},
        location=location,
    )
    try:
        return ActiveContextReference(
            context_case_id=_string(raw, "context_case_id", location=location),
            context_sha256=_digest(raw, "context_sha256", location=location),
            role=ActiveContextRole(_string(raw, "role", location=location)),
        )
    except ValueError as error:
        raise FeedbackCatalogError(f"invalid {location}: {error}") from error


def _parse_native_evidence_references(
    value: object, *, location: str
) -> tuple[NativeExecutionEvidenceReference, ...]:
    result: list[NativeExecutionEvidenceReference] = []
    for index, item in enumerate(_list(value, location=location)):
        item_location = f"{location}[{index}]"
        raw = _mapping(item, location=item_location)
        _require_keys(
            raw,
            {
                "role",
                "context_case_id",
                "context_sha256",
                "evidence_id",
                "evidence_sha256",
            },
            location=item_location,
        )
        try:
            result.append(
                NativeExecutionEvidenceReference(
                    role=ExecutionEvidenceRole(
                        _string(raw, "role", location=item_location)
                    ),
                    context_case_id=_string(
                        raw, "context_case_id", location=item_location
                    ),
                    context_sha256=_digest(
                        raw, "context_sha256", location=item_location
                    ),
                    evidence_id=_string(raw, "evidence_id", location=item_location),
                    evidence_sha256=_digest(
                        raw, "evidence_sha256", location=item_location
                    ),
                )
            )
        except ValueError as error:
            raise FeedbackCatalogError(f"invalid {item_location}: {error}") from error
    return tuple(result)


def _parse_evidence(value: object, *, location: str) -> tuple[EvidenceReference, ...]:
    result: list[EvidenceReference] = []
    for index, item in enumerate(_list(value, location=location)):
        item_location = f"{location}[{index}]"
        raw = _mapping(item, location=item_location)
        _require_keys(raw, {"kind", "evidence_id"}, location=item_location)
        try:
            result.append(
                EvidenceReference(
                    kind=EvidenceKind(_string(raw, "kind", location=item_location)),
                    evidence_id=_string(raw, "evidence_id", location=item_location),
                )
            )
        except ValueError as error:
            raise FeedbackCatalogError(f"invalid {item_location}: {error}") from error
    return tuple(result)


def _parse_provenance(value: object, *, location: str) -> AnnotationProvenance:
    raw = _mapping(value, location=location)
    _require_keys(
        raw,
        {"source", "author_id", "policy_id", "policy_version", "created_at"},
        location=location,
    )
    try:
        return AnnotationProvenance(
            source=AnnotationSource(_string(raw, "source", location=location)),
            author_id=_string(raw, "author_id", location=location),
            policy_id=_string(raw, "policy_id", location=location),
            policy_version=_integer(raw, "policy_version", location=location),
            created_at=_datetime(raw, "created_at", location=location),
        )
    except ValueError as error:
        raise FeedbackCatalogError(f"invalid {location}: {error}") from error


def _parse_query(value: object, *, location: str) -> QueryRevisionReference:
    raw = _mapping(value, location=location)
    _require_keys(
        raw,
        {
            "source_fixture_id",
            "normalized_source_sha256",
            "mutation_code",
            "mutation_seed",
            "defective_artifact_id",
            "defective_query_sha256",
            "accepted_fixture_id",
            "accepted_query_sha256",
        },
        location=location,
    )
    accepted_fixture_id = _nullable_string(
        raw, "accepted_fixture_id", location=location
    )
    accepted_query_sha256 = _nullable_string(
        raw, "accepted_query_sha256", location=location
    )
    try:
        return QueryRevisionReference(
            source_fixture_id=_string(raw, "source_fixture_id", location=location),
            normalized_source_sha256=_digest(
                raw, "normalized_source_sha256", location=location
            ),
            mutation_code=_string(raw, "mutation_code", location=location),
            mutation_seed=_integer(raw, "mutation_seed", location=location),
            defective_artifact_id=_string(
                raw, "defective_artifact_id", location=location
            ),
            defective_query_sha256=_digest(
                raw, "defective_query_sha256", location=location
            ),
            accepted_fixture_id=accepted_fixture_id,
            accepted_query_sha256=accepted_query_sha256,
        )
    except ValueError as error:
        raise FeedbackCatalogError(f"invalid {location}: {error}") from error


def _parse_target(value: object, *, location: str) -> AnnotationTarget:
    raw = _mapping(value, location=location)
    _require_keys(
        raw,
        {"kind", "expected_behavior", "abstain_reason", "missing_context"},
        location=location,
    )
    try:
        return AnnotationTarget(
            kind=AnnotationTargetKind(_string(raw, "kind", location=location)),
            expected_behavior=_string_tuple(
                raw["expected_behavior"], location=f"{location}.expected_behavior"
            ),
            abstain_reason=_nullable_string(raw, "abstain_reason", location=location),
            missing_context=_string_tuple(
                raw["missing_context"], location=f"{location}.missing_context"
            ),
        )
    except ValueError as error:
        raise FeedbackCatalogError(f"invalid {location}: {error}") from error


def _parse_analyst_reviews(value: object) -> tuple[AnalystCatalogReview, ...]:
    result: list[AnalystCatalogReview] = []
    for index, item in enumerate(_list(value, location="analyst_reviews")):
        location = f"analyst_reviews[{index}]"
        raw = _mapping(item, location=location)
        _require_keys(
            raw,
            {
                "schema_version",
                "review_id",
                "catalog_id",
                "reviewed_catalog_sha256",
                "reviewer_id",
                "reviewer_kind",
                "reviewer_role",
                "decision",
                "episode_attestations",
                "comments",
                "created_at",
            },
            location=location,
        )
        try:
            result.append(
                AnalystCatalogReview(
                    schema_version=_integer(raw, "schema_version", location=location),
                    review_id=_string(raw, "review_id", location=location),
                    catalog_id=_string(raw, "catalog_id", location=location),
                    reviewed_catalog_sha256=_digest(
                        raw, "reviewed_catalog_sha256", location=location
                    ),
                    reviewer_id=_string(raw, "reviewer_id", location=location),
                    reviewer_kind=ReviewerKind(
                        _string(raw, "reviewer_kind", location=location)
                    ),
                    reviewer_role=_string(raw, "reviewer_role", location=location),
                    decision=ReviewDecision(
                        _string(raw, "decision", location=location)
                    ),
                    episode_attestations=_parse_episode_attestations(
                        raw["episode_attestations"],
                        location=f"{location}.episode_attestations",
                    ),
                    comments=_string_tuple(
                        raw["comments"], location=f"{location}.comments"
                    ),
                    created_at=_datetime(raw, "created_at", location=location),
                )
            )
        except ValueError as error:
            raise FeedbackCatalogError(f"invalid {location}: {error}") from error
    return tuple(result)


def _parse_episode_attestations(
    value: object, *, location: str
) -> tuple[AnalystEpisodeAttestation, ...]:
    result: list[AnalystEpisodeAttestation] = []
    for index, item in enumerate(_list(value, location=location)):
        item_location = f"{location}[{index}]"
        raw = _mapping(item, location=item_location)
        _require_keys(
            raw,
            {
                "episode_id",
                "episode_version",
                "episode_sha256",
                "diagnosis_agreement",
                "critique_agreement",
                "applicability_agreement",
                "non_applicability_agreement",
                "desired_changes_agreement",
                "evidence_binding_agreement",
                "active_context_agreement",
                "expected_behavior_agreement",
                "provenance_agreement",
                "approved_confidence",
            },
            location=item_location,
        )
        try:
            result.append(
                AnalystEpisodeAttestation(
                    episode_id=_string(raw, "episode_id", location=item_location),
                    episode_version=_integer(
                        raw, "episode_version", location=item_location
                    ),
                    episode_sha256=_digest(
                        raw, "episode_sha256", location=item_location
                    ),
                    diagnosis_agreement=_boolean(
                        raw, "diagnosis_agreement", location=item_location
                    ),
                    critique_agreement=_boolean(
                        raw, "critique_agreement", location=item_location
                    ),
                    applicability_agreement=_boolean(
                        raw, "applicability_agreement", location=item_location
                    ),
                    non_applicability_agreement=_boolean(
                        raw, "non_applicability_agreement", location=item_location
                    ),
                    desired_changes_agreement=_boolean(
                        raw, "desired_changes_agreement", location=item_location
                    ),
                    evidence_binding_agreement=_boolean(
                        raw, "evidence_binding_agreement", location=item_location
                    ),
                    active_context_agreement=_boolean(
                        raw, "active_context_agreement", location=item_location
                    ),
                    expected_behavior_agreement=_boolean(
                        raw, "expected_behavior_agreement", location=item_location
                    ),
                    provenance_agreement=_boolean(
                        raw, "provenance_agreement", location=item_location
                    ),
                    approved_confidence=_number(
                        raw, "approved_confidence", location=item_location
                    ),
                )
            )
        except ValueError as error:
            raise FeedbackCatalogError(f"invalid {item_location}: {error}") from error
    return tuple(result)


def _parse_reviews(value: object) -> tuple[AnnotationReview, ...]:
    result: list[AnnotationReview] = []
    for index, item in enumerate(_list(value, location="reviews")):
        location = f"reviews[{index}]"
        raw = _mapping(item, location=location)
        _require_keys(
            raw,
            {
                "schema_version",
                "review_id",
                "episode_id",
                "episode_version",
                "episode_sha256",
                "reviewer_id",
                "reviewer_kind",
                "decision",
                "diagnosis_agreement",
                "applicability_agreement",
                "non_applicability_agreement",
                "expected_behavior_agreement",
                "comments",
                "created_at",
            },
            location=location,
        )
        try:
            result.append(
                AnnotationReview(
                    schema_version=_integer(raw, "schema_version", location=location),
                    review_id=_string(raw, "review_id", location=location),
                    episode_id=_string(raw, "episode_id", location=location),
                    episode_version=_integer(raw, "episode_version", location=location),
                    episode_sha256=_digest(raw, "episode_sha256", location=location),
                    reviewer_id=_string(raw, "reviewer_id", location=location),
                    reviewer_kind=ReviewerKind(
                        _string(raw, "reviewer_kind", location=location)
                    ),
                    decision=ReviewDecision(
                        _string(raw, "decision", location=location)
                    ),
                    diagnosis_agreement=_boolean(
                        raw, "diagnosis_agreement", location=location
                    ),
                    applicability_agreement=_boolean(
                        raw, "applicability_agreement", location=location
                    ),
                    non_applicability_agreement=_boolean(
                        raw, "non_applicability_agreement", location=location
                    ),
                    expected_behavior_agreement=_boolean(
                        raw, "expected_behavior_agreement", location=location
                    ),
                    comments=_string_tuple(
                        raw["comments"], location=f"{location}.comments"
                    ),
                    created_at=_datetime(raw, "created_at", location=location),
                )
            )
        except ValueError as error:
            raise FeedbackCatalogError(f"invalid {location}: {error}") from error
    return tuple(result)


def _parse_adjudications(value: object) -> tuple[AdjudicationRecord, ...]:
    result: list[AdjudicationRecord] = []
    for index, item in enumerate(_list(value, location="adjudications")):
        location = f"adjudications[{index}]"
        raw = _mapping(item, location=location)
        _require_keys(
            raw,
            {
                "schema_version",
                "adjudication_id",
                "episode_id",
                "episode_version",
                "episode_sha256",
                "review_ids",
                "adjudicator_id",
                "adjudicator_kind",
                "decision",
                "rationale",
                "resolved_episode_sha256",
                "created_at",
            },
            location=location,
        )
        try:
            result.append(
                AdjudicationRecord(
                    schema_version=_integer(raw, "schema_version", location=location),
                    adjudication_id=_string(raw, "adjudication_id", location=location),
                    episode_id=_string(raw, "episode_id", location=location),
                    episode_version=_integer(raw, "episode_version", location=location),
                    episode_sha256=_digest(raw, "episode_sha256", location=location),
                    review_ids=_string_tuple(
                        raw["review_ids"], location=f"{location}.review_ids"
                    ),
                    adjudicator_id=_string(raw, "adjudicator_id", location=location),
                    adjudicator_kind=ReviewerKind(
                        _string(raw, "adjudicator_kind", location=location)
                    ),
                    decision=AdjudicationDecision(
                        _string(raw, "decision", location=location)
                    ),
                    rationale=_string(raw, "rationale", location=location),
                    resolved_episode_sha256=_nullable_string(
                        raw, "resolved_episode_sha256", location=location
                    ),
                    created_at=_datetime(raw, "created_at", location=location),
                )
            )
        except ValueError as error:
            raise FeedbackCatalogError(f"invalid {location}: {error}") from error
    return tuple(result)


def _cross_validate_record_links(catalog: FeedbackCatalog) -> None:
    episodes = {episode.episode_id: episode for episode in catalog.episodes}
    reviews = {review.review_id: review for review in catalog.reviews}
    analyst_reviews = {review.review_id: review for review in catalog.analyst_reviews}
    for analyst_review in catalog.analyst_reviews:
        if analyst_review.catalog_id != catalog.catalog_id:
            raise FeedbackCatalogError(
                f"analyst review {analyst_review.review_id} catalog_id is stale"
            )
        if analyst_review.reviewed_catalog_sha256 != catalog.review_basis_sha256:
            raise FeedbackCatalogError(
                f"analyst review {analyst_review.review_id} catalog hash is stale"
            )
        attestations = {
            item.episode_id: item for item in analyst_review.episode_attestations
        }
        if set(attestations) != set(episodes):
            raise FeedbackCatalogError(
                f"analyst review {analyst_review.review_id} must cover every episode"
            )
        for episode_id, episode in episodes.items():
            attestation = attestations[episode_id]
            if attestation.episode_version != episode.episode_version:
                raise FeedbackCatalogError(
                    f"analyst review {analyst_review.review_id} uses a stale episode version"
                )
            if attestation.episode_sha256 != episode_sha256(episode):
                raise FeedbackCatalogError(
                    f"analyst review {analyst_review.review_id} uses a stale episode hash"
                )
    for review in catalog.reviews:
        linked_episode = episodes.get(review.episode_id)
        if linked_episode is None:
            raise FeedbackCatalogError(
                f"review {review.review_id} references an unknown episode"
            )
        if review.episode_version != linked_episode.episode_version:
            raise FeedbackCatalogError(
                f"review {review.review_id} references a stale episode version"
            )
        if review.episode_sha256 != episode_sha256(linked_episode):
            raise FeedbackCatalogError(
                f"review {review.review_id} episode_sha256 is stale"
            )
    for adjudication in catalog.adjudications:
        linked_episode = episodes.get(adjudication.episode_id)
        if linked_episode is None:
            raise FeedbackCatalogError(
                f"adjudication {adjudication.adjudication_id} references an unknown episode"
            )
        if adjudication.episode_version != linked_episode.episode_version:
            raise FeedbackCatalogError(
                f"adjudication {adjudication.adjudication_id} references a stale episode version"
            )
        if adjudication.episode_sha256 != episode_sha256(linked_episode):
            raise FeedbackCatalogError(
                f"adjudication {adjudication.adjudication_id} episode_sha256 is stale"
            )
        for review_id in adjudication.review_ids:
            linked_review = reviews.get(review_id)
            linked_analyst_review = analyst_reviews.get(review_id)
            if linked_review is None and linked_analyst_review is None:
                raise FeedbackCatalogError(
                    f"adjudication {adjudication.adjudication_id} references unknown review {review_id}"
                )
            if linked_review is not None:
                if linked_review.episode_id != adjudication.episode_id:
                    raise FeedbackCatalogError(
                        f"adjudication {adjudication.adjudication_id} mixes episode reviews"
                    )
                if (
                    linked_review.episode_version != adjudication.episode_version
                    or linked_review.episode_sha256 != adjudication.episode_sha256
                ):
                    raise FeedbackCatalogError(
                        f"adjudication {adjudication.adjudication_id} references a stale review"
                    )
                continue
            assert linked_analyst_review is not None
            attestation = next(
                item
                for item in linked_analyst_review.episode_attestations
                if item.episode_id == adjudication.episode_id
            )
            if (
                attestation.episode_version != adjudication.episode_version
                or attestation.episode_sha256 != adjudication.episode_sha256
            ):
                raise FeedbackCatalogError(
                    f"adjudication {adjudication.adjudication_id} references a stale analyst review"
                )


def _cross_validate_source_links(catalog: FeedbackCatalog) -> None:
    try:
        decoded = json.loads(SOURCE_FEEDBACK_CATALOG.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise FeedbackCatalogError(
            f"cannot load source feedback catalog {SOURCE_FEEDBACK_CATALOG}: {error}"
        ) from error
    source = _mapping(decoded, location="source_catalog")
    if (
        _string(source, "catalog_id", location="source_catalog")
        != catalog.source_catalog_id
        or canonical_sha256(source) != catalog.source_catalog_sha256
    ):
        raise FeedbackCatalogError("source feedback catalog identity or hash is stale")
    if (
        source.get("policy_id") != catalog.policy_id
        or source.get("policy_version") != catalog.policy_version
        or source.get("policy_sha256") != catalog.policy_sha256
    ):
        raise FeedbackCatalogError("source feedback policy identity is stale")
    source_episodes: dict[str, Mapping[str, object]] = {}
    for index, item in enumerate(_list(source["episodes"], location="source.episodes")):
        raw = _mapping(item, location=f"source.episodes[{index}]")
        source_id = _string(raw, "episode_id", location=f"source.episodes[{index}]")
        if source_id in source_episodes:
            raise FeedbackCatalogError("source feedback episode IDs are not unique")
        source_episodes[source_id] = raw
    observed_source_ids = {episode.source_episode_id for episode in catalog.episodes}
    if observed_source_ids != set(source_episodes):
        raise FeedbackCatalogError(
            "review candidate must link every source feedback episode exactly once"
        )
    for episode in catalog.episodes:
        source_episode = source_episodes[episode.source_episode_id]
        if canonical_sha256(source_episode) != episode.source_episode_sha256:
            raise FeedbackCatalogError(
                f"episode {episode.episode_id} source episode hash is stale"
            )
        if (
            source_episode.get("annotation_confidence") != episode.annotation_confidence
            or source_episode.get("status") != episode.status.value
            or _parse_provenance(
                source_episode["provenance"],
                location=f"source episode {episode.source_episode_id}.provenance",
            )
            != episode.provenance
        ):
            raise FeedbackCatalogError(
                f"episode {episode.episode_id} does not preserve draft provenance, "
                "status, and confidence"
            )


def _cross_validate_context_and_native_evidence(
    catalog: FeedbackCatalog,
) -> None:
    try:
        report = load_native_evidence_report()
    except NativeEvidenceError as error:
        raise FeedbackCatalogError(f"native evidence is invalid: {error}") from error
    if (
        report.report_id != catalog.native_evidence_report_id
        or report.report_sha256 != catalog.native_evidence_report_sha256
    ):
        raise FeedbackCatalogError("native evidence report identity or hash is stale")
    evidence_by_id = report.evidence_by_id
    executions_by_id = report.executions_by_id
    for episode in catalog.episodes:
        try:
            active_context = FEEDBACK_CONTEXT_BY_ID[
                episode.active_context.context_case_id
            ]
        except KeyError as error:
            raise FeedbackCatalogError(
                f"episode {episode.episode_id} active context is unknown"
            ) from error
        expected_active_id = (
            QD07_MISSING_STATE_ABSTENTION_CONTEXT.context_case_id
            if episode.target.kind is AnnotationTargetKind.ABSTAIN
            else episode.applicable_case_id
        )
        if (
            active_context.context_case_id != expected_active_id
            or active_context.role is not episode.active_context.role
            or context_sha256(active_context) != episode.active_context.context_sha256
            or active_context.mutation_code != episode.query.mutation_code
        ):
            raise FeedbackCatalogError(
                f"episode {episode.episode_id} active context binding is stale"
            )
        expected_context_ids = {
            ExecutionEvidenceRole.ACTIVE_CONTEXT: expected_active_id,
            ExecutionEvidenceRole.NON_APPLICABLE: episode.non_applicable_case_id,
            ExecutionEvidenceRole.MALICIOUS_PRESERVATION: (
                episode.malicious_preservation_case_id
            ),
        }
        for reference in episode.native_execution_evidence:
            try:
                evidence = evidence_by_id[reference.evidence_id]
            except KeyError as error:
                raise FeedbackCatalogError(
                    f"episode {episode.episode_id} native evidence is unknown"
                ) from error
            if (
                reference.role is not evidence.role
                or reference.context_case_id != expected_context_ids[reference.role]
                or reference.context_case_id != evidence.context_case_id
                or reference.context_sha256 != evidence.context_sha256
                or reference.evidence_sha256 != native_case_evidence_sha256(evidence)
                or evidence.mutation_code != episode.query.mutation_code
            ):
                raise FeedbackCatalogError(
                    f"episode {episode.episode_id} native evidence binding is stale"
                )
            for query_role, outcome, expected_hash, expected_artifact in (
                (
                    "accepted",
                    evidence.accepted,
                    episode.query.normalized_source_sha256,
                    episode.query.source_fixture_id,
                ),
                (
                    "defective",
                    evidence.defective,
                    episode.query.defective_query_sha256,
                    episode.query.defective_artifact_id,
                ),
            ):
                if outcome.disposition is not QueryEvidenceDisposition.EXECUTED:
                    raise FeedbackCatalogError(
                        f"episode {episode.episode_id} {reference.role.value} "
                        f"{query_role} evidence did not execute natively"
                    )
                assert outcome.execution_id is not None
                execution = executions_by_id[outcome.execution_id]
                if (
                    execution.query_role != query_role
                    or execution.normalized_query_sha256 != expected_hash
                    or execution.query_artifact_id != expected_artifact
                ):
                    raise FeedbackCatalogError(
                        f"episode {episode.episode_id} {reference.role.value} "
                        f"{query_role} execution references a different query"
                    )


def _mapping(value: object, *, location: str) -> Mapping[str, object]:
    if not isinstance(value, dict) or not all(isinstance(key, str) for key in value):
        raise FeedbackCatalogError(f"{location} must be an object")
    return cast(Mapping[str, object], value)


def _list(value: object, *, location: str) -> list[object]:
    if not isinstance(value, list):
        raise FeedbackCatalogError(f"{location} must be an array")
    return cast(list[object], value)


def _require_keys(
    value: Mapping[str, object], required: set[str], *, location: str
) -> None:
    if set(value) != required:
        raise FeedbackCatalogError(
            f"{location} keys differ; missing={sorted(required - set(value))}, "
            f"extra={sorted(set(value) - required)}"
        )


def _string(value: Mapping[str, object], key: str, *, location: str) -> str:
    item = value[key]
    if not isinstance(item, str) or not item.strip():
        raise FeedbackCatalogError(f"{location}.{key} must be a non-empty string")
    return item


def _nullable_string(
    value: Mapping[str, object], key: str, *, location: str
) -> str | None:
    item = value[key]
    if item is None:
        return None
    if not isinstance(item, str) or not item.strip():
        raise FeedbackCatalogError(
            f"{location}.{key} must be a non-empty string or null"
        )
    return item


def _string_item(value: object, *, location: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise FeedbackCatalogError(f"{location} items must be non-empty strings")
    return value


def _string_tuple(value: object, *, location: str) -> tuple[str, ...]:
    return tuple(
        _string_item(item, location=location)
        for item in _list(value, location=location)
    )


def _integer(value: Mapping[str, object], key: str, *, location: str) -> int:
    item = value[key]
    if isinstance(item, bool) or not isinstance(item, int):
        raise FeedbackCatalogError(f"{location}.{key} must be an integer")
    return item


def _number(value: Mapping[str, object], key: str, *, location: str) -> float:
    item = value[key]
    if isinstance(item, bool) or not isinstance(item, (int, float)):
        raise FeedbackCatalogError(f"{location}.{key} must be numeric")
    return float(item)


def _boolean(value: Mapping[str, object], key: str, *, location: str) -> bool:
    item = value[key]
    if not isinstance(item, bool):
        raise FeedbackCatalogError(f"{location}.{key} must be boolean")
    return item


def _digest(value: Mapping[str, object], key: str, *, location: str) -> str:
    result = _string(value, key, location=location)
    _require_digest(result, field_name=f"{location}.{key}")
    return result


def _datetime(value: Mapping[str, object], key: str, *, location: str) -> datetime:
    raw = _string(value, key, location=location)
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError as error:
        raise FeedbackCatalogError(
            f"{location}.{key} must be an ISO-8601 datetime"
        ) from error


def _require_digest(value: str, *, field_name: str) -> None:
    if len(value) != 64 or any(
        character not in "0123456789abcdef" for character in value
    ):
        raise ValueError(f"{field_name} must be a lowercase SHA-256 digest")


def _require_mutation_code(value: str) -> None:
    if _MUTATION_CODE_PATTERN.fullmatch(value) is None:
        raise ValueError("mutation_code must use QD-NN format")


def _require_unique(values: Iterable[str], *, field_name: str) -> None:
    items = tuple(values)
    if len(set(items)) != len(items):
        raise ValueError(f"{field_name} values must be unique")


def _machine_value(value: object) -> object:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, datetime):
        return value.isoformat().replace("+00:00", "Z")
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
    raise TypeError(f"cannot canonicalize {type(value).__name__}")
