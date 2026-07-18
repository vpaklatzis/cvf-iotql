"""Immutable-history and model-input audit assertions for Issue 015 remediation."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ATTESTATION = ROOT / "experiments/attestations/issue-015-historical-source-v1.json"
AUDIT = ROOT / "experiments/attestations/issues-013-015-model-input-audit-v1.json"
HISTORICAL_RUN = (
    ROOT
    / "experiments/outputs/training/contextual/seed-14001"
    / "issue-015-12b-contextual-dpo-smoke-seed-14001"
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_historical_issue_015_artifacts_match_attested_bytes() -> None:
    attestation = json.loads(ATTESTATION.read_bytes())

    assert attestation["artifact_classification"] == "historical_engineering_smoke"
    assert attestation["eligibility"] == {
        "scientific_comparison": False,
        "warm_start_checkpoint": False,
        "rerun_under_same_run_id": False,
    }
    for item in attestation["historical_training_artifacts"]:
        path = HISTORICAL_RUN / item["path"]
        assert _sha256(path) == item["sha256"]
    for item in attestation["historical_verification_artifacts"]:
        path = ROOT / item["path"]
        assert _sha256(path) == item["sha256"]


def test_historical_source_attestation_binds_commit_tree_and_manifest() -> None:
    attestation = json.loads(ATTESTATION.read_bytes())
    manifest = attestation["immutable_manifest"]
    source = attestation["post_hoc_source_binding"]

    assert _sha256(ROOT / manifest["path"]) == manifest["file_sha256"]
    assert source == {
        "source_commit": "8803fa0e9f2299cc500c8822fa5b905247e79f8f",
        "git_tree_object": "fe4ec2788c59af94e8730875e233eed39f979793",
        "source_tree_sha256": manifest["recorded_source_tree_sha256"],
        "binding_kind": "post_hoc_matching_source_tree",
    }


def test_model_input_audit_reproduces_findings_and_clears_corrected_rows() -> None:
    audit = json.loads(AUDIT.read_bytes())

    assert {item["finding_id"] for item in audit["audit_interpretation"]} == {
        "issue-015-audit-finding-1",
        "issue-015-audit-finding-2",
        "issue-015-audit-finding-3",
    }
    assert audit["legacy_builder_scan"]["sft"]["semantic_matches"]
    assert audit["legacy_builder_scan"]["standard_dpo"]["semantic_matches"]
    assert audit["legacy_builder_scan"]["contextual_dpo"]["semantic_matches"]
    assert audit["legacy_builder_scan"]["preservation"]["semantic_matches"]
    assert audit["legacy_builder_scan"]["rag"]["semantic_matches"]
    assert all(
        not item["semantic_matches"]
        for item in audit["corrected_builder_scan"].values()
    )
    assert all(
        not values for values in audit["corrected_protected_value_scan"].values()
    )
    assert audit["repair_prompt_disposition"]["generated_record_count"] == 0


def test_all_prior_completed_adapters_are_historical_only() -> None:
    audit = json.loads(AUDIT.read_bytes())
    adapters = [
        item for item in audit["historical_runs"] if item["adapter_sha256"] is not None
    ]

    assert adapters
    assert {item["artifact_kind"] for item in adapters} == {
        "sft_training",
        "dpo_training",
        "contextual_dpo_training",
    }
    assert all(item["scientific_comparison_eligible"] is False for item in adapters)
    assert all(item["warm_start_eligible"] is False for item in adapters)
