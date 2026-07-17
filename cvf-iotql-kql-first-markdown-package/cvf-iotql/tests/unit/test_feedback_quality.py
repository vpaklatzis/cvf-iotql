"""Feedback machine-quality, human-review, and adjudication gate tests."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime

from cvf_iotql.domain import (
    AdjudicationDecision,
    AdjudicationRecord,
    AnnotationReview,
    AnnotationSource,
    AnnotationStatus,
    EvidenceKind,
    EvidenceReference,
    FeedbackEpisode,
    ReviewDecision,
    ReviewerKind,
)
from cvf_iotql.feedback import (
    EpisodeQualityReport,
    FeedbackCatalog,
    MutationCoverageDisposition,
    QualityCode,
    QualityGate,
    episode_sha256,
    evaluate_feedback_catalog,
    load_feedback_catalog,
    load_feedback_policy,
    resolve_requested_mutations,
)

NOW = datetime(2026, 7, 17, 13, 0, tzinfo=UTC)


def _accepted_episode() -> FeedbackEpisode:
    draft = load_feedback_catalog().episodes[0]
    return replace(
        draft,
        annotation_confidence=0.8,
        status=AnnotationStatus.ACCEPTED,
        provenance=replace(
            draft.provenance,
            source=AnnotationSource.HUMAN_AUTHORED,
            author_id="analyst-human-author",
        ),
    )


def _review(
    episode: FeedbackEpisode,
    *,
    review_id: str,
    reviewer_id: str,
    decision: ReviewDecision = ReviewDecision.ACCEPT,
    reviewer_kind: ReviewerKind = ReviewerKind.HUMAN,
) -> AnnotationReview:
    accepted = decision is ReviewDecision.ACCEPT
    return AnnotationReview(
        schema_version=1,
        review_id=review_id,
        episode_id=episode.episode_id,
        episode_version=episode.episode_version,
        episode_sha256=episode_sha256(episode),
        reviewer_id=reviewer_id,
        reviewer_kind=reviewer_kind,
        decision=decision,
        diagnosis_agreement=True,
        applicability_agreement=accepted,
        non_applicability_agreement=True,
        expected_behavior_agreement=True,
        comments=() if accepted else ("Applicability scope needs review.",),
        created_at=NOW,
    )


def _catalog_with(
    episode: FeedbackEpisode,
    *,
    reviews: tuple[AnnotationReview, ...] = (),
    adjudications: tuple[AdjudicationRecord, ...] = (),
) -> FeedbackCatalog:
    catalog = load_feedback_catalog()
    episodes = tuple(
        episode if item.episode_id == episode.episode_id else item
        for item in catalog.episodes
    )
    return replace(
        catalog,
        episodes=episodes,
        reviews=reviews,
        adjudications=adjudications,
    )


def _episode_report(catalog: FeedbackCatalog, episode_id: str) -> EpisodeQualityReport:
    report = evaluate_feedback_catalog(catalog, load_feedback_policy())
    return next(
        item for item in report.episode_reports if item.episode_id == episode_id
    )


def test_drafts_expose_every_release_blocker_without_failing_machine_quality() -> None:
    report = evaluate_feedback_catalog(load_feedback_catalog(), load_feedback_policy())
    expected = {
        QualityCode.HUMAN_AUTHORSHIP_REQUIRED,
        QualityCode.STATUS_NOT_ACCEPTED,
        QualityCode.CONFIDENCE_BELOW_MINIMUM,
        QualityCode.INDEPENDENT_REVIEWS_MISSING,
    }

    for episode_report in report.episode_reports:
        assert episode_report.machine_quality_passed
        assert not episode_report.release_eligible
        assert {issue.code for issue in episode_report.issues} == expected
        assert {issue.gate for issue in episode_report.issues} == {QualityGate.RELEASE}


def test_two_independent_accepting_human_reviews_make_episode_release_eligible() -> (
    None
):
    episode = _accepted_episode()
    reviews = (
        _review(
            episode,
            review_id="review-human-a-v1",
            reviewer_id="analyst-human-reviewer-a",
        ),
        _review(
            episode,
            review_id="review-human-b-v1",
            reviewer_id="analyst-human-reviewer-b",
        ),
    )

    catalog = _catalog_with(episode, reviews=reviews)
    catalog_report = evaluate_feedback_catalog(catalog, load_feedback_policy())
    report = next(
        item
        for item in catalog_report.episode_reports
        if item.episode_id == episode.episode_id
    )
    resolution = resolve_requested_mutations(
        catalog, catalog_report, (episode.query.mutation_code,)
    )

    assert report.machine_quality_passed
    assert report.release_eligible
    assert report.issues == ()
    assert resolution[0].disposition is (MutationCoverageDisposition.APPROVED_EPISODE)
    assert resolution[0].approved_episode_ids == (episode.episode_id,)
    assert resolution[0].deferral is None


def test_automated_reviews_never_satisfy_human_release_gate() -> None:
    episode = _accepted_episode()
    reviews = (
        _review(
            episode,
            review_id="review-automated-a-v1",
            reviewer_id="automated-check-a",
            reviewer_kind=ReviewerKind.AUTOMATED,
        ),
        _review(
            episode,
            review_id="review-automated-b-v1",
            reviewer_id="automated-check-b",
            reviewer_kind=ReviewerKind.AUTOMATED,
        ),
    )

    report = _episode_report(
        _catalog_with(episode, reviews=reviews), episode.episode_id
    )

    assert not report.release_eligible
    assert QualityCode.INDEPENDENT_REVIEWS_MISSING in {
        issue.code for issue in report.issues
    }


def test_two_records_from_one_human_are_not_independent_reviews() -> None:
    episode = _accepted_episode()
    reviews = (
        _review(
            episode,
            review_id="review-same-human-a-v1",
            reviewer_id="analyst-human-reviewer-a",
        ),
        _review(
            episode,
            review_id="review-same-human-b-v1",
            reviewer_id="analyst-human-reviewer-a",
        ),
    )

    report = _episode_report(
        _catalog_with(episode, reviews=reviews), episode.episode_id
    )

    assert not report.release_eligible
    assert QualityCode.INDEPENDENT_REVIEWS_MISSING in {
        issue.code for issue in report.issues
    }


def test_independent_human_adjudication_resolves_conflicting_reviews() -> None:
    episode = _accepted_episode()
    reviews = (
        _review(
            episode,
            review_id="review-conflict-a-v1",
            reviewer_id="analyst-human-reviewer-a",
        ),
        _review(
            episode,
            review_id="review-conflict-b-v1",
            reviewer_id="analyst-human-reviewer-b",
            decision=ReviewDecision.REQUEST_CHANGES,
        ),
    )
    adjudication = AdjudicationRecord(
        schema_version=1,
        adjudication_id="adjudication-human-c-v1",
        episode_id=episode.episode_id,
        episode_version=episode.episode_version,
        episode_sha256=episode_sha256(episode),
        review_ids=tuple(review.review_id for review in reviews),
        adjudicator_id="analyst-human-adjudicator-c",
        adjudicator_kind=ReviewerKind.HUMAN,
        decision=AdjudicationDecision.ACCEPT,
        rationale="The frozen scope and preservation behavior resolve the objection.",
        resolved_episode_sha256=None,
        created_at=NOW,
    )

    report = _episode_report(
        _catalog_with(
            episode,
            reviews=reviews,
            adjudications=(adjudication,),
        ),
        episode.episode_id,
    )

    assert report.release_eligible
    assert report.issues == ()


def test_automated_adjudication_cannot_resolve_human_review_conflict() -> None:
    episode = _accepted_episode()
    reviews = (
        _review(
            episode,
            review_id="review-auto-adjudication-a-v1",
            reviewer_id="analyst-human-reviewer-a",
        ),
        _review(
            episode,
            review_id="review-auto-adjudication-b-v1",
            reviewer_id="analyst-human-reviewer-b",
            decision=ReviewDecision.REJECT,
        ),
    )
    adjudication = AdjudicationRecord(
        schema_version=1,
        adjudication_id="adjudication-automated-v1",
        episode_id=episode.episode_id,
        episode_version=episode.episode_version,
        episode_sha256=episode_sha256(episode),
        review_ids=tuple(review.review_id for review in reviews),
        adjudicator_id="automated-adjudicator",
        adjudicator_kind=ReviewerKind.AUTOMATED,
        decision=AdjudicationDecision.ACCEPT,
        rationale="Automated output cannot supply human adjudication.",
        resolved_episode_sha256=None,
        created_at=NOW,
    )

    report = _episode_report(
        _catalog_with(
            episode,
            reviews=reviews,
            adjudications=(adjudication,),
        ),
        episode.episode_id,
    )

    assert not report.release_eligible
    assert {issue.code for issue in report.issues} == {
        QualityCode.HUMAN_ADJUDICATOR_REQUIRED
    }


def test_machine_gate_rejects_tampered_hash_missing_evidence_and_private_text() -> None:
    base = load_feedback_catalog().episodes[0]
    variants = (
        (
            replace(
                base,
                query=replace(base.query, normalized_source_sha256="f" * 64),
            ),
            QualityCode.SOURCE_HASH_MISMATCH,
        ),
        (
            replace(
                base,
                evidence_references=tuple(
                    item
                    for item in base.evidence_references
                    if item.kind is not EvidenceKind.MUTATION
                ),
            ),
            QualityCode.EVIDENCE_MISSING,
        ),
        (
            replace(base, critique=f"{base.critique} Refer to label-private."),
            QualityCode.PRIVATE_CONTENT,
        ),
        (
            replace(
                base,
                evidence_references=(
                    *base.evidence_references,
                    EvidenceReference(
                        kind=EvidenceKind.CONTEXT_CASE,
                        evidence_id="case-not-in-public-catalog",
                    ),
                ),
            ),
            QualityCode.EVIDENCE_UNKNOWN,
        ),
    )

    for episode, expected_code in variants:
        report = _episode_report(_catalog_with(episode), episode.episode_id)
        assert not report.machine_quality_passed
        assert not report.release_eligible
        assert expected_code in {issue.code for issue in report.issues}


def test_machine_gate_rejects_private_review_comments() -> None:
    episode = _accepted_episode()
    review = _review(
        episode,
        review_id="review-private-comment-v1",
        reviewer_id="analyst-human-reviewer-a",
    )
    review = replace(review, comments=("Consult label-private before approval.",))
    catalog = _catalog_with(episode, reviews=(review,))

    report = evaluate_feedback_catalog(catalog, load_feedback_policy())

    assert not report.all_machine_quality_passed
    assert any(
        issue.code is QualityCode.PRIVATE_CONTENT
        and issue.episode_id == episode.episode_id
        for issue in report.catalog_issues
    )


def test_machine_gate_rejects_modified_deferral_metadata() -> None:
    catalog = load_feedback_catalog()
    deferred = catalog.coverage.deferred_mutation_codes[0]
    coverage = replace(
        catalog.coverage,
        deferred_mutation_codes=(
            replace(deferred, reason="An unapproved replacement rationale."),
        ),
    )

    report = evaluate_feedback_catalog(
        replace(catalog, coverage=coverage), load_feedback_policy()
    )

    assert not report.all_machine_quality_passed
    assert QualityCode.CATALOG_COVERAGE_MISMATCH in {
        issue.code for issue in report.catalog_issues
    }
