"""Render, but never append, one exact Issue 009 analyst review record."""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from datetime import datetime

from cvf_iotql.domain import ReviewDecision
from cvf_iotql.feedback import load_feedback_catalog
from cvf_iotql.feedback.review import (
    analyst_review_payload,
    build_analyst_catalog_review,
)


def main(argv: Sequence[str] | None = None) -> int:
    """Print a hash-bound review record only from explicit human inputs."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--review-id", required=True)
    parser.add_argument("--reviewer-id", required=True)
    parser.add_argument("--reviewer-role", required=True)
    parser.add_argument(
        "--decision",
        required=True,
        choices=(ReviewDecision.ACCEPT.value,),
        help="Only a separately communicated human acceptance can use this renderer.",
    )
    parser.add_argument("--approved-confidence", required=True, type=float)
    parser.add_argument(
        "--created-at",
        required=True,
        help="Actual approval timestamp in UTC, for example 2026-07-17T20:30:00Z.",
    )
    parser.add_argument("--comment", action="append", default=[])
    args = parser.parse_args(argv)
    created_at = datetime.fromisoformat(args.created_at.replace("Z", "+00:00"))
    review = build_analyst_catalog_review(
        load_feedback_catalog(),
        review_id=args.review_id,
        reviewer_id=args.reviewer_id,
        reviewer_role=args.reviewer_role,
        decision=ReviewDecision(args.decision),
        approved_confidence=args.approved_confidence,
        comments=tuple(args.comment),
        created_at=created_at,
    )
    print(json.dumps(analyst_review_payload(review), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
