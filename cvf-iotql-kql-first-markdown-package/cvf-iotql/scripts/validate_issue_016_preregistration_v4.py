#!/usr/bin/env python3
"""Validate terminal-valid preregistration v4 without protected reads."""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from pathlib import Path

from cvf_iotql.training.preregistration_v4 import PROTOCOL_PATH, validate_v4_candidate


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--protocol", type=Path, default=PROTOCOL_PATH)
    arguments = parser.parse_args(argv)
    result = validate_v4_candidate(arguments.protocol)
    print(
        json.dumps(
            {
                "authorization_blockers": list(result.authorization_blockers),
                "file_sha256": result.file_sha256,
                "payload_sha256": result.payload_sha256,
                "final_test_opened": result.final_test_opened,
                "protected_artifacts_opened_by_validator": list(
                    result.protected_artifacts_opened_by_validator
                ),
                "protocol_id": result.protocol_id,
                "protocol_version": result.protocol_version,
                "scientific_run_authorized": result.scientific_run_authorized,
                "status": "preregistration_candidate",
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
