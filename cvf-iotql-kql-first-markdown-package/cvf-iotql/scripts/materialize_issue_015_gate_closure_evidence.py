#!/usr/bin/env python3
"""Materialize complete hash and outcome evidence for the Issue 015G gates."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from cvf_iotql.training.manifests import hash_directory, write_canonical_record

OUTPUT = Path("experiments/attestations/issue-015-pre-experiment-gates-v1.json")
REMEDIATION_COMMIT = "d4b47198414b6e7e626ae3f88a3bb4b80cc7f6d5"
DIAGNOSTIC_SOURCE_COMMIT = "a5260cc5e9310a13aa9bf80d149fca5e9275d8c9"

REVIEW_ARTIFACTS = (
    Path("experiments/reviews/issue-015-operational-projection-review-packet-v1.json"),
    Path("experiments/reviews/issue-015-qd02-preservation-pair-audit-v1.json"),
    Path(
        "experiments/reviews/issue-015-operational-projection-approval-request-v1.json"
    ),
)
PREREGISTRATION = Path(
    "experiments/preregistration/pilot-scientific-protocol-candidate-v1.json"
)
REMEDIATION_ATTESTATION = Path(
    "experiments/attestations/issue-015-remediation-smoke-v1.json"
)
REMEDIATION_RAW = Path(
    "experiments/outputs/verification/"
    "issue-015r-12b-contextual-dpo-smoke-seed-14001-v1-raw/raw-output.json"
)
REMEDIATION_VERIFICATION = REMEDIATION_RAW.with_name("verification.json")
REMEDIATION_SFT_MANIFEST = Path(
    "experiments/outputs/training/remediation/sft/"
    "issue-015r-12b-operational-sft-smoke-seed-13001/manifest.json"
)
REMEDIATION_SFT_ADAPTER = REMEDIATION_SFT_MANIFEST.parent / "adapter"
REMEDIATION_CONTEXTUAL_MANIFEST = Path(
    "experiments/outputs/training/remediation/contextual/seed-14001/"
    "issue-015r-12b-contextual-dpo-smoke-seed-14001-v1/manifest.json"
)
REMEDIATION_CONTEXTUAL_ADAPTER = REMEDIATION_CONTEXTUAL_MANIFEST.parent / "adapter"

PREFERENCE_ROOT = Path("experiments/outputs/training/gate-closure/preference")
PREFERENCE_RUNS = (
    (
        "issue-015g-qd02-one-step-margin-seed-14001-v1",
        "record_written_but_command_failed_round_trip_check",
    ),
    ("issue-015g-qd02-one-step-margin-seed-14001-v2", "completed"),
    ("issue-015g-qd02-one-pair-overfit-seed-14001-v1", "completed"),
    ("issue-015g-all-nine-overfit-seed-14001-v1", "completed"),
    (
        "issue-015g-contextual-dpo-one-step-seed-14001-v1",
        "failed_before_retaining_complete_margin_evidence",
    ),
    (
        "issue-015g-contextual-dpo-one-step-seed-14001-v2",
        "failed_one_wrong_direction_pair_with_complete_evidence",
    ),
)
ORDINARY_TRAINING = Path(
    "experiments/outputs/training/remediation/ordinary/"
    "issue-015g-12b-ordinary-dpo-one-step-seed-14001-v1"
)
ORDINARY_VERIFICATION = Path(
    "experiments/outputs/verification/issue-015g-ordinary-dpo/"
    "issue-015g-ordinary-dpo-native-verify-seed-14001-v1"
)
PRESERVATION_ROOT = Path("experiments/outputs/diagnostics/issue-015g-preservation")
PRESERVATION_RUNS = (
    (
        "common_sft",
        "issue-015g-preservation-common-sft-seed-11001-v1",
    ),
    (
        "ordinary_dpo",
        "issue-015g-preservation-ordinary-dpo-seed-11001-v1",
    ),
    (
        "contextual_dpo",
        "issue-015g-preservation-contextual-dpo-seed-11001-v1",
    ),
    (
        "contextual_dpo_plus_preservation",
        "issue-015g-preservation-contextual-plus-seed-11001-v1",
    ),
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    arguments = parser.parse_args()
    if arguments.output.exists():
        raise SystemExit(
            f"refusing to overwrite immutable attestation: {arguments.output}"
        )
    payload = build_attestation()
    written = write_canonical_record(arguments.output, payload)
    print(f"wrote {written.path} sha256={written.sha256}")
    return 0


def build_attestation() -> Mapping[str, object]:
    """Build one evidence index without reading validation or final-test artifacts."""
    remediation = _json(REMEDIATION_ATTESTATION)
    review_packet = _json(REVIEW_ARTIFACTS[0])
    qd02 = _json(REVIEW_ARTIFACTS[1])
    preregistration = _json(PREREGISTRATION)
    preference = [
        _preference_summary(PREFERENCE_ROOT / run_id, interpretation)
        for run_id, interpretation in PREFERENCE_RUNS
    ]
    ordinary_manifest = _json(ORDINARY_TRAINING / "manifest.json")
    ordinary_verification = _json(ORDINARY_VERIFICATION / "verification.json")
    preservation = [
        _preservation_summary(PRESERVATION_ROOT / method / run_id)
        for method, run_id in PRESERVATION_RUNS
    ]
    artifact_roots = (
        *(PREFERENCE_ROOT / run_id for run_id, _ in PREFERENCE_RUNS),
        ORDINARY_TRAINING,
        ORDINARY_VERIFICATION,
        *(PRESERVATION_ROOT / method / run_id for method, run_id in PRESERVATION_RUNS),
    )
    return {
        "schema_version": 1,
        "attestation_id": "issue-015-pre-experiment-gates-v1",
        "evidence_date": "2026-07-18",
        "remediation_commit": REMEDIATION_COMMIT,
        "diagnostic_source_commit": DIAGNOSTIC_SOURCE_COMMIT,
        "scope": {
            "full_multi_seed_experiment_run": False,
            "validation_artifact_opened": False,
            "final_test_artifact_opened": False,
            "final_test_native_evidence_opened": False,
            "hidden_label_artifact_entered_model_input": False,
            "performance_benchmark": False,
            "research_result": False,
        },
        "remediation_byte_identity": {
            "unchanged": True,
            "remediation_attestation": _file(REMEDIATION_ATTESTATION),
            "historical_manifest_file_sha256": remediation["historical_issue_015"][
                "immutable_manifest_file_sha256"
            ],
            "sft_manifest": _expected_file(
                REMEDIATION_SFT_MANIFEST,
                "bfe1e3f480adb1eabb09b7af0a606baefd7b256fd6feeb33c6ee6a2415f7f42a",
            ),
            "sft_adapter": _expected_directory(
                REMEDIATION_SFT_ADAPTER,
                "6f719a380e37078d8e89289cd0a7cb8e4650df59cbcafc8e1a170a0ccb810673",
            ),
            "contextual_manifest": _expected_file(
                REMEDIATION_CONTEXTUAL_MANIFEST,
                "efe087abe391763f6f4efe42ff49834e879581379bce4a51ab43443e34e14652",
            ),
            "contextual_adapter": _expected_directory(
                REMEDIATION_CONTEXTUAL_ADAPTER,
                "defa651bdbede88f22c15525a4b672641529deaea0daa903b340131a1996a8b6",
            ),
            "failed_raw_output": _expected_file(
                REMEDIATION_RAW,
                "25a787a967499d7c284eeed6aaeee704c6bc0e274125b52f38f1430860fe8aa0",
            ),
            "failed_verification": _expected_file(
                REMEDIATION_VERIFICATION,
                "8dc8fc8d073992948ed14e08b29839a1c16671e921b0519fe371fcb793d140cb",
            ),
            "failed_candidate_preservation_credit": False,
            "failed_candidate_behavioral_credit": False,
        },
        "operational_projection_review": {
            "artifacts": [_file(path) for path in REVIEW_ARTIFACTS],
            "review_status": review_packet["review_status"],
            "scientific_training_authorized": review_packet[
                "scientific_training_authorized"
            ],
            "operational_projection": review_packet["immutable_inputs"][
                "operational_projection"
            ],
            "approved_source_catalog": review_packet["immutable_inputs"][
                "approved_source_catalog"
            ],
            "evaluator_contract": review_packet["immutable_inputs"][
                "evaluator_contract"
            ],
            "episode_count": len(review_packet["episode_reviews"]),
            "train_framework_prompt_count": review_packet["train_framework_prompts"][
                "record_count"
            ],
            "semantic_leakage_finding_count": review_packet[
                "semantic_leakage_lint_report"
            ]["finding_count"],
        },
        "qd02_pair_audit": {
            "artifact": _file(REVIEW_ARTIFACTS[1]),
            "source_record_id": qd02["source_record_id"],
            "assertions": qd02["assertions"],
            "requested_assertions_all_passed": qd02["requested_assertions_all_passed"],
            "visible_gap": qd02["visible_gap"],
        },
        "preference_diagnostics": preference,
        "ordinary_dpo_smoke": {
            "training_manifest": _file(ORDINARY_TRAINING / "manifest.json"),
            "training_run_tree_sha256": hash_directory(ORDINARY_TRAINING),
            "training_status": ordinary_manifest["status"],
            "completed_optimizer_steps": ordinary_manifest["completed_optimizer_steps"],
            "fixed_reference_unchanged": ordinary_manifest["fixed_reference_unchanged"],
            "reference_logps_reloaded": ordinary_manifest["reference_logps_reloaded"],
            "adapter_sha256": ordinary_manifest["adapter_sha256"],
            "source_commit": ordinary_manifest["repository"]["git_commit"],
            "source_git_tree": ordinary_manifest["repository"]["git_tree"],
            "source_dirty": ordinary_manifest["repository"]["git_dirty"],
            "verification": _file(ORDINARY_VERIFICATION / "verification.json"),
            "raw_output": _file(ORDINARY_VERIFICATION / "raw-output.json"),
            "native_fixture": _file(ORDINARY_VERIFICATION / "native-fixture.json"),
            "verification_status": ordinary_verification["status"],
            "native_execution": ordinary_verification["execution"],
            "candidate_count": ordinary_verification["candidate_count"],
            "provider_retry_count": ordinary_verification["provider_retry_count"],
            "syntax_repair_attempts": ordinary_verification["syntax_repair_attempts"],
        },
        "preservation_diagnostic": {
            "case_count": 6,
            "method_count": 4,
            "candidate_disposition_count": 24,
            "generation_budget": {
                "candidate_count": 1,
                "provider_retry_count": 0,
                "syntax_repair_attempts": 0,
                "max_output_tokens": 768,
            },
            "methods": preservation,
            "hidden_labels_used_for_credit": False,
            "interpretation": "engineering mechanics only; no paper or selection claim",
        },
        "preregistration": {
            "artifact": _file(PREREGISTRATION),
            "protocol_id": preregistration["protocol_id"],
            "status": preregistration["status"],
            "scientific_run_authorized": preregistration["scientific_run_authorized"],
            "authorization_blockers": preregistration["authorization_blockers"],
            "final_test_opened": preregistration["final_test_opened"],
        },
        "artifact_inventory": {
            "root_count": len(artifact_roots),
            "roots": [_directory(path) for path in artifact_roots],
        },
        "validation_evidence": [
            {
                "command": "ACCEPT_KUSTO_EULA=Y make PYTHON=.venv/bin/python smoke-kusto",
                "exit_code": 0,
                "outcome": "rows=4, devices=2, causal_rows=2, causal_devices=2",
            },
            {
                "command": "ACCEPT_KUSTO_EULA=Y .venv/bin/python -m pytest -q -m integration tests/kusto",
                "exit_code": 0,
                "outcome": "6 passed",
            },
        ],
        "checkpoint_classification": {
            "issues_013_through_015_pre_remediation": "historical_engineering_only",
            "issue_015_remediation_sft": "engineering_only",
            "issue_015_remediation_contextual": "engineering_only",
            "issue_015g_preference_diagnostics": "engineering_only_disposable",
            "issue_015g_ordinary_dpo": "engineering_only_disposable",
            "scientific_comparison_eligible": False,
            "warm_start_eligible": False,
            "checkpoint_selection_eligible": False,
        },
        "gate_status": {
            "engineering_gates_complete": True,
            "scientific_training_authorized": False,
            "remaining_scientific_gate": (
                "versioned human approval of the exact operational-projection "
                "review packet and preregistration candidate"
            ),
            "visible_engineering_failures": [
                "The immutable QD-02 rejected completion changes 1h to 1m, not 5m; the observed candidate changes 1h to 5m.",
                "The six-row contextual one-step diagnostic moved one QD-01 preservation margin in the wrong direction and failed closed.",
                "All 24 preservation-diagnostic candidates received zero exact-preservation credit; parse, abstention, execution, and semantic-change dispositions remain visible.",
            ],
        },
    }


def _preference_summary(path: Path, interpretation: str) -> Mapping[str, object]:
    diagnostic = _json(path / "diagnostic.json")
    checks = _objects(diagnostic.get("margin_checks"))
    return {
        "run_id": diagnostic["run_id"],
        "diagnostic_id": diagnostic["diagnostic_id"],
        "record_status": diagnostic["status"],
        "run_interpretation": interpretation,
        "diagnostic": _file(path / "diagnostic.json"),
        "run_tree_sha256": hash_directory(path),
        "adapter_sha256": diagnostic.get("adapter", {}).get("sha256"),
        "optimizer_steps": diagnostic.get("optimizer_steps"),
        "margin_check_count": len(checks),
        "all_margins_moved_in_intended_direction": bool(checks)
        and all(item["moved_in_intended_direction"] is True for item in checks),
        "all_reload_checks_passed": bool(checks)
        and all(item["reload_within_tolerance"] is True for item in checks),
        "margin_checks": checks,
        "classification": diagnostic["classification"],
    }


def _preservation_summary(path: Path) -> Mapping[str, object]:
    manifest = _json(path / "manifest.json")
    return {
        "method_id": manifest["method_id"],
        "run_id": manifest["run_id"],
        "status": manifest["status"],
        "manifest": _file(path / "manifest.json"),
        "native_fixture": _file(path / "native-fixture.json"),
        "run_tree_sha256": hash_directory(path),
        "source_commit": manifest["repository"]["git_commit"],
        "source_git_tree": manifest["repository"]["git_tree"],
        "source_dirty": manifest["repository"]["git_dirty"],
        "summary": manifest["summary"],
        "results": manifest["results"],
        "data_custody": manifest["data_custody"],
        "classification": manifest["classification"],
    }


def _directory(path: Path) -> Mapping[str, object]:
    if not path.is_dir():
        raise ValueError(f"artifact directory is missing: {path}")
    files = [_file(item) for item in sorted(path.rglob("*")) if item.is_file()]
    return {
        "path": path.as_posix(),
        "tree_sha256": hash_directory(path),
        "file_count": len(files),
        "files": files,
    }


def _file(path: Path) -> Mapping[str, object]:
    data = path.read_bytes()
    return {
        "path": path.as_posix(),
        "sha256": hashlib.sha256(data).hexdigest(),
        "size_bytes": len(data),
    }


def _expected_file(path: Path, expected: str) -> Mapping[str, object]:
    record = dict(_file(path))
    if record["sha256"] != expected:
        raise ValueError(f"immutable file hash changed: {path}")
    record["expected_sha256"] = expected
    record["matches_expected"] = True
    return record


def _expected_directory(path: Path, expected: str) -> Mapping[str, object]:
    observed = hash_directory(path)
    if observed != expected:
        raise ValueError(f"immutable directory hash changed: {path}")
    return {
        "path": path.as_posix(),
        "tree_sha256": observed,
        "expected_sha256": expected,
        "matches_expected": True,
    }


def _json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_bytes())
    if not isinstance(value, dict):
        raise ValueError(f"expected object: {path}")
    return value


def _objects(value: object) -> Sequence[Mapping[str, Any]]:
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        return []
    return value


if __name__ == "__main__":
    raise SystemExit(main())
