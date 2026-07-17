"""Build exact human-review records without mutating draft episode provenance."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime

from cvf_iotql.domain import (
    AnalystCatalogReview,
    AnalystEpisodeAttestation,
    ReviewDecision,
    ReviewerKind,
)
from cvf_iotql.feedback.catalog import FeedbackCatalog, episode_sha256

_AGREEMENT_FIELDS = (
    "diagnosis_agreement",
    "critique_agreement",
    "applicability_agreement",
    "non_applicability_agreement",
    "desired_changes_agreement",
    "evidence_binding_agreement",
    "active_context_agreement",
    "expected_behavior_agreement",
    "provenance_agreement",
)


def build_analyst_catalog_review(
    catalog: FeedbackCatalog,
    *,
    review_id: str,
    reviewer_id: str,
    reviewer_role: str,
    decision: ReviewDecision,
    approved_confidence: float,
    comments: tuple[str, ...],
    created_at: datetime,
    agreement_overrides: Mapping[str, bool] | None = None,
) -> AnalystCatalogReview:
    """Bind one reviewer decision to the complete immutable candidate catalog."""
    overrides = dict(agreement_overrides or {})
    unknown = set(overrides) - set(_AGREEMENT_FIELDS)
    if unknown:
        raise ValueError(f"unknown analyst agreement fields: {sorted(unknown)}")
    agreements = {
        field_name: overrides.get(field_name, True) for field_name in _AGREEMENT_FIELDS
    }
    attestations = tuple(
        AnalystEpisodeAttestation(
            episode_id=episode.episode_id,
            episode_version=episode.episode_version,
            episode_sha256=episode_sha256(episode),
            approved_confidence=approved_confidence,
            **agreements,
        )
        for episode in catalog.episodes
    )
    return AnalystCatalogReview(
        schema_version=1,
        review_id=review_id,
        catalog_id=catalog.catalog_id,
        reviewed_catalog_sha256=catalog.review_basis_sha256,
        reviewer_id=reviewer_id,
        reviewer_kind=ReviewerKind.HUMAN,
        reviewer_role=reviewer_role,
        decision=decision,
        episode_attestations=attestations,
        comments=comments,
        created_at=created_at,
    )


def analyst_review_payload(review: AnalystCatalogReview) -> Mapping[str, object]:
    """Return the exact JSON object stored under ``analyst_reviews``."""
    return {
        "schema_version": review.schema_version,
        "review_id": review.review_id,
        "catalog_id": review.catalog_id,
        "reviewed_catalog_sha256": review.reviewed_catalog_sha256,
        "reviewer_id": review.reviewer_id,
        "reviewer_kind": review.reviewer_kind.value,
        "reviewer_role": review.reviewer_role,
        "decision": review.decision.value,
        "episode_attestations": [
            {
                "episode_id": item.episode_id,
                "episode_version": item.episode_version,
                "episode_sha256": item.episode_sha256,
                "diagnosis_agreement": item.diagnosis_agreement,
                "critique_agreement": item.critique_agreement,
                "applicability_agreement": item.applicability_agreement,
                "non_applicability_agreement": (item.non_applicability_agreement),
                "desired_changes_agreement": item.desired_changes_agreement,
                "evidence_binding_agreement": item.evidence_binding_agreement,
                "active_context_agreement": item.active_context_agreement,
                "expected_behavior_agreement": item.expected_behavior_agreement,
                "provenance_agreement": item.provenance_agreement,
                "approved_confidence": item.approved_confidence,
            }
            for item in review.episode_attestations
        ],
        "comments": list(review.comments),
        "created_at": review.created_at.isoformat(timespec="seconds").replace(
            "+00:00", "Z"
        ),
    }
