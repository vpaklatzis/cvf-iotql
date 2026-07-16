"""Minimal command-line entry point for repository bootstrap checks."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import cast

from cvf_iotql import __version__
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

    parser.error(f"unsupported command: {command}")
