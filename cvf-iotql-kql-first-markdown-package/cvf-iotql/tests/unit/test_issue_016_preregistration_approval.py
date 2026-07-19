"""Detached Issue 016 preregistration-approval custody tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from cvf_iotql.training.preregistration_approval import (
    APPROVAL_PATH,
    PreregistrationApprovalError,
    approval_record_payload_sha256,
    validate_issue_016_preregistration_approval,
)


def test_detached_v5_approval_binds_exact_reviewed_artifacts() -> None:
    result = validate_issue_016_preregistration_approval(require_committed=False)

    assert result.reviewer_id == "analyst-vpaklatzis-01"
    assert result.reviewed_at_utc == "2026-07-19T02:18:20Z"
    assert result.reviewed_source_commit == ("64393dc5b2b15f7e9e93aa013b76aaaebce0cd93")
    assert result.reviewed_source_tree == "d86a3f2713bff6bc11620d4890ead8d648a9b509"
    assert result.approval_record_committed is False
    assert result.scientific_training_authorized is False
    assert result.final_test_access_authorized is False
    assert result.protected_artifact_opens == ()


def test_stale_v5_binding_cannot_satisfy_approval(tmp_path: Path) -> None:
    contaminated = _approval_payload()
    reviewed = contaminated["reviewed_artifacts"]
    assert isinstance(reviewed, dict)
    protocol = reviewed["preregistration_v5"]
    assert isinstance(protocol, dict)
    protocol["file_sha256"] = "0" * 64
    _refresh_payload_sha256(contaminated)
    path = _write(tmp_path, contaminated)

    with pytest.raises(PreregistrationApprovalError, match="binding differs"):
        validate_issue_016_preregistration_approval(
            approval_path=path, require_committed=False
        )


def test_final_test_access_cannot_be_authorized_by_v5_approval(
    tmp_path: Path,
) -> None:
    contaminated = _approval_payload()
    authorization = contaminated["authorization"]
    assert isinstance(authorization, dict)
    authorization["final_test_access_authorized"] = True
    _refresh_payload_sha256(contaminated)
    path = _write(tmp_path, contaminated)

    with pytest.raises(PreregistrationApprovalError, match="authorization scope"):
        validate_issue_016_preregistration_approval(
            approval_path=path, require_committed=False
        )


def test_selector_prohibition_cannot_be_removed(tmp_path: Path) -> None:
    contaminated = _approval_payload()
    attestations = contaminated["attestations"]
    assert isinstance(attestations, dict)
    uses = attestations["behavior_aware_selector_prohibited_uses"]
    assert isinstance(uses, list)
    uses.remove("reported_seed_selection")
    _refresh_payload_sha256(contaminated)
    path = _write(tmp_path, contaminated)

    with pytest.raises(PreregistrationApprovalError, match="prohibited uses"):
        validate_issue_016_preregistration_approval(
            approval_path=path, require_committed=False
        )


def test_reviewed_source_tree_cannot_be_rebound(tmp_path: Path) -> None:
    contaminated = _approval_payload()
    repository = contaminated["reviewed_repository"]
    assert isinstance(repository, dict)
    repository["reviewed_artifacts_git_tree"] = "0" * 40
    _refresh_payload_sha256(contaminated)
    path = _write(tmp_path, contaminated)

    with pytest.raises(PreregistrationApprovalError, match="repository binding"):
        validate_issue_016_preregistration_approval(
            approval_path=path, require_committed=False
        )


def test_approval_payload_hash_is_fail_closed(tmp_path: Path) -> None:
    contaminated = _approval_payload()
    contaminated["reviewed_at_utc"] = "2026-07-19T02:18:21Z"
    path = _write(tmp_path, contaminated)

    with pytest.raises(PreregistrationApprovalError, match="payload SHA-256"):
        validate_issue_016_preregistration_approval(
            approval_path=path, require_committed=False
        )


def _approval_payload() -> dict[str, object]:
    value = json.loads(APPROVAL_PATH.read_text(encoding="utf-8"))
    assert isinstance(value, dict)
    return value


def _refresh_payload_sha256(value: dict[str, object]) -> None:
    value["approval_payload_sha256"] = approval_record_payload_sha256(value)


def _write(tmp_path: Path, value: dict[str, object]) -> Path:
    path = tmp_path / "approval.json"
    path.write_text(json.dumps(value), encoding="utf-8")
    return path
