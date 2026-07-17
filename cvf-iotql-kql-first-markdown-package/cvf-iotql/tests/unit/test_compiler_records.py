"""Typed record, compilation, eligibility, and round-trip tests."""

from __future__ import annotations

from dataclasses import replace

import pytest

from cvf_iotql.backends.kql.validation import validate_kql
from cvf_iotql.compiler import (
    CompiledRecordType,
    CoverageDisposition,
    DatasetSplit,
    FeedbackCompilerError,
    compile_feedback_catalog,
    compile_feedback_dataset,
    load_compiler_config,
    load_manifest_json,
    load_records_jsonl,
    manifest_json_bytes,
    record_from_payload,
    record_to_payload,
    records_jsonl_bytes,
)
from cvf_iotql.feedback import (
    FIRST_REVIEW_FEEDBACK_CATALOG,
    REVIEW_CANDIDATE_FEEDBACK_CATALOG,
    load_feedback_catalog,
    load_feedback_policy,
)


def _counts(entries: object) -> dict[str, int]:
    from cvf_iotql.compiler import DimensionCount

    assert isinstance(entries, tuple)
    assert all(isinstance(item, DimensionCount) for item in entries)
    return {item.key: item.count for item in entries}


def test_release_ready_catalog_compiles_deterministically_with_manifest_counts() -> (
    None
):
    config = load_compiler_config()
    first = compile_feedback_dataset(config)
    second = compile_feedback_dataset(config)

    assert first == second
    assert first.manifest.record_count == 27
    assert first.manifest.cross_split_similarity_threshold == 0.98
    assert _counts(first.manifest.counts_by_record_type) == {
        "preference": 7,
        "preservation": 7,
        "sft": 7,
        "transfer": 6,
    }
    assert _counts(first.manifest.counts_by_scenario) == {
        "device_rate_fleet_aggregation": 12,
        "missing_telemetry_vs_zero": 4,
        "state_dependent_temperature": 11,
    }
    assert _counts(first.manifest.counts_by_mutation) == {
        "QD-01": 4,
        "QD-02": 4,
        "QD-05": 4,
        "QD-07": 7,
        "QD-09": 4,
        "QD-10": 4,
    }
    assert _counts(first.manifest.counts_by_split) == {
        "test": 4,
        "train": 12,
        "validation": 11,
    }
    deferred = next(
        item
        for item in first.manifest.requested_mutations
        if item.mutation_code == "QD-08"
    )
    assert deferred.disposition is CoverageDisposition.EXPLICITLY_DEFERRED
    assert deferred.tracking_issue == "022"
    assert deferred.decision_id == "adr-defer-qd-08-v1"
    assert all(record.mutation_code != "QD-08" for record in first.records)


def test_records_preserve_feedback_provenance_scope_and_protected_splits() -> None:
    dataset = compile_feedback_dataset(load_compiler_config())
    source_episode_ids = {
        record.source_feedback_episode_id for record in dataset.records
    }

    assert len(source_episode_ids) == 7
    for record in dataset.records:
        feedback = record.source_feedback
        assert record.source_feedback_episode_id == feedback.episode_id
        assert feedback.apply_when
        assert feedback.do_not_apply_when
        assert feedback.draft_source == "llm_draft"
        assert feedback.draft_confidence == 0.4
        assert feedback.draft_status == "needs_human_review"
        assert {review.approved_confidence for review in record.provenance.reviews} == {
            0.8
        }
        assert len({review.reviewer_id for review in record.provenance.reviews}) == 2
        assert f"seed:{feedback.episode_id}" in record.protected_group_ids
        assert f"mutation:{record.mutation_code}" in record.protected_group_ids
        assert (
            "attribute device behavior using analysis_start <= EventTime < analysis_end"
            in record.prompt.causal_time_contract
        )
        assert (
            "retain only data available with IngestionTime <= analysis_end"
            in record.prompt.causal_time_contract
        )
        if record.source_scenario_family == "device_rate_fleet_aggregation":
            assert record.split is DatasetSplit.TRAIN
        elif record.source_scenario_family == "state_dependent_temperature":
            assert record.split is DatasetSplit.VALIDATION
        else:
            assert record.split is DatasetSplit.TEST


