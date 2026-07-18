from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from cvf_iotql.feedback.operational import (
    OperationalProjectionError,
    audit_operational_projection,
    load_evaluator_contract,
    load_operational_projection,
    operational_feedback_payload,
)

PROJECTION_PATH = Path("data/annotations/pilot-operational-feedback-v1.json")
CONTRACT_PATH = Path("data/evaluator/pilot-feedback-evaluator-contract-v1.json")


def test_projection_and_evaluator_contract_are_separate_and_hash_bound() -> None:
    projection = load_operational_projection(PROJECTION_PATH)
    contract = load_evaluator_contract(CONTRACT_PATH)

    audit_operational_projection(projection, evaluator_contract=contract)
    assert projection.projection_status == "engineering_review_candidate"
    assert projection.human_review_required_for_scientific_use is True
    assert len(projection.records) == len(contract.records) == 7

    for record in projection.records:
        assert set(operational_feedback_payload(record.model_visible)) == {
            "diagnosis",
            "operational_critique",
            "apply_when",
            "do_not_apply_when",
            "desired_changes",
        }


def test_required_qd02_and_qd07_operational_rewrites_are_present() -> None:
    projection = load_operational_projection(PROJECTION_PATH)
    records = projection.records_by_source_episode

    qd02 = records["feedback-qd-02-correction-draft-v2"].model_visible
    assert qd02.operational_critique == (
        "The coarse time bin averages a short, bounded device-level publication "
        "burst below the detection threshold, so the burst is missed."
    )
    for episode_id in (
        "feedback-qd-07-correction-draft-v2",
        "feedback-qd-07-abstention-draft-v2",
    ):
        text = str(operational_feedback_payload(records[episode_id].model_visible))
        assert "configured maximum age" in text
        assert "operating-mode-freshness-pilot-v1" not in text
        assert "frozen" not in text.casefold()


def test_semantic_leakage_lint_rejects_benchmark_language() -> None:
    projection = load_operational_projection(PROJECTION_PATH)
    first = projection.records[0]
    contaminated_feedback = replace(
        first.model_visible,
        operational_critique=(
            "The query must detect the labeled interval within temporal tolerance."
        ),
    )
    contaminated_record = replace(first, model_visible=contaminated_feedback)
    contaminated = replace(
        projection,
        records=(contaminated_record, *projection.records[1:]),
    )

    with pytest.raises(OperationalProjectionError, match="semantic leakage"):
        audit_operational_projection(contaminated)


def test_projection_source_hashes_match_evaluator_contract() -> None:
    projection = load_operational_projection(PROJECTION_PATH)
    contract = load_evaluator_contract(CONTRACT_PATH)

    for episode_id, record in projection.records_by_source_episode.items():
        evaluator = contract.records_by_source_episode[episode_id]
        assert record.source_episode_sha256 == evaluator.source_episode_sha256
        assert evaluator.mutation_code.startswith("QD-")
        assert evaluator.native_evidence_ids
