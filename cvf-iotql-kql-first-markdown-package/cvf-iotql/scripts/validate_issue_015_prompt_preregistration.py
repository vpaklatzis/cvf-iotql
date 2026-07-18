"""Validate the successor prompt-contract preregistration without protected reads."""

from __future__ import annotations

import json
from pathlib import Path

from cvf_iotql.training.preregistration import validate_preregistration_candidate

PROTOCOL = Path(
    "experiments/preregistration/pilot-scientific-protocol-candidate-v2.json"
)


def main() -> int:
    """Validate the pending candidate and report explicit protected-read custody."""
    result = validate_preregistration_candidate(PROTOCOL)
    print(
        json.dumps(
            {
                "protocol_id": result.protocol_id,
                "protocol_version": result.protocol_version,
                "file_sha256": result.file_sha256,
                "status": result.status,
                "scientific_run_authorized": result.scientific_run_authorized,
                "authorization_blockers": list(result.authorization_blockers),
                "final_test_opened": result.final_test_opened,
                "protected_artifacts_opened_by_validator": list(
                    result.protected_artifacts_opened_by_validator
                ),
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
