"""Build or verify the immutable Issue 015G review and QD-02 audit packet."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections.abc import Mapping, Sequence
from pathlib import Path

from cvf_iotql.models import load_gemma4_model_config, load_gemma4_processor
from cvf_iotql.training.gate_closure import (
    APPROVED_CATALOG_PATH,
    CONTEXTUAL_CONFIG_PATH,
    EVALUATOR_CONTRACT_PATH,
    PROJECTION_PATH,
    build_operational_projection_review_packet,
    build_qd02_preservation_pair_audit,
    canonical_pretty_json_bytes,
)

REVIEW_PACKET_PATH = Path(
    "experiments/reviews/issue-015-operational-projection-review-packet-v1.json"
)
QD02_AUDIT_PATH = Path(
    "experiments/reviews/issue-015-qd02-preservation-pair-audit-v1.json"
)
APPROVAL_REQUEST_PATH = Path(
    "experiments/reviews/issue-015-operational-projection-approval-request-v1.json"
)


def main(argv: Sequence[str] | None = None) -> int:
    """Build exact processor-backed packet bytes or verify committed snapshots."""
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    arguments = parser.parse_args(argv)

    contextual_config = _load_contextual_config_model_path()
    model = load_gemma4_model_config(contextual_config)
    processor = load_gemma4_processor(model)
    packet = build_operational_projection_review_packet(processor)
    qd02 = build_qd02_preservation_pair_audit(processor)
    packet_bytes = canonical_pretty_json_bytes(packet)
    qd02_bytes = canonical_pretty_json_bytes(qd02)
    packet_file_sha256 = hashlib.sha256(packet_bytes).hexdigest()
    approval = _approval_request(
        packet,
        packet_file_sha256=packet_file_sha256,
        qd02_file_sha256=hashlib.sha256(qd02_bytes).hexdigest(),
    )
    approval_bytes = canonical_pretty_json_bytes(approval)

    outputs = (
        (REVIEW_PACKET_PATH, packet_bytes),
        (QD02_AUDIT_PATH, qd02_bytes),
        (APPROVAL_REQUEST_PATH, approval_bytes),
    )
    if arguments.write:
        for path, data in outputs:
            _write_once(path, data)
    else:
        for path, data in outputs:
            _require_exact(path, data)

    print(
        json.dumps(
            {
                "review_packet_path": REVIEW_PACKET_PATH.as_posix(),
                "review_packet_file_sha256": packet_file_sha256,
                "projection_file_sha256": packet["immutable_inputs"][
                    "operational_projection"
                ]["file_sha256"],
                "source_approved_catalog_canonical_sha256": packet["immutable_inputs"][
                    "approved_source_catalog"
                ]["canonical_sha256"],
                "qd02_audit_path": QD02_AUDIT_PATH.as_posix(),
                "qd02_audit_file_sha256": hashlib.sha256(qd02_bytes).hexdigest(),
                "approval_request_path": APPROVAL_REQUEST_PATH.as_posix(),
                "approval_request_file_sha256": hashlib.sha256(
                    approval_bytes
                ).hexdigest(),
                "review_status": "pending_human_review",
                "scientific_training_authorized": False,
            },
            sort_keys=True,
        )
    )
    return 0


def _load_contextual_config_model_path() -> Path:
    try:
        import tomllib

        root = tomllib.loads(CONTEXTUAL_CONFIG_PATH.read_text(encoding="utf-8"))
        ordinary_path = Path(root["ordinary_dpo_config_path"])
        ordinary = tomllib.loads(ordinary_path.read_text(encoding="utf-8"))
        return Path(ordinary["model_config_path"])
    except (OSError, KeyError, TypeError, tomllib.TOMLDecodeError) as error:
        raise RuntimeError(
            f"cannot resolve gate model configuration: {error}"
        ) from error


def _approval_request(
    packet: Mapping[str, object],
    *,
    packet_file_sha256: str,
    qd02_file_sha256: str,
) -> dict[str, object]:
    inputs = packet["immutable_inputs"]
    assert isinstance(inputs, dict)
    projection = inputs["operational_projection"]
    source = inputs["approved_source_catalog"]
    contract = inputs["evaluator_contract"]
    assert isinstance(projection, dict)
    assert isinstance(source, dict)
    assert isinstance(contract, dict)
    return {
        "schema_version": 1,
        "review_request_id": "pilot-operational-projection-approval-request-v1",
        "review_request_version": 1,
        "status": "pending_human_review",
        "reviewed_packet": {
            "packet_id": packet["packet_id"],
            "packet_version": packet["packet_version"],
            "packet_file_sha256": packet_file_sha256,
            "packet_payload_sha256": packet["packet_payload_sha256"],
        },
        "reviewed_projection": {
            "path": PROJECTION_PATH.as_posix(),
            "file_sha256": projection["file_sha256"],
            "records_sha256": projection["records_sha256"],
        },
        "source_approved_catalog": {
            "path": APPROVED_CATALOG_PATH.as_posix(),
            "file_sha256": source["file_sha256"],
            "canonical_sha256": source["canonical_sha256"],
            "review_basis_sha256": source["review_basis_sha256"],
        },
        "evaluator_contract": {
            "path": EVALUATOR_CONTRACT_PATH.as_posix(),
            "file_sha256": contract["file_sha256"],
            "records_sha256": contract["records_sha256"],
        },
        "supporting_qd02_audit": {
            "path": QD02_AUDIT_PATH.as_posix(),
            "file_sha256": qd02_file_sha256,
            "requested_assertions_all_passed": False,
            "known_gap": "immutable rejected completion uses 1m; generated candidate uses 5m",
        },
        "requested_human_attestations": {
            "reviewed_all_seven_projection_records": None,
            "model_visible_semantics_approved": None,
            "source_to_projection_diffs_approved": None,
            "model_evaluator_boundary_approved": None,
            "semantic_leakage_lint_reviewed": None,
            "all_nine_framework_prompts_reviewed": None,
            "qd02_visible_gap_acknowledged": None,
            "decision": None,
            "reviewer_id": None,
            "reviewer_role": None,
            "reviewer_confidence": None,
            "reviewed_at_utc": None,
        },
        "append_policy": {
            "approval_must_be_a_new_versioned_sidecar": True,
            "projection_must_not_be_modified": True,
            "automation_must_not_fill_human_fields": True,
            "scientific_training_blocked_until_acceptance": True,
        },
    }


def _write_once(path: Path, data: bytes) -> None:
    if path.exists():
        _require_exact(path, data)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def _require_exact(path: Path, expected: bytes) -> None:
    try:
        observed = path.read_bytes()
    except OSError as error:
        raise RuntimeError(
            f"cannot read committed gate packet {path}: {error}"
        ) from error
    if observed != expected:
        raise RuntimeError(f"gate packet differs from deterministic build: {path}")


if __name__ == "__main__":
    raise SystemExit(main())
