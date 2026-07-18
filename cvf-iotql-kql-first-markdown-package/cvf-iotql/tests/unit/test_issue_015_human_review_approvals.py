from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from cvf_iotql.training.review_approvals import (
    PROJECTION_APPROVAL_PATH,
    PROJECTION_CANDIDATE_PATH,
    PROJECTION_CANDIDATE_SHA256,
    PROMPT_APPROVAL_PATH,
    PROMPT_PACKET_PATH,
    PROMPT_PACKET_SHA256,
    HumanReviewApprovalError,
    approval_record_payload_sha256,
    validate_issue_015_human_review_approvals,
)


def test_committed_detached_approvals_bind_exact_reviewed_artifacts() -> None:
    result = validate_issue_015_human_review_approvals()

    assert result.reviewer_id == "analyst-vpaklatzis-01"
    assert result.reviewed_at_utc == "2026-07-18T19:14:16Z"
    assert result.scientific_training_authorized is False
    assert result.final_test_access_authorized is False
    assert result.protected_split_artifacts_opened == ()
    assert hashlib.sha256(PROJECTION_CANDIDATE_PATH.read_bytes()).hexdigest() == (
        PROJECTION_CANDIDATE_SHA256
    )
    assert hashlib.sha256(PROMPT_PACKET_PATH.read_bytes()).hexdigest() == (
        PROMPT_PACKET_SHA256
    )


def test_stale_reviewed_hash_cannot_satisfy_projection_approval(
    tmp_path: Path,
) -> None:
    contaminated = json.loads(PROJECTION_APPROVAL_PATH.read_text(encoding="utf-8"))
    contaminated["reviewed_artifact"]["file_sha256"] = "0" * 64
    contaminated["approval_payload_sha256"] = approval_record_payload_sha256(
        contaminated
    )
    path = tmp_path / "projection-approval.json"
    path.write_text(json.dumps(contaminated), encoding="utf-8")

    with pytest.raises(HumanReviewApprovalError, match="binding differs"):
        validate_issue_015_human_review_approvals(projection_approval_path=path)


def test_detached_approval_cannot_authorize_scientific_training(
    tmp_path: Path,
) -> None:
    contaminated = json.loads(PROMPT_APPROVAL_PATH.read_text(encoding="utf-8"))
    contaminated["scientific_training_authorized"] = True
    contaminated["approval_payload_sha256"] = approval_record_payload_sha256(
        contaminated
    )
    path = tmp_path / "prompt-approval.json"
    path.write_text(json.dumps(contaminated), encoding="utf-8")

    with pytest.raises(HumanReviewApprovalError, match="over-broadly authorizes"):
        validate_issue_015_human_review_approvals(prompt_approval_path=path)


def test_transfer_feedback_omission_attestation_cannot_be_removed(
    tmp_path: Path,
) -> None:
    contaminated = json.loads(PROMPT_APPROVAL_PATH.read_text(encoding="utf-8"))
    transfer = contaminated["attestations"]["feedback_free_transfer"]
    transfer["analyst_feedback_omission_is_intentional"] = False
    contaminated["approval_payload_sha256"] = approval_record_payload_sha256(
        contaminated
    )
    path = tmp_path / "prompt-approval.json"
    path.write_text(json.dumps(contaminated), encoding="utf-8")

    with pytest.raises(HumanReviewApprovalError, match="attestations differ"):
        validate_issue_015_human_review_approvals(prompt_approval_path=path)
