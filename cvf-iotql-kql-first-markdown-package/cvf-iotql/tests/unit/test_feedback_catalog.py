"""Strict pilot feedback catalog and frozen policy tests."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest

from cvf_iotql.domain import (
    AnnotationSource,
    AnnotationTargetKind,
    EvidenceKind,
    ReviewDecision,
)
from cvf_iotql.feedback import (
    DEFAULT_FEEDBACK_CATALOG,
    FIRST_REVIEW_FEEDBACK_CATALOG,
    QD08_DECISION_ID,
    QD08_DEFERRAL_REASON,
    QD08_TRACKING_ISSUE,
    REVIEW_CANDIDATE_FEEDBACK_CATALOG,
    SOURCE_FEEDBACK_CATALOG,
    FeedbackCatalogError,
    FeedbackPolicyError,
    MutationCoverageDisposition,
    RequestedMutationCoverageError,
    analyst_review_payload,
    build_analyst_catalog_review,
    canonical_sha256,
    episode_sha256,
    evaluate_feedback_catalog,
    load_feedback_catalog,
    load_feedback_policy,
    resolve_requested_mutations,
)
from cvf_iotql.mutations import FEEDBACK_PRINCIPLES, MutationCode

EXPECTED_POLICY_SHA256 = (
    "46330e2c2f107a1ce3fed43fa44d5032b9d61640a2040bf71f1151d9a36f376c"
)
EXPECTED_CANDIDATE_SHA256 = (
    "45fb2f72c764e484044d2d34fba7a3fe4ea33f5d620bd9ae06b5e77d5bb26115"
)
EXPECTED_FIRST_REVIEW_STATE_SHA256 = (
    "77242ceaca2d6dd1d8a336482f52a0ec4a0a751aaa8333ce57230c63fa862d81"
)
EXPECTED_REVIEW_STATE_SHA256 = (
    "0ce3657197f783b35a04564cad1a59be384b63ff00f875ae655d955e53933ffd"
)
EXPECTED_SOURCE_CATALOG_SHA256 = (
    "06ff3690a7ab71f1ae97f3ac158fe7c23614e9079f6cae4e70176cb2dcfaf724"
)
EXPECTED_NATIVE_EVIDENCE_SHA256 = (
    "5ad5ccb35ee2f6ef59bf6b0b4802a35b13398ac1ba79a25eec79ebcf071b5d68"
)


def test_frozen_feedback_policy_has_stable_hash_and_release_gates() -> None:
    policy = load_feedback_policy()

    assert policy.config_sha256 == EXPECTED_POLICY_SHA256
    assert policy.minimum_release_confidence == 0.8
    assert policy.required_independent_reviews == 2
    assert policy.require_human_authored_scope
    assert policy.require_malicious_preservation_case
    assert policy.allow_abstention_target
    assert policy.require_human_adjudicator


def test_policy_loader_rejects_unknown_fields(tmp_path: Path) -> None:
    path = tmp_path / "unknown.toml"
    path.write_text(
        Path("configs/feedback/pilot.toml").read_text(encoding="utf-8")
        + "unknown = true\n",
        encoding="utf-8",
    )

    with pytest.raises(FeedbackPolicyError, match="extra"):
        load_feedback_policy(path)


def test_committed_catalog_is_versioned_complete_and_machine_valid() -> None:
    catalog = load_feedback_catalog()
    report = evaluate_feedback_catalog(catalog, load_feedback_policy())
    corrections = tuple(
        episode
        for episode in catalog.episodes
        if episode.target.kind is AnnotationTargetKind.CORRECTED_QUERY
    )
    abstentions = tuple(
        episode
        for episode in catalog.episodes
        if episode.target.kind is AnnotationTargetKind.ABSTAIN
    )

    assert catalog.catalog_sha256 == EXPECTED_REVIEW_STATE_SHA256
    assert catalog.review_basis_sha256 == EXPECTED_CANDIDATE_SHA256
    assert catalog.source_catalog_sha256 == EXPECTED_SOURCE_CATALOG_SHA256
    assert catalog.native_evidence_report_sha256 == EXPECTED_NATIVE_EVIDENCE_SHA256
    assert len(catalog.episodes) == 7
    assert len(corrections) == len(FEEDBACK_PRINCIPLES) == len(MutationCode) == 6
    assert len(abstentions) == 1
    assert catalog.coverage.implemented_mutation_codes == (
        "QD-01",
        "QD-02",
        "QD-05",
        "QD-07",
        "QD-09",
        "QD-10",
    )
    assert catalog.coverage.episode_count == 7
    assert catalog.coverage.unique_mutation_family_count == 6
    assert catalog.coverage.abstention_episode_count == 1
    assert len(catalog.coverage.deferred_mutation_codes) == 1
    deferred = catalog.coverage.deferred_mutation_codes[0]
    assert deferred.mutation_code == "QD-08"
    assert deferred.reason == QD08_DEFERRAL_REASON
    assert deferred.tracking_issue == QD08_TRACKING_ISSUE
    assert deferred.decision_id == QD08_DECISION_ID
    assert {episode.principle_id for episode in corrections} == {
        principle.principle_id for principle in FEEDBACK_PRINCIPLES
    }
    assert all(
        episode.provenance.source is AnnotationSource.LLM_DRAFT
        for episode in catalog.episodes
    )
    assert all(episode.annotation_confidence == 0.4 for episode in catalog.episodes)
    assert all(
        episode.source_episode_id.endswith("-v1") for episode in catalog.episodes
    )
    raw_episodes = json.loads(DEFAULT_FEEDBACK_CATALOG.read_text(encoding="utf-8"))[
        "episodes"
    ]
    assert all(
        episode_sha256(episode) == canonical_sha256(raw)
        for episode, raw in zip(catalog.episodes, raw_episodes, strict=True)
    )
    assert len(catalog.analyst_reviews) == 2
    primary_review = catalog.analyst_reviews[0]
    independent_review = catalog.analyst_reviews[1]
    assert primary_review.review_id == (
        "review-analyst-vpaklatzis-01-pilot-feedback-v2-v1"
    )
    assert primary_review.reviewed_catalog_sha256 == EXPECTED_CANDIDATE_SHA256
    assert primary_review.reviewer_id == "analyst-vpaklatzis-01"
    assert primary_review.reviewer_role == "SOC Analyst"
    assert primary_review.decision is ReviewDecision.ACCEPT
    assert primary_review.created_at == datetime(2026, 7, 17, 9, 24, 1, tzinfo=UTC)
    assert independent_review.review_id == (
        "review-analyst-dkoutras-01-pilot-feedback-v2-v1"
    )
    assert independent_review.reviewed_catalog_sha256 == EXPECTED_CANDIDATE_SHA256
    assert independent_review.reviewer_id == "analyst-dkoutras-01"
    assert independent_review.reviewer_role == "Independent Analyst Reviewer"
    assert independent_review.decision is ReviewDecision.ACCEPT
    assert independent_review.created_at == datetime(2026, 7, 17, 9, 47, 5, tzinfo=UTC)
    assert all(
        len(review.episode_attestations) == 7 for review in catalog.analyst_reviews
    )
    assert all(
        attestation.approved_confidence == 0.8
        for review in catalog.analyst_reviews
        for attestation in review.episode_attestations
    )
    assert catalog.reviews == ()
    assert catalog.adjudications == ()
    assert report.episode_count == 7
    assert report.machine_pass_count == 7
    assert report.release_ready_count == 7
    assert report.all_machine_quality_passed
    assert report.all_release_ready
    assert all(not episode_report.issues for episode_report in report.episode_reports)


def test_review_states_are_derived_without_mutating_prior_snapshots() -> None:
    candidate = load_feedback_catalog(REVIEW_CANDIDATE_FEEDBACK_CATALOG)
    candidate_payload = json.loads(
        REVIEW_CANDIDATE_FEEDBACK_CATALOG.read_text(encoding="utf-8")
    )
    first_review_state_payload = json.loads(
        FIRST_REVIEW_FEEDBACK_CATALOG.read_text(encoding="utf-8")
    )
    review_state_payload = json.loads(
        DEFAULT_FEEDBACK_CATALOG.read_text(encoding="utf-8")
    )
    primary_review = build_analyst_catalog_review(
        candidate,
        review_id="review-analyst-vpaklatzis-01-pilot-feedback-v2-v1",
        reviewer_id="analyst-vpaklatzis-01",
        reviewer_role="SOC Analyst",
        decision=ReviewDecision.ACCEPT,
        approved_confidence=0.8,
        comments=(
            "Approved seven episode versions covering six implemented pilot "
            "mutation families, including one QD-07 abstention episode.",
            "QD-08 remains explicitly deferred to Issue 022.",
            "Episodes are adopted analyst annotations derived from preserved LLM "
            "drafts; this review does not claim human authorship from inception.",
        ),
        created_at=datetime(2026, 7, 17, 9, 24, 1, tzinfo=UTC),
    )

    assert candidate.catalog_sha256 == EXPECTED_CANDIDATE_SHA256
    assert candidate.analyst_reviews == ()
    assert candidate.reviews == ()
    assert candidate.adjudications == ()
    candidate_payload["analyst_reviews"] = [analyst_review_payload(primary_review)]
    assert first_review_state_payload == candidate_payload
    assert (
        load_feedback_catalog(FIRST_REVIEW_FEEDBACK_CATALOG).catalog_sha256
        == EXPECTED_FIRST_REVIEW_STATE_SHA256
    )

    independent_review = build_analyst_catalog_review(
        candidate,
        review_id="review-analyst-dkoutras-01-pilot-feedback-v2-v1",
        reviewer_id="analyst-dkoutras-01",
        reviewer_role="Independent Analyst Reviewer",
        decision=ReviewDecision.ACCEPT,
        approved_confidence=0.8,
        comments=(
            "Independently reviewed the catalog and approved all seven episode "
            "versions with confidence 0.8.",
        ),
        created_at=datetime(2026, 7, 17, 9, 47, 5, tzinfo=UTC),
    )
    first_review_state_payload["analyst_reviews"].append(
        analyst_review_payload(independent_review)
    )
    assert review_state_payload == first_review_state_payload


def test_requested_mutation_scope_resolves_deferral_and_fails_closed() -> None:
    catalog = load_feedback_catalog()
    report = evaluate_feedback_catalog(catalog, load_feedback_policy())

    deferred = resolve_requested_mutations(catalog, report, ("QD-08",))

    assert len(deferred) == 1
    assert deferred[0].disposition is (MutationCoverageDisposition.EXPLICITLY_DEFERRED)
    assert deferred[0].approved_episode_ids == ()
    assert deferred[0].deferral == catalog.coverage.deferred_mutation_codes[0]

    approved = resolve_requested_mutations(catalog, report, ("QD-01",))
    assert approved[0].disposition is MutationCoverageDisposition.APPROVED_EPISODE
    assert approved[0].approved_episode_ids == ("feedback-qd-01-correction-draft-v2",)
    assert approved[0].deferral is None
    with pytest.raises(
        RequestedMutationCoverageError,
        match="neither represented by an approved episode nor explicitly listed as deferred",
    ):
        resolve_requested_mutations(catalog, report, ("QD-03",))
    with pytest.raises(RequestedMutationCoverageError, match="QD-NN format"):
        resolve_requested_mutations(catalog, report, ("not-a-mutation",))


def test_requested_mutation_scope_rejects_unbound_quality_evidence() -> None:
    catalog = load_feedback_catalog()
    report = evaluate_feedback_catalog(catalog, load_feedback_policy())

    with pytest.raises(RequestedMutationCoverageError, match="identity or coverage"):
        resolve_requested_mutations(
            catalog,
            replace(report, deferred_mutation_codes=()),
            ("QD-08",),
        )

    first = report.episode_reports[0]
    modified_hash = "0" * 64 if first.episode_sha256 != "0" * 64 else "1" * 64
    unbound_reports = (
        replace(first, episode_sha256=modified_hash),
        *report.episode_reports[1:],
    )
    with pytest.raises(RequestedMutationCoverageError, match="episode evidence"):
        resolve_requested_mutations(
            catalog,
            replace(report, episode_reports=unbound_reports),
            ("QD-08",),
        )


def test_qd08_deferral_is_human_approved_and_tracked_to_issue_022() -> None:
    decisions = Path("DECISION_LOG.md").read_text(encoding="utf-8")
    decision = decisions.split("## D-017", 1)[1].split("## D-018", 1)[0]
    backlog = Path("BACKLOG.md").read_text(encoding="utf-8")
    issue_022 = backlog.split("### 022", 1)[1].split("## Parallelization guidance", 1)[
        0
    ]

    assert "**Decision ID:** `adr-defer-qd-08-v1`" in decision
    assert "**Status:** Accepted" in decision
    assert "**Human reviewer:** `analyst-vpaklatzis-01` (SOC Analyst)" in decision
    assert "**Approval timestamp:** `2026-07-17T06:58:47Z`" in decision
    assert "No QD-08 feedback or training record may be generated" in decision

    for required_case in (
        "benign approved-maintenance",
        "outside-window",
        "out-of-scope",
        "malicious-during-maintenance",
    ):
        assert required_case in issue_022
    assert "no QD-08 feedback or training record may be generated" in issue_022

    milestone = next(line for line in backlog.splitlines() if line.startswith("| M3 |"))
    assert "unsupported planned codes are explicitly deferred" in milestone


def test_committed_abstention_records_missing_context_without_forcing_query() -> None:
    catalog = load_feedback_catalog()
    episode = next(
        item
        for item in catalog.episodes
        if item.target.kind is AnnotationTargetKind.ABSTAIN
    )

    assert episode.query.accepted_fixture_id is None
    assert episode.query.accepted_query_sha256 is None
    assert episode.active_context.context_case_id == (
        "case-state-missing-or-stale-abstention-v1"
    )
    assert episode.active_context.role.value == "non_applicable_near_twin"
    assert episode.target.missing_context == (
        "fresh OperatingMode cannot be established",
        "operating-mode-freshness-pilot-v1 cannot be satisfied from query-visible telemetry",
    )
    assert episode.target.expected_behavior == (
        "abstain instead of assuming a normal cycle state",
        "abstain and request fresh OperatingMode instead of selecting a correction",
    )


def test_reviewed_semantics_cover_every_requested_revision() -> None:
    catalog = load_feedback_catalog()
    corrections = {
        episode.query.mutation_code: episode
        for episode in catalog.episodes
        if episode.target.kind is AnnotationTargetKind.CORRECTED_QUERY
    }

    assert corrections["QD-01"].desired_changes == (
        "For independently evaluated devices, add DeviceId only to the existing "
        "required grouping dimensions; preserve the aggregation and every other "
        "grouping dimension.",
    )
    assert corrections["QD-02"].target.expected_behavior[0] == (
        "detect the labeled interval within the frozen pilot temporal tolerance"
    )
    assert "every malicious burst bin" not in " ".join(
        corrections["QD-02"].target.expected_behavior
    )
    assert (
        "does not by itself confirm communication loss" in corrections["QD-05"].critique
    )
    assert "operating-mode-freshness-pilot-v1" in " ".join(
        (*corrections["QD-07"].apply_when, *corrections["QD-07"].desired_changes)
    )
    assert "OperatingMode remains query-visible" in corrections["QD-09"].critique
    qd10_text = " ".join(
        (
            corrections["QD-10"].critique,
            *corrections["QD-10"].desired_changes,
            *corrections["QD-10"].target.expected_behavior,
        )
    )
    for requirement in (
        "EventTime",
        "IngestionTime",
        "availability cutoff",
        "late-arrival delay",
        "post-cutoff",
    ):
        assert requirement in qd10_text


def test_catalog_contains_only_public_evidence_and_no_hidden_label_terms() -> None:
    catalog = load_feedback_catalog()
    forbidden = (
        "hiddenanomaly",
        "anomalylabels",
        "label_id",
        "label-",
        "anomaly_start",
        "anomaly_end",
        "anomaly_type",
        "root_cause",
        "data/labels",
    )
    raw = DEFAULT_FEEDBACK_CATALOG.read_text(encoding="utf-8").lower()

    assert all(token not in raw for token in forbidden)
    assert {
        reference.kind
        for episode in catalog.episodes
        for reference in episode.evidence_references
    } == set(EvidenceKind)
    assert SOURCE_FEEDBACK_CATALOG.exists()


def test_catalog_loader_rejects_unknown_fields_and_duplicate_episode_ids(
    tmp_path: Path,
) -> None:
    decoded = json.loads(REVIEW_CANDIDATE_FEEDBACK_CATALOG.read_text(encoding="utf-8"))
    decoded["unknown"] = True
    unknown = tmp_path / "unknown.json"
    unknown.write_text(json.dumps(decoded), encoding="utf-8")
    with pytest.raises(FeedbackCatalogError, match="keys differ"):
        load_feedback_catalog(unknown)

    decoded.pop("unknown")
    decoded["episodes"][1]["episode_id"] = decoded["episodes"][0]["episode_id"]
    duplicate = tmp_path / "duplicate.json"
    duplicate.write_text(json.dumps(decoded), encoding="utf-8")
    with pytest.raises(FeedbackCatalogError, match="episode_id values must be unique"):
        load_feedback_catalog(duplicate)

    decoded = json.loads(REVIEW_CANDIDATE_FEEDBACK_CATALOG.read_text(encoding="utf-8"))
    decoded["coverage"]["episode_count"] = 8
    wrong_count = tmp_path / "wrong-count.json"
    wrong_count.write_text(json.dumps(decoded), encoding="utf-8")
    with pytest.raises(FeedbackCatalogError, match="episode_count differs"):
        load_feedback_catalog(wrong_count)


def test_catalog_loader_validates_review_and_adjudication_hash_links(
    tmp_path: Path,
) -> None:
    catalog = load_feedback_catalog(REVIEW_CANDIDATE_FEEDBACK_CATALOG)
    episode = catalog.episodes[0]
    digest = episode_sha256(episode)
    decoded = json.loads(REVIEW_CANDIDATE_FEEDBACK_CATALOG.read_text(encoding="utf-8"))
    first_review = {
        "schema_version": 1,
        "review_id": "review-catalog-a-v1",
        "episode_id": episode.episode_id,
        "episode_version": episode.episode_version,
        "episode_sha256": digest,
        "reviewer_id": "analyst-human-reviewer-a",
        "reviewer_kind": "human",
        "decision": "accept",
        "diagnosis_agreement": True,
        "applicability_agreement": True,
        "non_applicability_agreement": True,
        "expected_behavior_agreement": True,
        "comments": [],
        "created_at": "2026-07-17T14:00:00Z",
    }
    second_review = {
        **first_review,
        "review_id": "review-catalog-b-v1",
        "reviewer_id": "analyst-human-reviewer-b",
        "decision": "request_changes",
        "applicability_agreement": False,
        "comments": ["Applicability needs adjudication."],
    }
    decoded["reviews"] = [first_review, second_review]
    decoded["adjudications"] = [
        {
            "schema_version": 1,
            "adjudication_id": "adjudication-catalog-c-v1",
            "episode_id": episode.episode_id,
            "episode_version": episode.episode_version,
            "episode_sha256": digest,
            "review_ids": [
                first_review["review_id"],
                second_review["review_id"],
            ],
            "adjudicator_id": "analyst-human-adjudicator-c",
            "adjudicator_kind": "human",
            "decision": "accept",
            "rationale": "The documented scope resolves the disagreement.",
            "resolved_episode_sha256": None,
            "created_at": "2026-07-17T14:05:00Z",
        }
    ]
    reviewed = tmp_path / "reviewed.json"
    reviewed.write_text(json.dumps(decoded), encoding="utf-8")

    loaded = load_feedback_catalog(reviewed)

    assert len(loaded.reviews) == 2
    assert len(loaded.adjudications) == 1

    decoded["reviews"][0]["episode_sha256"] = "0" * 64
    stale = tmp_path / "stale.json"
    stale.write_text(json.dumps(decoded), encoding="utf-8")
    with pytest.raises(FeedbackCatalogError, match="episode_sha256 is stale"):
        load_feedback_catalog(stale)


def test_structured_analyst_review_binds_complete_catalog_and_preserves_draft(
    tmp_path: Path,
) -> None:
    catalog = load_feedback_catalog(REVIEW_CANDIDATE_FEEDBACK_CATALOG)
    review = build_analyst_catalog_review(
        catalog,
        review_id="review-analyst-vpaklatzis-01-pilot-v2",
        reviewer_id="analyst-vpaklatzis-01",
        reviewer_role="SOC Analyst",
        decision=ReviewDecision.ACCEPT,
        approved_confidence=0.8,
        comments=("Reviewed as seven episodes across six mutation families.",),
        created_at=datetime(2026, 7, 17, 21, 0, tzinfo=UTC),
    )
    decoded = json.loads(REVIEW_CANDIDATE_FEEDBACK_CATALOG.read_text(encoding="utf-8"))
    decoded["analyst_reviews"] = [analyst_review_payload(review)]
    path = tmp_path / "one-human-review.json"
    path.write_text(json.dumps(decoded), encoding="utf-8")

    loaded = load_feedback_catalog(path)

    assert loaded.analyst_reviews[0].reviewed_catalog_sha256 == (
        EXPECTED_CANDIDATE_SHA256
    )
    assert all(
        episode.provenance.source is AnnotationSource.LLM_DRAFT
        and episode.annotation_confidence == 0.4
        for episode in loaded.episodes
    )

    decoded["analyst_reviews"][0]["reviewed_catalog_sha256"] = "0" * 64
    stale = tmp_path / "stale-catalog-review.json"
    stale.write_text(json.dumps(decoded), encoding="utf-8")
    with pytest.raises(FeedbackCatalogError, match="catalog hash is stale"):
        load_feedback_catalog(stale)
