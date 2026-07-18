#!/usr/bin/env python3
"""Run one immutable engineering-only Issue 015G preference diagnostic."""

from __future__ import annotations

import argparse
from pathlib import Path

from cvf_iotql.training.preference_sanity import (
    load_preference_sanity_config,
    run_preference_sanity_diagnostic,
)

DEFAULT_CONFIG = Path("configs/training/issue_015_gate_preference_diagnostics.json")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--diagnostic-id", required=True)
    parser.add_argument("--run-id", required=True)
    arguments = parser.parse_args()
    config = load_preference_sanity_config(arguments.config)
    outcome = run_preference_sanity_diagnostic(
        config,
        diagnostic_id=arguments.diagnostic_id,
        run_id=arguments.run_id,
    )
    print(
        f"preference diagnostic {outcome.status}: run_id={outcome.run_id}, "
        f"record={outcome.record.path}, sha256={outcome.record.sha256}, "
        f"adapter_sha256={outcome.adapter_sha256}, research_result=false"
    )
    return 0 if outcome.status == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
