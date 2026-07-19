#!/usr/bin/env python3
"""Validate Issue 016 successor statistics without model or protected-data access."""

from __future__ import annotations

import json

from cvf_iotql.training.issue016_preflight_statistics import (
    validate_preflight_statistics_attestation,
)


def main() -> int:
    result = validate_preflight_statistics_attestation()
    print(
        json.dumps(
            {
                "attestation_id": result.attestation_id,
                "file_sha256": result.file_sha256,
                "payload_sha256": result.payload_sha256,
                "configured_candidate_count": result.configured_candidate_count,
                "protected_artifact_opens": list(result.protected_artifact_opens),
                "real_model_replay_performed": result.real_model_replay_performed,
                "final_test_opened": result.final_test_opened,
                "status": "valid",
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
