"""Minimal command-line entry point for repository bootstrap checks."""

from __future__ import annotations

import argparse
import sys
import tempfile
import time
from collections import Counter
from collections.abc import Sequence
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
