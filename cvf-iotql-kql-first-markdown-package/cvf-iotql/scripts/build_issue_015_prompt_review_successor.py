"""Build or verify the Issue 015 successor prompt-review lineage."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections.abc import Sequence
from pathlib import Path

from cvf_iotql.feedback.operational import (
    canonical_json_bytes,
    load_operational_projection,
)
from cvf_iotql.models import load_gemma4_model_config, load_gemma4_processor
from cvf_iotql.training.prompt_review import (
    APPROVAL_REQUEST_PATH,
    COVERAGE_PATH,
    FRAMEWORK_MANIFEST_PATH,
    OLD_PACKET_DISPOSITION_PATH,
    PROJECTION_REVIEW_PATH,
    PROMPT_REVIEW_PATH,
    SEMANTIC_DIFF_PATH,
    SOURCE_TRAIN_PATH,
    SUCCESSOR_PREREGISTRATION_PATH,
    SUCCESSOR_TRAIN_PATH,
    build_approval_request,
    build_framework_input_manifest,
    build_old_packet_disposition,
    build_preregistration_v2,
    build_principle_coverage_matrix,
    build_projection_review_candidate,
    build_prompt_review_candidate,
    build_semantic_diff,
    canonical_pretty_json_bytes,
)
from cvf_iotql.training.split_artifacts import (
    build_successor_train_artifact,
    load_split_training_artifact,
    split_training_artifact_payload,
)

MODEL_CONFIG_PATH = Path("configs/models/gemma4_12b_primary.toml")


def main(argv: Sequence[str] | None = None) -> int:
    """Materialize new immutable files or verify their exact deterministic bytes."""
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    arguments = parser.parse_args(argv)

    source_bytes = SOURCE_TRAIN_PATH.read_bytes()
    source = load_split_training_artifact(SOURCE_TRAIN_PATH)
    projection = load_operational_projection(
        Path("data/annotations/pilot-operational-feedback-v1.json")
    )
    successor = build_successor_train_artifact(
        source,
        source_file_sha256=_sha256(source_bytes),
        projection=projection,
    )
    successor_bytes = (
        canonical_json_bytes(split_training_artifact_payload(successor)) + b"\n"
    )
    _materialize_or_check(SUCCESSOR_TRAIN_PATH, successor_bytes, write=arguments.write)
    successor_file_sha256 = _sha256(successor_bytes)

    model = load_gemma4_model_config(MODEL_CONFIG_PATH)
    processor = load_gemma4_processor(model)

    projection_review = build_projection_review_candidate()
    projection_review_bytes = canonical_pretty_json_bytes(projection_review)
    projection_review_sha256 = _sha256(projection_review_bytes)

    coverage = build_principle_coverage_matrix(successor)
    coverage_bytes = canonical_pretty_json_bytes(coverage)
    coverage_sha256 = _sha256(coverage_bytes)

    framework_manifest, prompt_rows = build_framework_input_manifest(
        SUCCESSOR_TRAIN_PATH,
        processor=processor,
    )
    framework_bytes = canonical_pretty_json_bytes(framework_manifest)
    framework_sha256 = _sha256(framework_bytes)

    prompt_packet = build_prompt_review_candidate(
        successor,
        projection_review=projection_review,
        coverage=coverage,
        framework_manifest=framework_manifest,
        prompt_rows=prompt_rows,
        projection_review_file_sha256=projection_review_sha256,
        coverage_file_sha256=coverage_sha256,
        framework_manifest_file_sha256=framework_sha256,
        train_file_sha256=successor_file_sha256,
    )
    prompt_packet_bytes = canonical_pretty_json_bytes(prompt_packet)
    prompt_packet_sha256 = _sha256(prompt_packet_bytes)

    old_disposition = build_old_packet_disposition(
        successor_packet_file_sha256=prompt_packet_sha256
    )
    old_disposition_bytes = canonical_pretty_json_bytes(old_disposition)

    approval = build_approval_request(
        projection_review=projection_review,
        projection_review_file_sha256=projection_review_sha256,
        prompt_packet=prompt_packet,
        prompt_packet_file_sha256=prompt_packet_sha256,
    )
    approval_bytes = canonical_pretty_json_bytes(approval)

    preregistration = build_preregistration_v2(
        train=successor,
        train_file_sha256=successor_file_sha256,
        projection_review_file_sha256=projection_review_sha256,
        prompt_packet_file_sha256=prompt_packet_sha256,
        coverage_file_sha256=coverage_sha256,
        framework_manifest_file_sha256=framework_sha256,
    )
    preregistration_bytes = canonical_pretty_json_bytes(preregistration)

    semantic_diff = build_semantic_diff(
        train=successor,
        prompt_rows=prompt_rows,
        preregistration=preregistration,
    )
    semantic_diff_bytes = canonical_pretty_json_bytes(semantic_diff)

    outputs = (
        (PROJECTION_REVIEW_PATH, projection_review_bytes),
        (COVERAGE_PATH, coverage_bytes),
        (FRAMEWORK_MANIFEST_PATH, framework_bytes),
        (PROMPT_REVIEW_PATH, prompt_packet_bytes),
        (SEMANTIC_DIFF_PATH, semantic_diff_bytes),
        (OLD_PACKET_DISPOSITION_PATH, old_disposition_bytes),
        (APPROVAL_REQUEST_PATH, approval_bytes),
        (SUCCESSOR_PREREGISTRATION_PATH, preregistration_bytes),
    )
    for path, data in outputs:
        _materialize_or_check(path, data, write=arguments.write)

    hashes = {
        SUCCESSOR_TRAIN_PATH.as_posix(): successor_file_sha256,
        **{path.as_posix(): _sha256(data) for path, data in outputs},
    }
    print(
        json.dumps(
            {
                "status": "written" if arguments.write else "verified",
                "artifact_sha256": hashes,
                "feedback_conditioned_prompt_count": 6,
                "feedback_free_transfer_prompt_count": 3,
                "scientific_training_authorized": False,
                "model_training_performed": False,
                "protected_split_artifacts_opened": [],
            },
            sort_keys=True,
        )
    )
    return 0


def _materialize_or_check(path: Path, data: bytes, *, write: bool) -> None:
    if write:
        _write_once(path, data)
        return
    try:
        observed = path.read_bytes()
    except OSError as error:
        raise RuntimeError(f"cannot verify {path}: {error}") from error
    if observed != data:
        raise RuntimeError(f"artifact differs from deterministic build: {path}")


def _write_once(path: Path, data: bytes) -> None:
    if path.exists():
        if path.read_bytes() != data:
            raise RuntimeError(f"refusing to overwrite immutable artifact: {path}")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def _sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


if __name__ == "__main__":
    raise SystemExit(main())
