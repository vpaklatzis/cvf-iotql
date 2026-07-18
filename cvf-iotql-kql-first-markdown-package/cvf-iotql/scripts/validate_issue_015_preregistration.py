#!/usr/bin/env python3
"""Validate the Issue 015G protocol candidate without opening protected splits."""

from __future__ import annotations

import argparse
from pathlib import Path

from cvf_iotql.training.preregistration import validate_preregistration_candidate

DEFAULT_PROTOCOL = Path(
    "experiments/preregistration/pilot-scientific-protocol-candidate-v1.json"
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--protocol", type=Path, default=DEFAULT_PROTOCOL)
    arguments = parser.parse_args()
    result = validate_preregistration_candidate(arguments.protocol)
    print(
        f"preregistration candidate valid: id={result.protocol_id}, "
        f"version={result.protocol_version}, sha256={result.file_sha256}, "
        f"scientific_run_authorized={str(result.scientific_run_authorized).lower()}, "
        "protected_artifacts_opened=0"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
