#!/usr/bin/env python3
"""Reload and execute the corrected one-step ordinary-DPO engineering smoke."""

from __future__ import annotations

import argparse
from pathlib import Path

from cvf_iotql.backends.kql.config import load_kusto_settings
from cvf_iotql.baselines import NativeCandidateEvaluator
from cvf_iotql.training import load_dpo_training_config, verify_dpo_adapter
from cvf_iotql.training.adapters import AdapterVerificationStatus
from cvf_iotql.training.manifests import write_canonical_record
from cvf_iotql.training.native_diagnostics import (
    managed_native_pilot,
    native_fixture_sidecar,
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--adapter", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--kusto-config", type=Path, required=True)
    parser.add_argument(
        "--output-root",
        type=Path,
        default=Path("experiments/outputs/verification/issue-015g-ordinary-dpo"),
    )
    arguments = parser.parse_args()
    settings = load_kusto_settings(arguments.kusto_config)
    config = load_dpo_training_config(arguments.config)
    with managed_native_pilot(settings, run_id=arguments.run_id) as session:
        evaluator = NativeCandidateEvaluator(
            session.backend,
            backend_id="kusto-emulator-v1",
            database=session.database,
            analysis_start=session.materialized.analysis_start,
            analysis_end=session.materialized.analysis_end,
        )
        outcome = verify_dpo_adapter(
            config,
            adapter_path=arguments.adapter,
            run_id=arguments.run_id,
            evaluator=evaluator,
            execution_timeout_seconds=settings.request_timeout_seconds,
            output_root=arguments.output_root,
        )
        sidecar = write_canonical_record(
            arguments.output_root / arguments.run_id / "native-fixture.json",
            native_fixture_sidecar(
                session,
                run_id=arguments.run_id,
                outcome_path=outcome.verification.path,
                outcome_sha256=outcome.verification.sha256,
                outcome_status=outcome.status.value,
            ),
        )
    print(
        f"ordinary-DPO engineering smoke {outcome.status.value}: "
        f"verification={outcome.verification.path}, "
        f"verification_sha256={outcome.verification.sha256}, "
        f"native_sidecar={sidecar.path}, native_sidecar_sha256={sidecar.sha256}, "
        "candidate_count=1, retries=0, repairs=0, max_output_tokens=768, "
        "research_result=false"
    )
    return 0 if outcome.status is AdapterVerificationStatus.EXECUTED else 1


if __name__ == "__main__":
    raise SystemExit(main())
