#!/usr/bin/env python3
"""Build or verify protocol-complete preregistration candidate v5."""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from pathlib import Path

from cvf_iotql.training.preregistration_v5 import (
    PROTOCOL_PATH,
    REVIEW_REQUEST_PATH,
    SEMANTIC_DIFF_PATH,
    build_v5_artifacts,
)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    arguments = parser.parse_args(argv)
    artifacts = build_v5_artifacts()
    outputs = (
        (PROTOCOL_PATH, artifacts.protocol_bytes),
        (SEMANTIC_DIFF_PATH, artifacts.semantic_diff_bytes),
        (REVIEW_REQUEST_PATH, artifacts.review_request_bytes),
    )
    for path, data in outputs:
        _materialize_or_check(path, data, write=arguments.write)
    print(
        json.dumps(
            {
                "artifact_sha256": {
                    PROTOCOL_PATH.as_posix(): artifacts.protocol_file_sha256,
                    SEMANTIC_DIFF_PATH.as_posix(): (
                        artifacts.semantic_diff_file_sha256
                    ),
                    REVIEW_REQUEST_PATH.as_posix(): (
                        artifacts.review_request_file_sha256
                    ),
                },
                "payload_sha256": {
                    "protocol": artifacts.protocol["protocol_payload_sha256"],
                    "semantic_diff": artifacts.semantic_diff["diff_payload_sha256"],
                    "review_request": artifacts.review_request[
                        "request_payload_sha256"
                    ],
                },
                "semantic_change_count": artifacts.semantic_diff["change_count"],
                "authorization_blockers": artifacts.protocol["authorization_blockers"],
                "protected_artifact_opens": [],
                "final_test_opened": False,
                "real_model_replay_performed": False,
                "scientific_training_performed": False,
                "scientific_run_authorized": False,
                "status": "written" if arguments.write else "verified",
            },
            sort_keys=True,
        )
    )
    return 0


def _materialize_or_check(path: Path, data: bytes, *, write: bool) -> None:
    if write:
        if path.exists() and path.read_bytes() != data:
            raise RuntimeError(f"refusing to overwrite immutable artifact: {path}")
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        return
    if not path.exists() or path.read_bytes() != data:
        raise RuntimeError(f"artifact differs from deterministic build: {path}")


if __name__ == "__main__":
    raise SystemExit(main())
