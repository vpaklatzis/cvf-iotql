"""Minimal command-line entry point for repository bootstrap checks."""

from __future__ import annotations

import argparse
import sys
import tempfile
import time
from collections import Counter
from collections.abc import Sequence
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import cast

from cvf_iotql import __version__
from cvf_iotql.backends.base import BackendError, BackendErrorCode
from cvf_iotql.backends.kql.config import (
    DEFAULT_KUSTO_CONFIG,
    KustoConfigurationError,
    load_kusto_settings,
)
from cvf_iotql.backends.kql.docker import (
    DockerComposeController,
    DockerPrerequisiteError,
)
from cvf_iotql.backends.kql.execution import KustoBackend
from cvf_iotql.backends.kql.smoke import (
    SmokeFailure,
    run_managed_smoke,
    wait_until_healthy,
)
from cvf_iotql.baselines import (
    DEFAULT_BASELINE_CONFIG,
    BaselineCaseError,
    BaselineConfigurationError,
    NativeCandidateEvaluator,
    build_baseline_cases,
    load_baseline_config,
)
from cvf_iotql.compiler import (
    DEFAULT_COMPILED_ROOT,
    DEFAULT_COMPILER_CONFIG,
    CompilerArtifactError,
    CompilerAuditError,
    CompilerConfigurationError,
    FeedbackCompilerError,
    compile_feedback_dataset,
    load_compiler_config,
    write_compiled_artifacts,
)
from cvf_iotql.config import DEFAULT_CONFIG_PATH, ConfigurationError, load_config
from cvf_iotql.feedback import (
    DEFAULT_FEEDBACK_CATALOG,
    DEFAULT_FEEDBACK_POLICY,
    CatalogQualityReport,
    FeedbackCatalogError,
    FeedbackPolicyError,
    QualityGate,
    evaluate_feedback_catalog,
    load_feedback_catalog,
    load_feedback_policy,
)
from cvf_iotql.generation import (
    DEFAULT_GENERATED_ROOT,
    DEFAULT_GENERATOR_CONFIG,
    DEFAULT_HIDDEN_LABEL_ROOT,
    GenerationError,
    audit_kusto_schema,
    audit_pilot,
    build_artifact_hashes,
    collect_repository_provenance,
    generate_pilot,
    load_generator_config,
    write_pilot_artifacts,
)
from cvf_iotql.retrieval import (
    DEFAULT_RETRIEVAL_CONFIG,
    FeedbackIndexError,
    RetrievalConfigurationError,
    build_feedback_index,
    load_retrieval_policy,
)
from cvf_iotql.training import (
    DEFAULT_12B_CONTEXTUAL_DPO_CONFIG,
    DEFAULT_12B_DPO_CONFIG,
    DEFAULT_12B_SFT_CONFIG,
    DEFAULT_E4B_SFT_CONFIG,
    DEFAULT_FROZEN_SFT_CHECKPOINT,
    DEFAULT_SFT_GATE_CONFIG,
    AdapterVerificationStatus,
    ContextualDPOConfigurationError,
    ContextualPreferenceDatasetError,
    DPOConfigurationError,
    FrozenSFTCheckpointError,
    ManifestError,
    PreferenceDatasetError,
    RunStatus,
    SFTConfigurationError,
    SFTDatasetError,
    SFTGateConfigurationError,
    SFTGateError,
    SFTGateStatus,
    build_contextual_preference_dataset,
    build_preference_dataset,
    build_sft_dataset,
    hash_python_source_tree,
    load_contextual_dpo_training_config,
    load_dpo_training_config,
    load_frozen_sft_checkpoint,
    load_sft_gate_candidate,
    load_sft_gate_resources,
    load_sft_training_config,
    resolve_contextual_preference_dataset,
    run_contextual_dpo_smoke,
    run_dpo_smoke,
    run_gemma4_preflight,
    run_managed_sft_gate,
    run_sft_smoke,
    validate_frozen_sft_checkpoint_artifacts,
    verify_adapter,
    verify_contextual_dpo_adapter,
    verify_dpo_adapter,
)


