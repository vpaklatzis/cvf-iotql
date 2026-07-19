#!/usr/bin/env python3
"""Build or verify the Issue 016 successor preflight-statistics attestation."""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence

from cvf_iotql.training.issue016_preflight_statistics import (
    STATISTICS_ATTESTATION_PATH,
    build_preflight_statistics_artifacts,
)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    arguments = parser.parse_args(argv)
    artifacts = build_preflight_statistics_artifacts()
    if arguments.write:
        if (
            STATISTICS_ATTESTATION_PATH.exists()
            and STATISTICS_ATTESTATION_PATH.read_bytes() != artifacts.attestation_bytes
        ):
            raise RuntimeError(
                "refusing to overwrite immutable successor preflight attestation"
            )
        if not STATISTICS_ATTESTATION_PATH.exists():
            STATISTICS_ATTESTATION_PATH.parent.mkdir(parents=True, exist_ok=True)
            STATISTICS_ATTESTATION_PATH.write_bytes(artifacts.attestation_bytes)
    elif (
        not STATISTICS_ATTESTATION_PATH.exists()
        or STATISTICS_ATTESTATION_PATH.read_bytes() != artifacts.attestation_bytes
    ):
        raise RuntimeError(
            "successor preflight attestation differs from deterministic derivation"
        )
    print(
        json.dumps(
            {
                "artifact_path": STATISTICS_ATTESTATION_PATH.as_posix(),
                "file_sha256": artifacts.file_sha256,
                "payload_sha256": artifacts.payload_sha256,
                "configured_candidate_count": (
                    artifacts.diagnostics.configured_candidate_count
                ),
                "provider_response_count": (
                    artifacts.diagnostics.provider_response_count
                ),
                "raw_response_unique_count": (
                    artifacts.diagnostics.raw_response_unique_count
                ),
                "parsed_query_unique_count": (
                    artifacts.diagnostics.parsed_query_unique_count
                ),
                "protected_artifact_opens": [],
                "model_provider_invoked": False,
                "real_model_replay_performed": False,
                "status": "written" if arguments.write else "verified",
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
