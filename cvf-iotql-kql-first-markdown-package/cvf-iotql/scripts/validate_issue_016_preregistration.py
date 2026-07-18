"""Validate preregistration candidate v3 without protected split reads."""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from pathlib import Path

from cvf_iotql.training.preregistration import validate_preregistration_candidate

PROTOCOL = Path(
    "experiments/preregistration/pilot-scientific-protocol-candidate-v3.json"
)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--protocol", type=Path, default=PROTOCOL)
    arguments = parser.parse_args(argv)
    result = validate_preregistration_candidate(arguments.protocol)
    print(
        json.dumps(
            {
                "authorization_blockers": list(result.authorization_blockers),
                "file_sha256": result.file_sha256,
                "final_test_opened": result.final_test_opened,
                "protected_artifacts_opened_by_validator": list(
                    result.protected_artifacts_opened_by_validator
                ),
                "protocol_id": result.protocol_id,
                "protocol_version": result.protocol_version,
                "scientific_run_authorized": result.scientific_run_authorized,
                "status": result.status,
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