def build_parser() -> argparse.ArgumentParser:
    """Build the public command-line parser."""
    parser = argparse.ArgumentParser(
        prog="cvf_iotql",
        description="Local synthetic-data and KQL utilities for CVF-IoTQL.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )

    commands = parser.add_subparsers(dest="command")
    validate = commands.add_parser(
        "validate-config",
        help="validate a local TOML configuration without contacting a service",
    )
    validate.add_argument(
        "path",
        nargs="?",
        type=Path,
        default=DEFAULT_CONFIG_PATH,
        help=f"configuration path (default: {DEFAULT_CONFIG_PATH})",
    )

    generate = commands.add_parser(
        "generate-pilot",
        help="generate deterministic synthetic pilot telemetry and private labels",
    )
    _add_generator_config_argument(generate)
    generate.add_argument(
        "--generated-root",
        type=Path,
        default=DEFAULT_GENERATED_ROOT,
        help=f"query-visible output root (default: {DEFAULT_GENERATED_ROOT})",
    )
    generate.add_argument(
        "--hidden-label-root",
        type=Path,
        default=DEFAULT_HIDDEN_LABEL_ROOT,
        help=f"private label output root (default: {DEFAULT_HIDDEN_LABEL_ROOT})",
    )

    validate_data = commands.add_parser(
        "validate-data",
        help="verify deterministic hashes, schemas, and hidden-label separation",
    )
    _add_generator_config_argument(validate_data)

    validate_feedback = commands.add_parser(
        "validate-feedback",
        help="validate contextual feedback drafts and human release eligibility",
    )
    validate_feedback.add_argument(
        "--catalog",
        type=Path,
        default=DEFAULT_FEEDBACK_CATALOG,
        help=f"feedback catalog path (default: {DEFAULT_FEEDBACK_CATALOG})",
    )
    validate_feedback.add_argument(
        "--policy",
        type=Path,
        default=DEFAULT_FEEDBACK_POLICY,
        help=f"feedback policy path (default: {DEFAULT_FEEDBACK_POLICY})",
    )
    validate_feedback.add_argument(
        "--require-release-ready",
        action="store_true",
        help="also require human authorship, confidence, review, and adjudication gates",
    )

    compile_feedback = commands.add_parser(
        "compile-feedback",
        help="compile release-ready analyst feedback into audited local records",
    )
    compile_feedback.add_argument(
        "--config",
        type=Path,
        default=DEFAULT_COMPILER_CONFIG,
        help=f"compiler configuration path (default: {DEFAULT_COMPILER_CONFIG})",
    )

    validate_baselines = commands.add_parser(
        "validate-baselines",
        help="validate paired baseline cases and fixed budgets without a model",
    )
    validate_baselines.add_argument(
        "--config",
        type=Path,
        default=DEFAULT_BASELINE_CONFIG,
        help=f"baseline configuration path (default: {DEFAULT_BASELINE_CONFIG})",
    )
    validate_baselines.add_argument(
        "--retrieval-config",
        type=Path,
        default=DEFAULT_RETRIEVAL_CONFIG,
        help=(
            f"RAG retrieval configuration path (default: {DEFAULT_RETRIEVAL_CONFIG})"
        ),
    )
    validate_baselines.add_argument(
        "--compiler-config",
        type=Path,
        default=DEFAULT_COMPILER_CONFIG,
        help=f"compiler configuration path (default: {DEFAULT_COMPILER_CONFIG})",
    )
    compile_feedback.add_argument(
        "--output-root",
        type=Path,
        default=DEFAULT_COMPILED_ROOT,
        help=f"compiled dataset root (default: {DEFAULT_COMPILED_ROOT})",
    )

    validate_sft = commands.add_parser(
        "validate-sft-configs",
        help="validate pinned Gemma SFT profiles and train-only data without a model",
    )
    validate_sft.add_argument(
        "--config",
        type=Path,
        action="append",
        dest="configs",
        help="SFT profile to validate; may be repeated",
    )
    validate_dpo = commands.add_parser(
        "validate-dpo-configs",
        help="validate fixed-reference DPO profiles and train-only pairs offline",
    )
    validate_dpo.add_argument(
        "--config",
        type=Path,
        action="append",
        dest="configs",
        help="DPO profile to validate; may be repeated",
    )
    validate_contextual_dpo = commands.add_parser(
        "validate-contextual-dpo-configs",
        help=(
            "validate contextual-preservation DPO profiles and train-only pairs offline"
        ),
    )
    validate_contextual_dpo.add_argument(
        "--config",
        type=Path,
        action="append",
        dest="configs",
        help="contextual DPO profile to validate; may be repeated",
    )
    validate_sft_gate = commands.add_parser(
        "validate-sft-gate",
        help="validate the frozen 12B development gate without model or Kusto contact",
    )
    validate_sft_gate.add_argument(
        "--config",
        type=Path,
        default=DEFAULT_SFT_GATE_CONFIG,
        help=f"SFT gate configuration path (default: {DEFAULT_SFT_GATE_CONFIG})",
    )
    validate_frozen_sft = commands.add_parser(
        "validate-frozen-sft",
        help="validate the frozen 12B checkpoint metadata and optional local evidence",
    )
    validate_frozen_sft.add_argument(
        "--config",
        type=Path,
        default=DEFAULT_FROZEN_SFT_CHECKPOINT,
        help=(f"frozen SFT checkpoint path (default: {DEFAULT_FROZEN_SFT_CHECKPOINT})"),
    )
    validate_frozen_sft.add_argument(
        "--metadata-only",
        action="store_true",
        help="validate committed metadata without requiring ignored local artifacts",
    )

    model = commands.add_parser(
        "model",
        help="run explicit local Gemma model preflight or adapter verification",
    )
    model_commands = model.add_subparsers(dest="model_command", required=True)
    preflight = model_commands.add_parser(
        "preflight",
        help="load and inspect one pinned Gemma QLoRA profile",
    )
    _add_sft_config_argument(preflight)
    preflight.add_argument("--run-id", required=True, help="immutable run identifier")
    preflight.add_argument(
        "--output-root",
        type=Path,
        default=Path("experiments/outputs/preflight"),
        help="repository-local ignored preflight artifact root",
    )
    verify = model_commands.add_parser(
        "verify-adapter",
        help="reload an adapter and record raw output before strict parsing",
    )
    _add_sft_config_argument(verify)
    verify.add_argument("--adapter", type=Path, required=True)
    verify.add_argument("--run-id", required=True, help="immutable run identifier")
    verify.add_argument(
        "--output-root",
        type=Path,
        default=Path("experiments/outputs/verification"),
        help="repository-local ignored verification artifact root",
    )
    verify.add_argument(
        "--kusto-config",
        type=Path,
        help="optional local Kusto config for causal native execution",
    )
    verify.add_argument(
        "--analysis-start",
        type=_utc_datetime_argument,
        help="required UTC lower bound when --kusto-config is supplied",
    )
    verify.add_argument(
        "--analysis-end",
        type=_utc_datetime_argument,
        help="required UTC upper bound when --kusto-config is supplied",
    )
    verify.add_argument(
        "--execution-timeout-seconds",
        type=float,
        default=30.0,
        help="explicit correctness-only native query timeout (default: 30)",
    )
    verify_dpo = model_commands.add_parser(
        "verify-dpo-adapter",
        help="reload a DPO adapter and record one raw output before strict parsing",
    )
    _add_dpo_config_argument(verify_dpo)
    verify_dpo.add_argument("--adapter", type=Path, required=True)
    verify_dpo.add_argument("--run-id", required=True, help="immutable run identifier")
    verify_dpo.add_argument(
        "--output-root",
        type=Path,
        default=Path("experiments/outputs/verification"),
        help="repository-local ignored verification artifact root",
    )
    verify_dpo.add_argument(
        "--kusto-config",
        type=Path,
        help="optional local Kusto config for causal native execution",
    )
    verify_dpo.add_argument(
        "--analysis-start",
        type=_utc_datetime_argument,
        help="required UTC lower bound when --kusto-config is supplied",
    )
    verify_dpo.add_argument(
        "--analysis-end",
        type=_utc_datetime_argument,
        help="required UTC upper bound when --kusto-config is supplied",
    )
    verify_dpo.add_argument(
        "--execution-timeout-seconds",
        type=float,
        default=30.0,
        help="explicit correctness-only native query timeout (default: 30)",
    )
    verify_contextual_dpo = model_commands.add_parser(
        "verify-contextual-dpo-adapter",
        help=(
            "reload a contextual adapter and record one non-applicable raw "
            "output before strict parsing"
        ),
    )
    _add_contextual_dpo_config_argument(verify_contextual_dpo)
    verify_contextual_dpo.add_argument("--adapter", type=Path, required=True)
    verify_contextual_dpo.add_argument(
        "--run-id", required=True, help="immutable run identifier"
    )
    verify_contextual_dpo.add_argument(
        "--output-root",
        type=Path,
        default=Path("experiments/outputs/verification"),
        help="repository-local ignored verification artifact root",
    )
    verify_contextual_dpo.add_argument(
        "--kusto-config",
        type=Path,
        help="optional local Kusto config for causal native execution",
    )
    verify_contextual_dpo.add_argument(
        "--analysis-start",
        type=_utc_datetime_argument,
        help="required UTC lower bound when --kusto-config is supplied",
    )
    verify_contextual_dpo.add_argument(
        "--analysis-end",
        type=_utc_datetime_argument,
        help="required UTC upper bound when --kusto-config is supplied",
    )
    verify_contextual_dpo.add_argument(
        "--execution-timeout-seconds",
        type=float,
        default=30.0,
        help="explicit correctness-only native query timeout (default: 30)",
    )
    evaluate_gate = model_commands.add_parser(
        "evaluate-sft-gate",
        help="evaluate one immutable strict adapter output without loading a model",
    )
    evaluate_gate.add_argument(
        "--gate-config",
        type=Path,
        default=DEFAULT_SFT_GATE_CONFIG,
        help=f"SFT gate configuration path (default: {DEFAULT_SFT_GATE_CONFIG})",
    )
    evaluate_gate.add_argument("--raw-output", type=Path, required=True)
    evaluate_gate.add_argument("--run-id", required=True, help="immutable run ID")
    evaluate_gate.add_argument(
        "--kusto-config",
        type=Path,
        default=DEFAULT_KUSTO_CONFIG,
        help=f"Kusto configuration path (default: {DEFAULT_KUSTO_CONFIG})",
    )
    evaluate_gate.add_argument(
        "--output-root",
        type=Path,
        default=Path("experiments/outputs/gates"),
        help="repository-local ignored gate artifact root",
    )

    train = commands.add_parser(
        "train",
        help="run an explicit bounded local adapter-training command",
    )
    train_commands = train.add_subparsers(dest="train_command", required=True)
    sft = train_commands.add_parser(
        "sft",
        help="run completion-only Gemma QLoRA SFT",
    )
    _add_sft_config_argument(sft)
    sft.add_argument("--run-id", required=True, help="immutable run identifier")
    sft.add_argument(
        "--max-steps",
        type=int,
        help="positive smoke override no larger than the committed profile",
    )
    dpo = train_commands.add_parser(
        "dpo",
        help="run fixed-reference ordinary Gemma DPO from the frozen SFT adapter",
    )
    _add_dpo_config_argument(dpo)
    dpo.add_argument("--run-id", required=True, help="immutable run identifier")
    dpo.add_argument(
        "--max-steps",
        type=int,
        help="positive smoke override no larger than the committed profile",
    )
    contextual_dpo = train_commands.add_parser(
        "contextual-dpo",
        help=(
            "run fixed-reference contextual and preservation Gemma DPO from "
            "the frozen SFT adapter"
        ),
    )
    _add_contextual_dpo_config_argument(contextual_dpo)
    contextual_dpo.add_argument(
        "--run-id", required=True, help="immutable run identifier"
    )
    contextual_dpo.add_argument(
        "--max-steps",
        type=int,
        help="positive smoke override no larger than the committed profile",
    )

    kusto = commands.add_parser(
        "kusto",
        help="manage the local correctness-only Kusto emulator harness",
    )
    kusto_commands = kusto.add_subparsers(dest="kusto_command", required=True)
    for name, help_text in (
        ("health", "check the local emulator management endpoint"),
        ("up", "start the loopback-only Docker Compose service"),
        ("initialize", "create the configured database and IoTTelemetry schema"),
        ("smoke", "run the disposable exact-count correctness smoke test"),
    ):
        command_parser = kusto_commands.add_parser(name, help=help_text)
        _add_kusto_config_argument(command_parser)
    down = kusto_commands.add_parser(
        "down", help="stop the repository's Docker Compose service"
    )
    _add_kusto_config_argument(down)
    down.add_argument(
        "--remove-volumes",
        action="store_true",
        help="also remove the harness-owned database volume",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI and return a process exit code."""
    parser = build_parser()
    arguments = parser.parse_args(argv)
    command = cast(str | None, arguments.command)

    if command is None:
        parser.print_help()
        return 0

    if command == "validate-config":
        path = cast(Path, arguments.path)
        try:
            config = load_config(path)
        except ConfigurationError as error:
            print(f"Configuration invalid: {error}", file=sys.stderr)
            return 2

        print(
            f"Configuration valid: {path} "
            f"(backend={config.backend}, synthetic_data_only=true)"
        )
        return 0

    if command == "generate-pilot":
        return _run_generate_pilot(arguments)

    if command == "validate-data":
        return _run_validate_data(arguments)

    if command == "validate-feedback":
        return _run_validate_feedback(arguments)

    if command == "compile-feedback":
        return _run_compile_feedback(arguments)

    if command == "validate-baselines":
        return _run_validate_baselines(arguments)

    if command == "validate-sft-configs":
        return _run_validate_sft_configs(arguments)

    if command == "validate-dpo-configs":
        return _run_validate_dpo_configs(arguments)

    if command == "validate-contextual-dpo-configs":
        return _run_validate_contextual_dpo_configs(arguments)

    if command == "validate-sft-gate":
        return _run_validate_sft_gate(arguments)

    if command == "validate-frozen-sft":
        return _run_validate_frozen_sft(arguments)

    if command == "model":
        return _run_model_command(arguments)

    if command == "train":
        return _run_train_command(arguments)

    if command == "kusto":
        return _run_kusto_command(arguments)

    parser.error(f"unsupported command: {command}")


def _add_kusto_config_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--config",
        type=Path,
        default=DEFAULT_KUSTO_CONFIG,
        help=f"Kusto configuration path (default: {DEFAULT_KUSTO_CONFIG})",
    )


def _add_generator_config_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--config",
        type=Path,
        default=DEFAULT_GENERATOR_CONFIG,
        help=(
            f"pilot generator configuration path (default: {DEFAULT_GENERATOR_CONFIG})"
        ),
    )


def _add_sft_config_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--config",
        type=Path,
        default=DEFAULT_E4B_SFT_CONFIG,
        help=f"SFT configuration path (default: {DEFAULT_E4B_SFT_CONFIG})",
    )


def _add_dpo_config_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--config",
        type=Path,
        default=DEFAULT_12B_DPO_CONFIG,
        help=f"DPO configuration path (default: {DEFAULT_12B_DPO_CONFIG})",
    )


def _add_contextual_dpo_config_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--config",
        type=Path,
        default=DEFAULT_12B_CONTEXTUAL_DPO_CONFIG,
        help=(
            "contextual DPO configuration path "
            f"(default: {DEFAULT_12B_CONTEXTUAL_DPO_CONFIG})"
        ),
    )


def _utc_datetime_argument(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise argparse.ArgumentTypeError(f"invalid UTC datetime: {error}") from error
    if parsed.utcoffset() != timedelta(0):
        raise argparse.ArgumentTypeError("datetime must use the UTC offset")
    return parsed


def _run_generate_pilot(arguments: argparse.Namespace) -> int:
    config_path = cast(Path, arguments.config)
    generated_root = cast(Path, arguments.generated_root)
    hidden_label_root = cast(Path, arguments.hidden_label_root)
    try:
        config = load_generator_config(config_path)
        pilot = generate_pilot(config)
        artifacts = write_pilot_artifacts(
            pilot,
            provenance=collect_repository_provenance(),
            generated_root=generated_root,
            hidden_label_root=hidden_label_root,
        )
    except (OSError, ValueError) as error:
        print(f"Pilot generation failed: {error}", file=sys.stderr)
        return 1

    print(
        f"Generated synthetic pilot {artifacts.dataset_id}: "
        f"telemetry_rows={artifacts.telemetry_rows}, "
        f"devices={artifacts.device_count}, "
        f"hidden_labels={artifacts.hidden_label_count}"
    )
    print(
        f"Query-visible artifacts: {artifacts.query_visible_directory} "
        f"(telemetry_sha256={artifacts.hashes.telemetry})"
    )
    print(
        f"Private label artifacts: {artifacts.hidden_label_directory} "
        f"(labels_sha256={artifacts.hashes.hidden_labels})"
    )
    return 0


def _run_compile_feedback(arguments: argparse.Namespace) -> int:
    config_path = cast(Path, arguments.config)
    output_root = cast(Path, arguments.output_root)
    try:
        config = load_compiler_config(config_path)
        dataset = compile_feedback_dataset(config)
        artifacts = write_compiled_artifacts(dataset, output_root=output_root)
    except (
        CompilerArtifactError,
        CompilerAuditError,
        CompilerConfigurationError,
        FeedbackCatalogError,
        FeedbackCompilerError,
        FeedbackPolicyError,
    ) as error:
        print(f"Feedback compilation failed: {error}", file=sys.stderr)
        return 1

    deferred = tuple(
        item.mutation_code
        for item in dataset.manifest.requested_mutations
        if item.disposition.value == "explicitly_deferred"
    )
    print(
        f"Compiled feedback dataset {dataset.manifest.dataset_id}: "
        f"records={artifacts.record_count}, "
        f"source_episodes={len({record.source_feedback_episode_id for record in dataset.records})}, "
        f"deferred_mutations=[{','.join(deferred)}]"
    )
    print(f"Records: {artifacts.records_path} (sha256={artifacts.records_sha256})")
    print(f"Manifest: {artifacts.manifest_path}")
    return 0


def _run_validate_baselines(arguments: argparse.Namespace) -> int:
    config_path = cast(Path, arguments.config)
    retrieval_config_path = cast(Path, arguments.retrieval_config)
    compiler_config_path = cast(Path, arguments.compiler_config)
    try:
        config = load_baseline_config(config_path)
        retrieval_policy = load_retrieval_policy(retrieval_config_path)
        compiler_config = load_compiler_config(compiler_config_path)
        dataset = compile_feedback_dataset(compiler_config)
        cases = build_baseline_cases(dataset)
        index = build_feedback_index(dataset, retrieval_policy)
    except (
        BaselineCaseError,
        BaselineConfigurationError,
        CompilerAuditError,
        CompilerConfigurationError,
        FeedbackCatalogError,
        FeedbackCompilerError,
        FeedbackPolicyError,
        FeedbackIndexError,
        RetrievalConfigurationError,
    ) as error:
        print(f"Baseline validation failed: {error}", file=sys.stderr)
        return 1

    splits = Counter(case.split.value for case in cases)
    rendered_splits = ",".join(
        f"{split}={count}" for split, count in sorted(splits.items())
    )
    print(
        f"Baseline policy {config.policy_id} valid: "
        f"config_sha256={config.config_sha256}, "
        f"cases={len(cases)}, splits=[{rendered_splits}], "
        f"candidate_count={config.candidate_count}, "
        f"provider_retry_count={config.provider_retry_count}, "
        f"syntax_repair_attempts={config.syntax_repair_attempts}, "
        f"max_output_tokens={config.max_output_tokens}, "
        f"retrieval_policy={retrieval_policy.policy_id}, "
        f"retrieval_config_sha256={retrieval_policy.config_sha256}, "
        f"index_documents={len(index.documents)}, "
        f"index_sha256={index.index_sha256}, "
        "methods=[frozen,prompt_only,rag], model_contacted=false"
    )
    return 0


def _run_validate_sft_configs(arguments: argparse.Namespace) -> int:
    requested = cast(list[Path] | None, arguments.configs)
    config_paths = (
        tuple(requested)
        if requested
        else (DEFAULT_E4B_SFT_CONFIG, DEFAULT_12B_SFT_CONFIG)
    )
    reports: list[str] = []
    try:
        for path in config_paths:
            config = load_sft_training_config(path)
            dataset = build_sft_dataset(config)
            reports.append(
                f"{config.training_id}:model={config.model.model_id}@"
                f"{config.model.model_revision},records={len(dataset.conversations)},"
                f"split=train,record_type=sft,dataset_sha256="
                f"{dataset.training_dataset_sha256},config_sha256="
                f"{config.config_sha256}"
            )
    except (SFTConfigurationError, SFTDatasetError, ValueError) as error:
        print(f"SFT configuration validation failed: {error}", file=sys.stderr)
        return 1
    print("SFT configurations valid: " + "; ".join(reports) + ", model_contacted=false")
    return 0


def _run_validate_dpo_configs(arguments: argparse.Namespace) -> int:
    requested = cast(list[Path] | None, arguments.configs)
    config_paths = (
        tuple(requested)
        if requested
        else tuple(
            Path(f"configs/training/gemma4_12b_dpo_seed_{seed}.toml")
            for seed in (14001, 14002, 14003)
        )
    )
    reports: list[str] = []
    try:
        for path in config_paths:
            config = load_dpo_training_config(path)
            dataset = build_preference_dataset(config)
            reports.append(
                f"{config.training_id}:seed={config.seed},"
                f"records={len(dataset.pairs)},split=train,record_type=preference,"
                f"pair_type={config.pair_type},preservation=0,transfer=0,"
                f"dataset_sha256={dataset.preference_dataset_sha256},"
                f"framework_dataset_sha256="
                f"{config.expected_framework_dataset_sha256},"
                f"config_sha256={config.config_sha256}"
            )
    except (DPOConfigurationError, PreferenceDatasetError, ValueError) as error:
        print(f"DPO configuration validation failed: {error}", file=sys.stderr)
        return 1
    print(
        "DPO configurations valid: "
        + "; ".join(reports)
        + ", model_contacted=false, kusto_contacted=false, "
        "hidden_labels_available_to_model=false"
    )
    return 0


def _run_validate_contextual_dpo_configs(arguments: argparse.Namespace) -> int:
    requested = cast(list[Path] | None, arguments.configs)
    config_paths = (
        tuple(requested)
        if requested
        else tuple(
            Path(f"configs/training/gemma4_12b_contextual_dpo_seed_{seed}.toml")
            for seed in (14001, 14002, 14003)
        )
    )
    reports: list[str] = []
    try:
        for path in config_paths:
            config = load_contextual_dpo_training_config(path)
            observed_code_hash = hash_python_source_tree()
            code_binding_current = observed_code_hash == config.expected_code_sha256
            if not code_binding_current and config.schema_version == 2:
                raise ContextualDPOConfigurationError(
                    "Python source tree hash differs from contextual profile: "
                    f"observed={observed_code_hash}"
                )
            dataset = build_contextual_preference_dataset(config)
            ordinary = build_preference_dataset(config.ordinary_dpo_config)
            disabled = resolve_contextual_preference_dataset(
                replace(config, contextual_enabled=False)
            )
            if disabled != ordinary:
                raise ContextualPreferenceDatasetError(
                    "disabled contextual mode is not exactly ordinary Issue 014 DPO"
                )
            reports.append(
                f"{config.training_id}:seed={config.seed},"
                f"records={len(dataset.pairs)},split=train,"
                f"preference={dataset.selected_preference_count},"
                f"preservation={dataset.selected_preservation_count},"
                f"transfer={dataset.selected_transfer_count},"
                f"dataset_sha256={dataset.preference_dataset_sha256},"
                f"framework_dataset_sha256="
                f"{config.expected_framework_dataset_sha256},"
                f"ordinary_dataset_sha256="
                f"{ordinary.preference_dataset_sha256},"
                f"ordinary_disabled_exact=true,"
                f"expected_code_sha256={config.expected_code_sha256},"
                f"observed_code_sha256={observed_code_hash},"
                f"code_binding_current={str(code_binding_current).lower()},"
                f"historical_only={str(config.schema_version == 1).lower()},"
                f"config_sha256={config.config_sha256}"
            )
    except (
        ContextualDPOConfigurationError,
        ContextualPreferenceDatasetError,
        PreferenceDatasetError,
        ValueError,
    ) as error:
        print(
            f"Contextual DPO configuration validation failed: {error}",
            file=sys.stderr,
        )
        return 1
    print(
        "Contextual DPO configurations valid: "
        + "; ".join(reports)
        + ", model_contacted=false, kusto_contacted=false, "
        "final_test_records_used=false, hidden_labels_available_to_model=false"
    )
    return 0


def _run_validate_sft_gate(arguments: argparse.Namespace) -> int:
    config_path = cast(Path, arguments.config)
    try:
        resources = load_sft_gate_resources(config_path)
    except (SFTGateConfigurationError, ValueError) as error:
        print(f"SFT development gate validation failed: {error}", file=sys.stderr)
        return 1
    config = resources.config
    print(
        f"SFT development gate {config.gate_id} valid: "
        f"config_sha256={config.config_sha256}, "
        f"model={config.expected_model_id}@{config.expected_model_revision}, "
        f"training_dataset_sha256={resources.dataset.training_dataset_sha256}, "
        f"source_record_id={resources.source.record_id}, "
        f"output_policy={config.output_conformance_policy_id}, "
        f"cases={len(config.behavior_case_ids)}, candidate_count=1, retries=0, "
        "repairs=0, model_contacted=false, kusto_contacted=false"
    )
    return 0


def _run_validate_frozen_sft(arguments: argparse.Namespace) -> int:
    config_path = cast(Path, arguments.config)
    metadata_only = cast(bool, arguments.metadata_only)
    try:
        checkpoint = load_frozen_sft_checkpoint(config_path)
        if not metadata_only:
            validate_frozen_sft_checkpoint_artifacts(checkpoint)
    except (FrozenSFTCheckpointError, ManifestError, ValueError) as error:
        print(f"Frozen SFT checkpoint validation failed: {error}", file=sys.stderr)
        return 1
    evidence = "not_required" if metadata_only else "verified"
    gate_record_sha256 = getattr(checkpoint, "gate_record_sha256", "not_applicable")
    print(
        f"Frozen SFT checkpoint {checkpoint.checkpoint_id} valid: "
        f"config_sha256={checkpoint.config_sha256}, "
        f"adapter_sha256={checkpoint.adapter_sha256}, "
        f"gate_record_sha256={gate_record_sha256}, "
        f"local_evidence={evidence}, model_contacted=false, kusto_contacted=false, "
        "research_result=false"
    )
    return 0


def _run_model_command(arguments: argparse.Namespace) -> int:
    action = cast(str, arguments.model_command)
    if action == "evaluate-sft-gate":
        return _run_evaluate_sft_gate(arguments)
    if action == "verify-contextual-dpo-adapter":
        config_path = cast(Path, arguments.config)
        adapter_path = cast(Path, arguments.adapter)
        run_id = cast(str, arguments.run_id)
        output_root = cast(Path, arguments.output_root)
        kusto_config = cast(Path | None, arguments.kusto_config)
        analysis_start = cast(datetime | None, arguments.analysis_start)
        analysis_end = cast(datetime | None, arguments.analysis_end)
        timeout_seconds = cast(float, arguments.execution_timeout_seconds)
        try:
            contextual_config = load_contextual_dpo_training_config(config_path)
            native_values = (kusto_config, analysis_start, analysis_end)
            if any(value is not None for value in native_values) and any(
                value is None for value in native_values
            ):
                raise ValueError(
                    "--kusto-config, --analysis-start, and --analysis-end "
                    "must be supplied together"
                )
            evaluator = None
            if kusto_config is not None:
                assert analysis_start is not None and analysis_end is not None
                settings = load_kusto_settings(kusto_config)
                evaluator = NativeCandidateEvaluator(
                    KustoBackend(settings),
                    backend_id="kusto-emulator-v1",
                    database=settings.database,
                    analysis_start=analysis_start,
                    analysis_end=analysis_end,
                )
            outcome = verify_contextual_dpo_adapter(
                contextual_config,
                adapter_path=adapter_path,
                run_id=run_id,
                evaluator=evaluator,
                execution_timeout_seconds=timeout_seconds,
                output_root=output_root,
            )
        except (
            ContextualDPOConfigurationError,
            ContextualPreferenceDatasetError,
            KustoConfigurationError,
            ManifestError,
            ValueError,
        ) as error:
            print(
                f"Contextual DPO adapter verification failed: {error}",
                file=sys.stderr,
            )
            return 1
        print(
            f"Contextual DPO adapter verification {outcome.status.value}: "
            f"adapter_sha256={outcome.adapter_sha256}, "
            f"raw_output="
            f"{None if outcome.raw_output is None else outcome.raw_output.path}, "
            f"record={outcome.verification.path}, pair_type="
            "non_applicable_preservation, candidate_count=1, retries=0, "
            f"repairs=0, native_execution="
            f"{outcome.status is AdapterVerificationStatus.EXECUTED}, "
            "research_result=false"
        )
        return (
            0
            if outcome.status
            in {
                AdapterVerificationStatus.STATIC_VALID_NOT_EXECUTED,
                AdapterVerificationStatus.EXECUTED,
            }
            else 1
        )
    if action == "verify-dpo-adapter":
        config_path = cast(Path, arguments.config)
        adapter_path = cast(Path, arguments.adapter)
        run_id = cast(str, arguments.run_id)
        output_root = cast(Path, arguments.output_root)
        kusto_config = cast(Path | None, arguments.kusto_config)
        analysis_start = cast(datetime | None, arguments.analysis_start)
        analysis_end = cast(datetime | None, arguments.analysis_end)
        timeout_seconds = cast(float, arguments.execution_timeout_seconds)
        try:
            dpo_config = load_dpo_training_config(config_path)
            native_values = (kusto_config, analysis_start, analysis_end)
            if any(value is not None for value in native_values) and any(
                value is None for value in native_values
            ):
                raise ValueError(
                    "--kusto-config, --analysis-start, and --analysis-end "
                    "must be supplied together"
                )
            evaluator = None
            if kusto_config is not None:
                assert analysis_start is not None and analysis_end is not None
                settings = load_kusto_settings(kusto_config)
                evaluator = NativeCandidateEvaluator(
                    KustoBackend(settings),
                    backend_id="kusto-emulator-v1",
                    database=settings.database,
                    analysis_start=analysis_start,
                    analysis_end=analysis_end,
                )
            outcome = verify_dpo_adapter(
                dpo_config,
                adapter_path=adapter_path,
                run_id=run_id,
                evaluator=evaluator,
                execution_timeout_seconds=timeout_seconds,
                output_root=output_root,
            )
        except (
            DPOConfigurationError,
            ManifestError,
            PreferenceDatasetError,
            ValueError,
        ) as error:
            print(f"DPO adapter verification failed: {error}", file=sys.stderr)
            return 1
        print(
            f"DPO adapter verification {outcome.status.value}: "
            f"adapter_sha256={outcome.adapter_sha256}, "
            f"raw_output="
            f"{None if outcome.raw_output is None else outcome.raw_output.path}, "
            f"record={outcome.verification.path}, candidate_count=1, retries=0, "
            f"repairs=0, native_execution="
            f"{outcome.status is AdapterVerificationStatus.EXECUTED}, "
            "research_result=false"
        )
        return (
            0
            if outcome.status
            in {
                AdapterVerificationStatus.STATIC_VALID_NOT_EXECUTED,
                AdapterVerificationStatus.EXECUTED,
            }
            else 1
        )
    config_path = cast(Path, arguments.config)
    run_id = cast(str, arguments.run_id)
    try:
        config = load_sft_training_config(config_path)
        if action == "preflight":
            output_root = cast(Path, arguments.output_root)
            manifest, written = run_gemma4_preflight(
                config,
                run_id=run_id,
                output_root=output_root,
            )
            allocated = manifest.memory.peak_allocated_bytes
            reserved = manifest.memory.peak_reserved_bytes
            print(
                f"Gemma preflight {manifest.status.value}: "
                f"model={manifest.model.model_id}@{manifest.model.model_revision}, "
                f"manifest={written.path}, peak_allocated_bytes={allocated}, "
                f"peak_reserved_bytes={reserved}, research_result=false"
            )
            if manifest.failure is not None:
                print(
                    f"Gemma preflight failure: stage={manifest.failure.stage}, "
                    f"type={manifest.failure.error_type}, "
                    f"message={manifest.failure.message}",
                    file=sys.stderr,
                )
            return 0 if manifest.status is RunStatus.COMPLETED else 1

        if action == "verify-adapter":
            adapter_path = cast(Path, arguments.adapter)
            output_root = cast(Path, arguments.output_root)
            kusto_config = cast(Path | None, arguments.kusto_config)
            analysis_start = cast(datetime | None, arguments.analysis_start)
            analysis_end = cast(datetime | None, arguments.analysis_end)
            timeout_seconds = cast(float, arguments.execution_timeout_seconds)
            native_values = (kusto_config, analysis_start, analysis_end)
            if any(value is not None for value in native_values) and any(
                value is None for value in native_values
            ):
                raise ValueError(
                    "--kusto-config, --analysis-start, and --analysis-end "
                    "must be supplied together"
                )
            evaluator = None
            if kusto_config is not None:
                assert analysis_start is not None and analysis_end is not None
                settings = load_kusto_settings(kusto_config)
                evaluator = NativeCandidateEvaluator(
                    KustoBackend(settings),
                    backend_id="kusto-emulator-v1",
                    database=settings.database,
                    analysis_start=analysis_start,
                    analysis_end=analysis_end,
                )
            outcome = verify_adapter(
                config,
                adapter_path=adapter_path,
                run_id=run_id,
                evaluator=evaluator,
                execution_timeout_seconds=timeout_seconds,
                output_root=output_root,
            )
            print(
                f"Adapter verification {outcome.status.value}: "
                f"adapter_sha256={outcome.adapter_sha256}, "
                f"record={outcome.verification.path}, "
                f"native_execution={outcome.status is AdapterVerificationStatus.EXECUTED}, "
                "research_result=false"
            )
            return (
                0
                if outcome.status
                in {
                    AdapterVerificationStatus.STATIC_VALID_NOT_EXECUTED,
                    AdapterVerificationStatus.EXECUTED,
                }
                else 1
            )
    except (
        KustoConfigurationError,
        ManifestError,
        SFTConfigurationError,
        SFTDatasetError,
        ValueError,
    ) as error:
        print(f"Gemma model {action} failed: {error}", file=sys.stderr)
        return 1
    raise AssertionError(f"unhandled model command: {action}")


def _run_evaluate_sft_gate(arguments: argparse.Namespace) -> int:
    gate_config = cast(Path, arguments.gate_config)
    raw_output = cast(Path, arguments.raw_output)
    run_id = cast(str, arguments.run_id)
    kusto_config = cast(Path, arguments.kusto_config)
    output_root = cast(Path, arguments.output_root)
    try:
        resources = load_sft_gate_resources(gate_config)
        candidate = load_sft_gate_candidate(resources, raw_output)
        settings = load_kusto_settings(kusto_config)
        outcome = run_managed_sft_gate(
            resources,
            candidate,
            settings=settings,
            run_id=run_id,
            output_root=output_root,
        )
    except (
        KustoConfigurationError,
        ManifestError,
        SFTGateConfigurationError,
        SFTGateError,
        ValueError,
    ) as error:
        print(
            f"SFT development gate failed before native execution: {error}",
            file=sys.stderr,
        )
        return 1
    print(
        f"SFT development gate {outcome.status.value}: "
        f"gate_record={outcome.gate_record.path}, "
        f"evaluation_record="
        f"{None if outcome.evaluation_record is None else outcome.evaluation_record.path}, "
        "research_result=false, performance_benchmark=false"
    )
    return 0 if outcome.status is SFTGateStatus.PASSED else 1


def _run_train_command(arguments: argparse.Namespace) -> int:
    action = cast(str, arguments.train_command)
    config_path = cast(Path, arguments.config)
    run_id = cast(str, arguments.run_id)
    max_steps = cast(int | None, arguments.max_steps)
    if action == "contextual-dpo":
        try:
            contextual_config = load_contextual_dpo_training_config(config_path)
            contextual_manifest, written = run_contextual_dpo_smoke(
                contextual_config,
                run_id=run_id,
                max_steps=max_steps,
            )
        except (
            ContextualDPOConfigurationError,
            ContextualPreferenceDatasetError,
            DPOConfigurationError,
            ManifestError,
            PreferenceDatasetError,
            ValueError,
        ) as error:
            print(
                f"Contextual DPO training failed before manifest creation: {error}",
                file=sys.stderr,
            )
            return 1
        print(
            f"Contextual DPO smoke {contextual_manifest.status.value}: "
            f"model={contextual_manifest.model.model_id}@"
            f"{contextual_manifest.model.model_revision}, "
            f"contextual_enabled={contextual_config.contextual_enabled}, "
            f"optimizer_steps={contextual_manifest.completed_optimizer_steps}, "
            f"reference_unchanged="
            f"{contextual_manifest.fixed_reference_unchanged}, "
            f"reference_logps_reloaded="
            f"{contextual_manifest.reference_logps_reloaded}, "
            f"preference_records="
            f"{contextual_manifest.selected_preference_count}, "
            f"preservation_records="
            f"{contextual_manifest.selected_preservation_count}, "
            f"transfer_records={contextual_manifest.selected_transfer_count}, "
            f"adapter_sha256={contextual_manifest.adapter_sha256}, "
            f"manifest={written.path}, "
            f"peak_allocated_bytes="
            f"{contextual_manifest.memory.peak_allocated_bytes}, "
            f"peak_reserved_bytes="
            f"{contextual_manifest.memory.peak_reserved_bytes}, "
            "research_result=false, performance_benchmark=false"
        )
        if contextual_manifest.failure is not None:
            print(
                "Contextual DPO smoke failure: "
                f"stage={contextual_manifest.failure.stage}, "
                f"type={contextual_manifest.failure.error_type}, "
                f"message={contextual_manifest.failure.message}",
                file=sys.stderr,
            )
        return 0 if contextual_manifest.status is RunStatus.COMPLETED else 1
    if action == "dpo":
        try:
            dpo_config = load_dpo_training_config(config_path)
            dpo_manifest, written = run_dpo_smoke(
                dpo_config,
                run_id=run_id,
                max_steps=max_steps,
            )
        except (
            DPOConfigurationError,
            ManifestError,
            PreferenceDatasetError,
            ValueError,
        ) as error:
            print(
                f"DPO training failed before manifest creation: {error}",
                file=sys.stderr,
            )
            return 1
        print(
            f"DPO smoke {dpo_manifest.status.value}: "
            f"model={dpo_manifest.model.model_id}@{dpo_manifest.model.model_revision}, "
            f"optimizer_steps={dpo_manifest.completed_optimizer_steps}, "
            f"reference_unchanged={dpo_manifest.fixed_reference_unchanged}, "
            f"reference_logps_reloaded={dpo_manifest.reference_logps_reloaded}, "
            f"preservation_records={dpo_manifest.selected_preservation_count}, "
            f"adapter_sha256={dpo_manifest.adapter_sha256}, manifest={written.path}, "
            f"peak_allocated_bytes={dpo_manifest.memory.peak_allocated_bytes}, "
            f"peak_reserved_bytes={dpo_manifest.memory.peak_reserved_bytes}, "
            "research_result=false, performance_benchmark=false"
        )
        if dpo_manifest.failure is not None:
            print(
                f"DPO smoke failure: stage={dpo_manifest.failure.stage}, "
                f"type={dpo_manifest.failure.error_type}, "
                f"message={dpo_manifest.failure.message}",
                file=sys.stderr,
            )
        return 0 if dpo_manifest.status is RunStatus.COMPLETED else 1
    if action != "sft":
        raise AssertionError(f"unhandled train command: {action}")
    try:
        config = load_sft_training_config(config_path)
        manifest, written = run_sft_smoke(
            config,
            run_id=run_id,
            max_steps=max_steps,
        )
    except (ManifestError, SFTConfigurationError, SFTDatasetError, ValueError) as error:
        print(f"SFT training failed before manifest creation: {error}", file=sys.stderr)
        return 1
    print(
        f"SFT smoke {manifest.status.value}: "
        f"model={manifest.model.model_id}@{manifest.model.model_revision}, "
        f"optimizer_steps={manifest.completed_optimizer_steps}, "
        f"adapter_sha256={manifest.adapter_sha256}, manifest={written.path}, "
        f"peak_allocated_bytes={manifest.memory.peak_allocated_bytes}, "
        f"peak_reserved_bytes={manifest.memory.peak_reserved_bytes}, "
        "research_result=false"
    )
    if manifest.failure is not None:
        print(
            f"SFT smoke failure: stage={manifest.failure.stage}, "
            f"type={manifest.failure.error_type}, message={manifest.failure.message}",
            file=sys.stderr,
        )
    return 0 if manifest.status is RunStatus.COMPLETED else 1


def _run_validate_data(arguments: argparse.Namespace) -> int:
    config_path = cast(Path, arguments.config)
    try:
        config = load_generator_config(config_path)
        first = generate_pilot(config)
        second = generate_pilot(config)
        audit_pilot(first)
        audit_pilot(second)
        first_hashes = build_artifact_hashes(first)
        second_hashes = build_artifact_hashes(second)
        if first_hashes != second_hashes:
            raise GenerationError(
                "same seed and configuration produced different content hashes"
            )
        if first_hashes.resolved_config != first.config_sha256:
            raise GenerationError(
                "resolved configuration bytes do not match config_sha256"
            )
        with tempfile.TemporaryDirectory(prefix="cvf-iotql-data-audit-") as root:
            temporary_root = Path(root)
            write_pilot_artifacts(
                first,
                provenance=collect_repository_provenance(),
                generated_root=temporary_root / "generated",
                hidden_label_root=temporary_root / "labels",
            )
        audit_kusto_schema(
            (
                Path("scripts/kusto/create_iot_telemetry.kql"),
                Path("scripts/kusto/create_iot_telemetry_mapping.kql"),
            )
        )
    except (OSError, ValueError) as error:
        print(f"Data validation failed: {error}", file=sys.stderr)
        return 1

    print(
        "Synthetic pilot data valid: "
        f"telemetry_rows={len(first.telemetry)}, "
        f"hidden_labels={len(first.hidden_labels)}, "
        f"telemetry_sha256={first_hashes.telemetry}, "
        f"labels_sha256={first_hashes.hidden_labels}"
    )
    return 0


def _run_validate_feedback(arguments: argparse.Namespace) -> int:
    catalog_path = cast(Path, arguments.catalog)
    policy_path = cast(Path, arguments.policy)
    require_release_ready = cast(bool, arguments.require_release_ready)
    try:
        policy = load_feedback_policy(policy_path)
        catalog = load_feedback_catalog(catalog_path)
        report = evaluate_feedback_catalog(catalog, policy)
    except (FeedbackCatalogError, FeedbackPolicyError) as error:
        print(f"Feedback validation failed: {error}", file=sys.stderr)
        return 1

    print(
        f"Feedback catalog {report.catalog_id} evaluated: "
        f"catalog_sha256={report.catalog_sha256}, "
        f"policy_sha256={report.policy_sha256}, "
        f"episodes={report.episode_count}, "
        f"mutation_families={len(report.implemented_mutation_codes)}, "
        f"abstentions={report.abstention_episode_count}, "
        f"implemented_mutations=[{','.join(report.implemented_mutation_codes)}], "
        f"deferred_mutations=[{','.join(report.deferred_mutation_codes)}], "
        f"analyst_reviews={len(catalog.analyst_reviews)}, "
        f"machine_passed={report.machine_pass_count}, "
        f"release_ready={report.release_ready_count}"
    )
    if not report.all_machine_quality_passed:
        _print_feedback_issues(report, gate=QualityGate.MACHINE)
        return 1
    if require_release_ready and not report.all_release_ready:
        print(
            "Feedback release validation failed: human release gates remain open.",
            file=sys.stderr,
        )
        _print_feedback_issues(report, gate=QualityGate.RELEASE)
        return 1
    return 0


def _print_feedback_issues(report: CatalogQualityReport, *, gate: QualityGate) -> None:
    issues = (
        issue
        for issue in (
            *report.catalog_issues,
            *(
                issue
                for episode_report in report.episode_reports
                for issue in episode_report.issues
            ),
        )
        if issue.gate is gate
    )
    counts = Counter(issue.code.value for issue in issues)
    rendered = ", ".join(f"{code}={count}" for code, count in sorted(counts.items()))
    print(f"Feedback {gate.value} issues: {rendered}", file=sys.stderr)


def _run_kusto_command(arguments: argparse.Namespace) -> int:
    action = cast(str, arguments.kusto_command)
    config_path = cast(Path, arguments.config)
    try:
        settings = load_kusto_settings(config_path)
        backend = KustoBackend(settings)
        controller = DockerComposeController(settings)

        if action == "health":
            status = backend.healthcheck()
            output = sys.stdout if status.healthy else sys.stderr
            print(
                f"Kusto health {'ok' if status.healthy else 'failed'}: "
                f"{status.endpoint} ({status.detail})",
                file=output,
            )
            return 0 if status.healthy else 1

        if action == "up":
            status = backend.healthcheck()
            if status.healthy:
                print(f"Kusto emulator is already healthy at {settings.endpoint}")
                return 0
            controller.up()
            wait_until_healthy(
                backend,
                timeout_seconds=settings.startup_timeout_seconds,
                poll_seconds=settings.health_poll_seconds,
                monotonic=time.monotonic,
                sleep=time.sleep,
            )
            print(f"Kusto emulator is healthy at {settings.endpoint}")
            return 0

        if action == "down":
            remove_volumes = cast(bool, arguments.remove_volumes)
            controller.down(remove_volumes=remove_volumes)
            suffix = " and removed its volume" if remove_volumes else ""
            print(f"Stopped the CVF-IoTQL Kusto service{suffix}")
            return 0

        if action == "initialize":
            status = backend.healthcheck()
            if not status.healthy:
                raise BackendError(
                    BackendErrorCode.UNAVAILABLE,
                    f"Kusto endpoint unavailable at {status.endpoint}: {status.detail}",
                    retryable=True,
                )
            backend.initialize()
            print(f"Initialized IoTTelemetry in local database {settings.database}")
            return 0

        if action == "smoke":
            run_managed_smoke(
                settings,
                backend=backend,
                controller=controller,
                report=lambda message: print(message, flush=True),
            )
            return 0
    except (
        BackendError,
        DockerPrerequisiteError,
        KustoConfigurationError,
        SmokeFailure,
    ) as error:
        print(f"Kusto {action} failed: {error}", file=sys.stderr)
        return 1

    raise AssertionError(f"unhandled Kusto command: {action}")
