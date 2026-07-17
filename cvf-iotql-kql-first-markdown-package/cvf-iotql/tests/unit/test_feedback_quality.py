"""Feedback machine-quality, human-review, and adjudication gate tests."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime

from cvf_iotql.domain import (
    AdjudicationDecision,
    AdjudicationRecord,
    AnalystCatalogReview,
    EvidenceKind,
    EvidenceReference,
    FeedbackEpisode,
    ReviewDecision,
    ReviewerKind,
)
from cvf_iotql.feedback import (
    FIRST_REVIEW_FEEDBACK_CATALOG,
    REVIEW_CANDIDATE_FEEDBACK_CATALOG,
    EpisodeQualityReport,
    FeedbackCatalog,
    MutationCoverageDisposition,
    QualityCode,
    QualityGate,
    build_analyst_catalog_review,
    episode_sha256,
    evaluate_feedback_catalog,
    load_feedback_catalog,
    load_feedback_policy,
    resolve_requested_mutations,
)

NOW = datetime(2026, 7, 17, 13, 0, tzinfo=UTC)


def _review(
    catalog: FeedbackCatalog,
    *,
    review_id: str,
    reviewer_id: str,
    decision: ReviewDecision = ReviewDecision.ACCEPT,
    reviewer_kind: ReviewerKind = ReviewerKind.HUMAN,
) -> AnalystCatalogReview:
    review = build_analyst_catalog_review(
        catalog,
        review_id=review_id,
        reviewer_id=reviewer_id,
        reviewer_role="SOC Analyst",
        decision=decision,
        approved_confidence=0.8,
        comments=(
            ()
            if decision is ReviewDecision.ACCEPT
            else ("Applicability scope needs review.",)
        ),
        created_at=NOW,
        agreement_overrides=(
            None
            if decision is ReviewDecision.ACCEPT
            else {"applicability_agreement": False}
        ),
    )
    return replace(review, reviewer_kind=reviewer_kind)


def _catalog_with(
    episode: FeedbackEpisode,
    *,
    reviews: tuple[AnalystCatalogReview, ...] = (),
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
        analyst_reviews=reviews,
        adjudications=adjudications,
    )


def _episode_report(catalog: FeedbackCatalog, episode_id: str) -> EpisodeQualityReport:
    report = evaluate_feedback_catalog(catalog, load_feedback_policy())
    return next(
        item for item in report.episode_reports if item.episode_id == episode_id
    )


def test_primary_review_leaves_only_the_independent_review_gate_open() -> None:
    report = evaluate_feedback_catalog(
        load_feedback_catalog(FIRST_REVIEW_FEEDBACK_CATALOG),
        load_feedback_policy(),
    )

    for episode_report in report.episode_reports:
        assert episode_report.machine_quality_passed
        assert not episode_report.release_eligible
        assert {issue.code for issue in episode_report.issues} == {
            QualityCode.INDEPENDENT_REVIEWS_MISSING
        }
        assert {issue.gate for issue in episode_report.issues} == {QualityGate.RELEASE}


def test_committed_independent_reviews_close_every_release_gate() -> None:
    report = evaluate_feedback_catalog(load_feedback_catalog(), load_feedback_policy())

    assert report.machine_pass_count == report.episode_count == 7
    assert report.release_ready_count == report.episode_count
    assert report.all_machine_quality_passed
    assert report.all_release_ready
    assert all(not episode_report.issues for episode_report in report.episode_reports)


def test_immutable_candidate_exposes_every_unreviewed_release_blocker() -> None:
    report = evaluate_feedback_catalog(
        load_feedback_catalog(REVIEW_CANDIDATE_FEEDBACK_CATALOG),
        load_feedback_policy(),
    )
    expected = {
        QualityCode.HUMAN_AUTHORSHIP_REQUIRED,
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
    catalog = load_feedback_catalog()
    episode = catalog.episodes[0]
    reviews = (
        _review(
            catalog,
            review_id="review-human-a-v1",
            reviewer_id="analyst-human-reviewer-a",
        ),
        _review(
            catalog,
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
    assert catalog.episodes[0].provenance == episode.provenance
    assert catalog.episodes[0].annotation_confidence == 0.4
    assert catalog.episodes[0].status.value == "needs_human_review"


def test_one_structured_human_review_does_not_close_independent_gate() -> None:
    catalog = load_feedback_catalog()
    episode = catalog.episodes[0]
    review = _review(
        catalog,
        review_id="review-human-only-v1",
        reviewer_id="analyst-human-reviewer-a",
    )

    report = _episode_report(
        _catalog_with(episode, reviews=(review,)), episode.episode_id
    )

    assert not report.release_eligible
    assert {issue.code for issue in report.issues} == {
        QualityCode.INDEPENDENT_REVIEWS_MISSING
    }


def test_automated_reviews_never_satisfy_human_release_gate() -> None:
    catalog = load_feedback_catalog()
    episode = catalog.episodes[0]
    reviews = (
        _review(
            catalog,
            review_id="review-automated-a-v1",
            reviewer_id="automated-check-a",
            decision=ReviewDecision.REQUEST_CHANGES,
            reviewer_kind=ReviewerKind.AUTOMATED,
        ),
        _review(
            catalog,
            review_id="review-automated-b-v1",
            reviewer_id="automated-check-b",
            decision=ReviewDecision.REQUEST_CHANGES,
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
    catalog = load_feedback_catalog()
    episode = catalog.episodes[0]
    reviews = (
        _review(
            catalog,
            review_id="review-same-human-a-v1",
            reviewer_id="analyst-human-reviewer-a",
        ),
        _review(
            catalog,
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
    catalog = load_feedback_catalog()
    episode = catalog.episodes[0]
    reviews = (
        _review(
            catalog,
            review_id="review-conflict-a-v1",
            reviewer_id="analyst-human-reviewer-a",
        ),
        _review(
            catalog,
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
    catalog = load_feedback_catalog()
    episode = catalog.episodes[0]
    reviews = (
        _review(
            catalog,
            review_id="review-auto-adjudication-a-v1",
            reviewer_id="analyst-human-reviewer-a",
        ),
        _review(
            catalog,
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
    catalog = load_feedback_catalog()
    episode = catalog.episodes[0]
    review = _review(
        catalog,
        review_id="review-private-comment-v1",
        reviewer_id="analyst-human-reviewer-a",
    )
    review = replace(review, comments=("Consult label-private before approval.",))
    catalog = _catalog_with(episode, reviews=(review,))

    report = evaluate_feedback_catalog(catalog, load_feedback_policy())

    assert not report.all_machine_quality_passed
    assert any(
        issue.code is QualityCode.PRIVATE_CONTENT for issue in report.catalog_issues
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
