#!/usr/bin/env python3
"""Validate the committed detached approval of preregistration v5."""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence

from cvf_iotql.training.preregistration_approval import (
    validate_issue_016_preregistration_approval,
)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--allow-uncommitted",
        action="store_true",
        help="Validate content before commit without opening the training gate.",
    )
    arguments = parser.parse_args(argv)
    result = validate_issue_016_preregistration_approval(
        require_committed=not arguments.allow_uncommitted
    )
    print(
        json.dumps(
            {
                "approval_file_sha256": result.approval_file_sha256,
                "approval_payload_sha256": result.approval_payload_sha256,
                "approval_record_committed": result.approval_record_committed,
                "approval_record_id": result.approval_record_id,
                "final_test_access_authorized": (result.final_test_access_authorized),
                "protected_artifact_opens": list(result.protected_artifact_opens),
                "reviewed_at_utc": result.reviewed_at_utc,
                "reviewed_source_commit": result.reviewed_source_commit,
                "reviewed_source_tree": result.reviewed_source_tree,
                "reviewer_id": result.reviewer_id,
                "scientific_training_authorized": (
                    result.scientific_training_authorized
                ),
                "status": (
                    "validated_committed"
                    if result.approval_record_committed
                    else "validated_content_uncommitted"
                ),
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
