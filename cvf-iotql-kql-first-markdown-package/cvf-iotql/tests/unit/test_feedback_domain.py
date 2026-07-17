"""Typed feedback, abstention, review, and adjudication invariants."""

from dataclasses import replace
from datetime import UTC, datetime

import pytest

from cvf_iotql.domain import (
    AdjudicationDecision,
    AdjudicationRecord,
    AnnotationReview,
    AnnotationSource,
    AnnotationStatus,
    AnnotationTarget,
    AnnotationTargetKind,
    ReviewDecision,
    ReviewerKind,
)
from cvf_iotql.feedback import episode_sha256, load_feedback_catalog

NOW = datetime(2026, 7, 17, 12, 0, tzinfo=UTC)


def test_feedback_requires_explicit_non_applicability_and_evidence() -> None:
    episode = load_feedback_catalog().episodes[0]

    with pytest.raises(
        ValueError, match="do_not_apply_when must contain at least one item"
    ):
        replace(episode, do_not_apply_when=())
    with pytest.raises(
        ValueError, match="evidence_references must contain at least one item"
    ):
        replace(episode, evidence_references=())


def test_abstention_cannot_contain_an_accepted_query() -> None:
    catalog = load_feedback_catalog()
    abstention = next(
        episode
        for episode in catalog.episodes
        if episode.target.kind is AnnotationTargetKind.ABSTAIN
    )

    with pytest.raises(ValueError, match="cannot contain an accepted query"):
        replace(
            abstention,
            query=replace(
                abstention.query,
                accepted_fixture_id=abstention.query.source_fixture_id,
                accepted_query_sha256=abstention.query.normalized_source_sha256,
            ),
        )


def test_corrected_target_rejects_abstention_fields() -> None:
    with pytest.raises(ValueError, match="cannot contain abstention fields"):
        AnnotationTarget(
            kind=AnnotationTargetKind.CORRECTED_QUERY,
            expected_behavior=("preserve intended behavior",),
            abstain_reason="context is missing",
            missing_context=("state is unavailable",),
        )


def test_llm_draft_cannot_claim_final_status() -> None:
    episode = load_feedback_catalog().episodes[0]

    with pytest.raises(ValueError, match="cannot claim an adjudicated final status"):
        replace(episode, status=AnnotationStatus.ACCEPTED)


def test_non_accepting_review_requires_a_comment() -> None:
    episode = load_feedback_catalog().episodes[0]

    with pytest.raises(ValueError, match="requires a comment"):
        AnnotationReview(
            schema_version=1,
            review_id="review-request-changes-v1",
            episode_id=episode.episode_id,
            episode_version=episode.episode_version,
            episode_sha256=episode_sha256(episode),
            reviewer_id="reviewer-human-a",
            reviewer_kind=ReviewerKind.HUMAN,
            decision=ReviewDecision.REQUEST_CHANGES,
            diagnosis_agreement=True,
            applicability_agreement=False,
            non_applicability_agreement=True,
            expected_behavior_agreement=True,
            comments=(),
            created_at=NOW,
        )


def test_revision_adjudication_requires_a_new_episode_hash() -> None:
    episode = load_feedback_catalog().episodes[0]
    digest = episode_sha256(episode)

    with pytest.raises(ValueError, match="must differ"):
        AdjudicationRecord(
            schema_version=1,
            adjudication_id="adjudication-revise-v1",
            episode_id=episode.episode_id,
            episode_version=episode.episode_version,
            episode_sha256=digest,
            review_ids=("review-a", "review-b"),
            adjudicator_id="reviewer-human-c",
            adjudicator_kind=ReviewerKind.HUMAN,
            decision=AdjudicationDecision.REVISE,
            rationale="The scope needs a material revision.",
            resolved_episode_sha256=digest,
            created_at=NOW,
        )


def test_human_authorship_is_a_distinct_provenance_value() -> None:
    episode = load_feedback_catalog().episodes[0]

    human = replace(
        episode.provenance,
        source=AnnotationSource.HUMAN_AUTHORED,
        author_id="analyst-human-a",
    )

    assert human.source is AnnotationSource.HUMAN_AUTHORED
    assert human != episode.provenance
