#!/usr/bin/env python3
"""Run one checkpoint through the six-case Issue 015G preservation diagnostic."""

from __future__ import annotations

import argparse
from datetime import UTC, datetime
from pathlib import Path

from cvf_iotql.backends.kql.config import load_kusto_settings
from cvf_iotql.backends.kql.execution import KustoBackend
from cvf_iotql.baselines import NativeCandidateEvaluator
from cvf_iotql.training.manifests import write_canonical_record
from cvf_iotql.training.native_diagnostics import (
    managed_native_pilot,
    native_fixture_sidecar,
)
from cvf_iotql.training.preservation_diagnostics import (
    load_preservation_diagnostic_config,
    run_preservation_diagnostic_method,
)


def _utc(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise argparse.ArgumentTypeError(str(error)) from error
    if parsed.tzinfo is None or parsed.utcoffset() != UTC.utcoffset(parsed):
        raise argparse.ArgumentTypeError("timestamp must be UTC")
    return parsed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--method-id", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--kusto-config", type=Path, required=True)
    parser.add_argument("--analysis-start", type=_utc)
    parser.add_argument("--analysis-end", type=_utc)
    parser.add_argument(
        "--initialize-pilot-fixture",
        action="store_true",
        help="initialize and detach a query-visible-only disposable pilot database",
    )
    arguments = parser.parse_args()
    settings = load_kusto_settings(arguments.kusto_config)
    config = load_preservation_diagnostic_config(arguments.config)
    if arguments.initialize_pilot_fixture:
        if arguments.analysis_start is not None or arguments.analysis_end is not None:
            parser.error(
                "--analysis-start/--analysis-end cannot accompany "
                "--initialize-pilot-fixture"
            )
        with managed_native_pilot(settings, run_id=arguments.run_id) as session:
            evaluator = NativeCandidateEvaluator(
                session.backend,
                backend_id="kusto-emulator-v1",
                database=session.database,
                analysis_start=session.materialized.analysis_start,
                analysis_end=session.materialized.analysis_end,
            )
            outcome = run_preservation_diagnostic_method(
                config,
                method_id=arguments.method_id,
                run_id=arguments.run_id,
                evaluator=evaluator,
            )
            sidecar = write_canonical_record(
                config.output_root
                / arguments.method_id
                / arguments.run_id
                / "native-fixture.json",
                native_fixture_sidecar(
                    session,
                    run_id=arguments.run_id,
                    outcome_path=outcome.manifest.path,
                    outcome_sha256=outcome.manifest.sha256,
                    outcome_status=outcome.status,
                ),
            )
    else:
        if arguments.analysis_start is None or arguments.analysis_end is None:
            parser.error(
                "--analysis-start and --analysis-end are required unless "
                "--initialize-pilot-fixture is used"
            )
        evaluator = NativeCandidateEvaluator(
            KustoBackend(settings),
            backend_id="kusto-emulator-v1",
            database=settings.database,
            analysis_start=arguments.analysis_start,
            analysis_end=arguments.analysis_end,
        )
        outcome = run_preservation_diagnostic_method(
            config,
            method_id=arguments.method_id,
            run_id=arguments.run_id,
            evaluator=evaluator,
        )
        sidecar = None
    print(
        f"preservation diagnostic {outcome.status}: run_id={outcome.run_id}, "
        f"manifest={outcome.manifest.path}, sha256={outcome.manifest.sha256}, "
        f"native_sidecar={None if sidecar is None else sidecar.path}, "
        "research_result=false"
    )
    return 0 if outcome.status == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
