#!/usr/bin/env python3
"""Run the train-only Issue 016 terminal-valid Gemma best-of-four preflight."""

from __future__ import annotations

import argparse
from pathlib import Path

from cvf_iotql.backends.kql.config import load_kusto_settings
from cvf_iotql.models import (
    Gemma4Provider,
    load_gemma4_components,
    load_gemma4_model_config,
)
from cvf_iotql.training.issue016_preflight import (
    build_native_evaluator,
    load_issue016_preflight_config,
    load_preflight_prompt,
    managed_train_rate_native_fixture,
    measure_provider_stack,
    run_issue016_gemma_preflight,
)
from cvf_iotql.training.manifests import collect_repository_identity


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--kusto-config", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    arguments = parser.parse_args()

    repository = collect_repository_identity(require_clean=True)
    config = load_issue016_preflight_config(arguments.config)
    prompt = load_preflight_prompt(config)
    model_config = load_gemma4_model_config(config.model_config_path)
    components = load_gemma4_components(model_config)
    provider = Gemma4Provider(model_config, components)
    stack = measure_provider_stack(model_config, components.processor, prompt.messages)
    settings = load_kusto_settings(arguments.kusto_config)
    with managed_train_rate_native_fixture(
        settings,
        config,
        run_id=arguments.run_id,
    ) as session:
        outcome = run_issue016_gemma_preflight(
            config,
            run_id=arguments.run_id,
            provider=provider,
            stack=stack,
            evaluator=build_native_evaluator(session),
            native_fixture_evidence=session.evidence(),
            repository=repository,
        )
    print(
        "Issue 016 terminal Gemma preflight completed: "
        f"run_id={arguments.run_id}, "
        f"run_manifest_sha256={outcome.run_manifest.manifest_sha256}, "
        f"selection_sha256={outcome.selection_reference.file_sha256}, "
        f"custody_sha256={outcome.custody_record.sha256}, "
        f"run_disposition={outcome.selection.run_disposition.value}, "
        f"selected_candidate_id={outcome.selection.selected_candidate_id}, "
        "engineering_only=true, research_result=false"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
