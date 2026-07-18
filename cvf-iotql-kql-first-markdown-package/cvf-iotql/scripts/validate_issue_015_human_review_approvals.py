"""Validate detached Issue 015 projection and prompt human approvals."""

from __future__ import annotations

import json

from cvf_iotql.training.review_approvals import (
    validate_issue_015_human_review_approvals,
)


def main() -> int:
    """Validate exact approval bindings without opening protected split files."""
    result = validate_issue_015_human_review_approvals()
    print(
        json.dumps(
            {
                "final_test_access_authorized": result.final_test_access_authorized,
                "projection_approval_file_sha256": (
                    result.projection_approval_file_sha256
                ),
                "projection_approval_record_id": (result.projection_approval_record_id),
                "prompt_approval_file_sha256": result.prompt_approval_file_sha256,
                "prompt_approval_record_id": result.prompt_approval_record_id,
                "protected_split_artifacts_opened": list(
                    result.protected_split_artifacts_opened
                ),
                "reviewed_at_utc": result.reviewed_at_utc,
                "reviewer_id": result.reviewer_id,
                "scientific_training_authorized": (
                    result.scientific_training_authorized
                ),
                "status": "validated",
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