def test_record_modes_rejections_and_preservation_links_are_behavioral() -> None:
    dataset = compile_feedback_dataset(load_compiler_config())
    for record in dataset.records:
        if record.record_type is CompiledRecordType.TRANSFER:
            assert record.prompt.analyst_feedback is None
        else:
            assert record.prompt.analyst_feedback is not None
        if record.record_type is CompiledRecordType.SFT:
            assert record.rejected is None
            continue
        assert record.rejected is not None
        assert record.rejection_reason
        assert record.expected_rejected_behavioral_failure
        assert record.rejected.revised_query is not None
        assert validate_kql(record.rejected.revised_query).valid
        assert record.chosen != record.rejected
        if record.record_type is CompiledRecordType.PRESERVATION:
            assert (
                record.source_feedback_episode_id == record.source_feedback.episode_id
            )
            assert record.prompt.context_scenario_family != ""

    abstention_records = tuple(
        record
        for record in dataset.records
        if record.source_feedback.target_kind == "abstain"
    )
    assert len(abstention_records) == 3
    assert {record.record_type for record in abstention_records} == {
        CompiledRecordType.SFT,
        CompiledRecordType.PREFERENCE,
        CompiledRecordType.PRESERVATION,
    }
    assert all(
        record.chosen.abstain
        for record in abstention_records
        if record.record_type is not CompiledRecordType.PRESERVATION
    )


def test_records_and_manifest_round_trip_through_strict_schemas() -> None:
    dataset = compile_feedback_dataset(load_compiler_config())

    for record in dataset.records:
        assert record_from_payload(record_to_payload(record)) == record
    assert load_records_jsonl(records_jsonl_bytes(dataset.records)) == dataset.records
    assert load_manifest_json(manifest_json_bytes(dataset.manifest)) == dataset.manifest


def test_compiler_rejects_unreviewed_low_confidence_and_unknown_scope() -> None:
    policy = load_feedback_policy()
    config = load_compiler_config()
    candidate = load_feedback_catalog(REVIEW_CANDIDATE_FEEDBACK_CATALOG)
    candidate_config = replace(config, feedback_catalog_sha256=candidate.catalog_sha256)
    with pytest.raises(FeedbackCompilerError, match="unreviewed or policy-ineligible"):
        compile_feedback_catalog(candidate, policy, candidate_config)

    first_review = load_feedback_catalog(FIRST_REVIEW_FEEDBACK_CATALOG)
    first_review_config = replace(
        config, feedback_catalog_sha256=first_review.catalog_sha256
    )
    with pytest.raises(FeedbackCompilerError, match="unreviewed or policy-ineligible"):
        compile_feedback_catalog(first_review, policy, first_review_config)

    catalog = load_feedback_catalog()
    low_reviews = tuple(
        replace(
            review,
            episode_attestations=tuple(
                replace(attestation, approved_confidence=0.7)
                for attestation in review.episode_attestations
            ),
        )
        for review in catalog.analyst_reviews
    )
    with pytest.raises(FeedbackCompilerError, match="unreviewed or policy-ineligible"):
        compile_feedback_catalog(
            replace(catalog, analyst_reviews=low_reviews), policy, config
        )

    unresolved = replace(
        config,
        requested_mutation_codes=(*config.requested_mutation_codes, "QD-03"),
    )
    with pytest.raises(FeedbackCompilerError, match="neither represented"):
        compile_feedback_catalog(catalog, policy, unresolved)

    with pytest.raises(FeedbackCompilerError, match="pinned compiler input mismatch"):
        compile_feedback_catalog(
            catalog,
            policy,
            replace(config, feedback_catalog_sha256="f" * 64),
        )


def test_feedback_model_rejects_incomplete_scope() -> None:
    episode = load_feedback_catalog().episodes[0]
    with pytest.raises(ValueError, match="apply_when"):
        replace(episode, apply_when=())
