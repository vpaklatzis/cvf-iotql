"""Strict pilot feedback catalog and frozen policy tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from cvf_iotql.domain import AnnotationSource, AnnotationTargetKind, EvidenceKind
from cvf_iotql.feedback import (
    DEFAULT_FEEDBACK_CATALOG,
    FeedbackCatalogError,
    FeedbackPolicyError,
    episode_sha256,
    evaluate_feedback_catalog,
    load_feedback_catalog,
    load_feedback_policy,
)
from cvf_iotql.mutations import FEEDBACK_PRINCIPLES, MutationCode

EXPECTED_POLICY_SHA256 = (
    "46330e2c2f107a1ce3fed43fa44d5032b9d61640a2040bf71f1151d9a36f376c"
)
EXPECTED_CATALOG_SHA256 = (
    "c6880129c519dc20842eae9f1757e6f89fd6da4172dd3ea3694373dd16bdd485"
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

    assert catalog.catalog_sha256 == EXPECTED_CATALOG_SHA256
    assert len(catalog.episodes) == 7
    assert len(corrections) == len(FEEDBACK_PRINCIPLES) == len(MutationCode) == 6
    assert len(abstentions) == 1
    assert {episode.principle_id for episode in corrections} == {
        principle.principle_id for principle in FEEDBACK_PRINCIPLES
    }
    assert all(
        episode.provenance.source is AnnotationSource.LLM_DRAFT
        for episode in catalog.episodes
    )
    assert catalog.reviews == ()
    assert catalog.adjudications == ()
    assert report.episode_count == 7
    assert report.machine_pass_count == 7
    assert report.release_ready_count == 0
    assert report.all_machine_quality_passed
    assert not report.all_release_ready


def test_committed_abstention_records_missing_context_without_forcing_query() -> None:
    catalog = load_feedback_catalog()
    episode = next(
        item
        for item in catalog.episodes
        if item.target.kind is AnnotationTargetKind.ABSTAIN
    )

    assert episode.query.accepted_fixture_id is None
    assert episode.query.accepted_query_sha256 is None
    assert episode.target.missing_context == (
        "fresh OperatingMode cannot be established",
    )
    assert episode.target.expected_behavior == (
        "abstain instead of assuming a normal cycle state",
    )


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


def test_catalog_loader_rejects_unknown_fields_and_duplicate_episode_ids(
    tmp_path: Path,
) -> None:
    decoded = json.loads(DEFAULT_FEEDBACK_CATALOG.read_text(encoding="utf-8"))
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


def test_catalog_loader_validates_review_and_adjudication_hash_links(
    tmp_path: Path,
) -> None:
    catalog = load_feedback_catalog()
    episode = catalog.episodes[0]
    digest = episode_sha256(episode)
    decoded = json.loads(DEFAULT_FEEDBACK_CATALOG.read_text(encoding="utf-8"))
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
