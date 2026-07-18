from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from cvf_iotql.feedback.operational import load_evaluator_contract

REVIEW_PACKET = Path(
    "experiments/reviews/issue-015-operational-projection-review-packet-v1.json"
)
QD02_AUDIT = Path("experiments/reviews/issue-015-qd02-preservation-pair-audit-v1.json")
APPROVAL_REQUEST = Path(
    "experiments/reviews/issue-015-operational-projection-approval-request-v1.json"
)
PROJECTION = Path("data/annotations/pilot-operational-feedback-v1.json")
CONTRACT = Path("data/evaluator/pilot-feedback-evaluator-contract-v1.json")
REMEDIATION_ATTESTATION = Path(
    "experiments/attestations/issue-015-remediation-smoke-v1.json"
)


def _load(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_bytes())
    assert isinstance(value, dict)
    return value


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_operational_review_packet_is_complete_pending_and_hash_bound() -> None:
    packet = _load(REVIEW_PACKET)
    inputs = packet["immutable_inputs"]
    assert isinstance(inputs, dict)

    assert packet["packet_id"] == "pilot-operational-projection-review-packet-v1"
    assert packet["review_status"] == "pending_human_review"
    assert packet["scientific_training_authorized"] is False
    assert inputs["operational_projection"]["file_sha256"] == _sha256(PROJECTION)
    assert inputs["evaluator_contract"]["file_sha256"] == _sha256(CONTRACT)
    assert inputs["approved_source_catalog"]["canonical_sha256"] == (
        "0ce3657197f783b35a04564cad1a59be384b63ff00f875ae655d955e53933ffd"
    )
    assert len(packet["operational_projection_snapshot"]["records"]) == 7
    assert len(packet["episode_reviews"]) == 7
    assert packet["train_framework_prompts"]["record_count"] == 9
    assert len(packet["train_framework_prompts"]["records"]) == 9
    assert packet["semantic_leakage_lint_report"]["finding_count"] == 0


def test_packet_shows_every_model_field_evaluator_field_and_semantic_diff() -> None:
    packet = _load(REVIEW_PACKET)
    expected_visible = {
        "diagnosis",
        "operational_critique",
        "apply_when",
        "do_not_apply_when",
        "desired_changes",
    }
    contract = load_evaluator_contract(CONTRACT)
    expected_evaluator = {
        "source_episode_id",
        "source_episode_sha256",
        "mutation_code",
        "principle_id",
        "source_fixture_id",
        "source_fixture_version",
        "normalized_source_sha256",
        "accepted_fixture_id",
        "accepted_query_sha256",
        "defective_artifact_id",
        "defective_query_sha256",
        "target_kind",
        "expected_behavior",
        "evaluator_policy_ids",
        "context_case_ids",
        "context_sha256s",
        "native_evidence_ids",
        "native_evidence_sha256s",
    }
    for episode in packet["episode_reviews"]:
        assert set(episode["model_visible_fields"]) == expected_visible
        assert len(episode["source_to_projection_semantic_diff"]) == 5
        assert {
            item["projection_field"]
            for item in episode["source_to_projection_semantic_diff"]
        } == expected_visible
        assert set(episode["evaluator_only_fields"]["evaluator_contract"]) == (
            expected_evaluator
        )

    prompt_text = "\n".join(
        item["rendered_prompt"] for item in packet["train_framework_prompts"]["records"]
    ).casefold()
    for record in contract.records:
        protected = (
            record.mutation_code,
            record.principle_id,
            record.source_fixture_id,
            record.defective_artifact_id,
            *record.context_case_ids,
            *record.native_evidence_ids,
        )
        assert all(value.casefold() not in prompt_text for value in protected)


def test_qd02_pair_is_oriented_and_masked_but_records_requested_gap() -> None:
    audit = _load(QD02_AUDIT)
    assertions = audit["assertions"]

    assert audit["source_record_id"] == ("compiled-preservation-5937c3ed009a45dbeae7")
    assert assertions["prompt_explicitly_states_hourly_batch_reporting"] is True
    assert assertions["chosen_preserves_hourly_query"] is True
    assert assertions["rejected_changes_hourly_query_to_five_minutes"] is False
    assert assertions["rejected_imports_finer_one_minute_bin"] is True
    assert assertions["chosen_and_rejected_not_inverted"] is True
    assert assertions["differing_completion_tokens_participate_in_loss"] is True
    assert assertions["no_evaluator_only_field_enters_prompt"] is True
    assert assertions["generated_candidate_changes_hourly_query_to_five_minutes"] is (
        True
    )
    assert audit["requested_assertions_all_passed"] is False
    assert audit["visible_gap"]["corrective_action_taken"] is False

    prompt_count = audit["tokenized_prompt"]["token_count"]
    for key in ("chosen_training_sequence", "rejected_training_sequence"):
        sequence = audit[key]
        mask = sequence["loss_mask"]
        labels = sequence["labels"]
        completion = sequence["completion_token_ids"]
        assert mask[:prompt_count] == [0] * prompt_count
        assert labels[:prompt_count] == [-100] * prompt_count
        assert mask[prompt_count:] == [1] * len(completion)
        assert labels[prompt_count:] == completion


def test_remediation_candidate_keeps_zero_credit_and_exact_hashes() -> None:
    audit = _load(QD02_AUDIT)
    evidence = audit["preserved_remediation_evidence"]

    assert evidence["attestation_file_sha256"] == _sha256(REMEDIATION_ATTESTATION)
    assert evidence["raw_output_file_sha256"] == (
        "25a787a967499d7c284eeed6aaeee704c6bc0e274125b52f38f1430860fe8aa0"
    )
    assert evidence["verification_file_sha256"] == (
        "8dc8fc8d073992948ed14e08b29839a1c16671e921b0519fe371fcb793d140cb"
    )
    assert evidence["preservation_correct"] is False
    assert evidence["behavioral_credit_assigned"] is False


def test_approval_request_cannot_authorize_scientific_training() -> None:
    request = _load(APPROVAL_REQUEST)
    packet_hash = _sha256(REVIEW_PACKET)

    assert request["status"] == "pending_human_review"
    assert request["reviewed_packet"]["packet_file_sha256"] == packet_hash
    assert request["append_policy"]["projection_must_not_be_modified"] is True
    assert request["append_policy"]["automation_must_not_fill_human_fields"] is True
    assert request["append_policy"]["scientific_training_blocked_until_acceptance"] is (
        True
    )
    assert all(
        value is None for value in request["requested_human_attestations"].values()
    )
