"""Minimal command-line entry point for repository bootstrap checks."""

from __future__ import annotations

import argparse
import sys
import time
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
from cvf_iotql.config import DEFAULT_CONFIG_PATH, ConfigurationError, load_config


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
