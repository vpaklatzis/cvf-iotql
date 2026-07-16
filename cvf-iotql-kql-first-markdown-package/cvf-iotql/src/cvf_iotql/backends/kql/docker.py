"""Docker Compose lifecycle and emulator-host prerequisite checks."""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from cvf_iotql.backends.kql.config import KustoSettings

_SUPPORTED_ARCHITECTURES: Final = frozenset({"x86_64", "amd64"})
_REQUIRED_CPU_FLAGS: Final = frozenset({"sse4_2", "avx2"})
_COMPOSE_PROJECT: Final = "cvf-iotql"


class DockerPrerequisiteError(RuntimeError):
    """Raised when the local host cannot safely start the emulator."""


@dataclass(frozen=True, slots=True)
class HostPrerequisites:
    """Observed capabilities used to produce actionable startup failures."""

    architecture: str
    cpu_flags: frozenset[str]
    docker_available: bool
    daemon_available: bool
    compose_available: bool
    eula_accepted: bool


def prerequisite_errors(
    prerequisites: HostPrerequisites,
    *,
    require_eula: bool,
) -> tuple[str, ...]:
    """Return deterministic user-facing errors for unsupported hosts."""
    errors: list[str] = []
    architecture = prerequisites.architecture.casefold()
    if architecture not in _SUPPORTED_ARCHITECTURES:
        errors.append(
            f"unsupported architecture {prerequisites.architecture!r}; "
            "the Kusto emulator requires x86_64/amd64"
        )
    missing_flags = sorted(_REQUIRED_CPU_FLAGS - prerequisites.cpu_flags)
    if missing_flags:
        errors.append(
            "unsupported CPU; missing required instruction flags: "
            + ", ".join(missing_flags)
        )
    if not prerequisites.docker_available:
        errors.append("Docker is not installed or is not available on PATH")
    elif not prerequisites.daemon_available:
        errors.append(
            "Docker is installed but the daemon is unavailable; start Docker and "
            "verify access with `docker info`"
        )
    if prerequisites.docker_available and not prerequisites.compose_available:
        errors.append(
            "Docker Compose is unavailable; install the `docker compose` plugin"
        )
    if require_eula and not prerequisites.eula_accepted:
        errors.append(
            "Kusto emulator license acceptance is required; review the Microsoft "
            "Software License Terms, then explicitly export ACCEPT_KUSTO_EULA=Y"
        )
    return tuple(errors)


class DockerComposeController:
    """Manage only the repository's namespaced Compose service."""

    def __init__(
        self,
        settings: KustoSettings,
        *,
        environ: Mapping[str, str] | None = None,
    ) -> None:
        self.settings = settings
        self.environ = dict(os.environ if environ is None else environ)
        self.docker_executable = shutil.which("docker")

    def ensure_prerequisites(self, *, require_eula: bool) -> HostPrerequisites:
        """Inspect host and Docker capabilities without changing container state."""
        docker_available = self.docker_executable is not None
        daemon_available = False
        compose_available = False
        if docker_available:
            daemon_available = self._probe(["info", "--format", "{{.ServerVersion}}"])
            compose_available = self._probe(["compose", "version"])
        prerequisites = HostPrerequisites(
            architecture=platform.machine(),
            cpu_flags=_read_cpu_flags(),
            docker_available=docker_available,
            daemon_available=daemon_available,
            compose_available=compose_available,
            eula_accepted=self.environ.get("ACCEPT_KUSTO_EULA") == "Y",
        )
        errors = prerequisite_errors(prerequisites, require_eula=require_eula)
        if errors:
            raise DockerPrerequisiteError("; ".join(errors))
        if not self.settings.compose_file.is_file():
            raise DockerPrerequisiteError(
                f"Docker Compose file does not exist: {self.settings.compose_file}"
            )
        return prerequisites

    def up(self) -> None:
        """Start the local-only Kusto Compose service."""
        self.ensure_prerequisites(require_eula=True)
        self._run_compose(["up", "-d"], timeout=self.settings.startup_timeout_seconds)

    def down(self, *, remove_volumes: bool = False) -> None:
        """Stop only this repository's service and optionally remove its volume."""
        self.ensure_prerequisites(require_eula=False)
        arguments = ["down", "--remove-orphans"]
        if remove_volumes:
            arguments.append("--volumes")
        self._run_compose(arguments, timeout=self.settings.startup_timeout_seconds)

    def _probe(self, arguments: Sequence[str]) -> bool:
        if self.docker_executable is None:
            return False
        try:
            result = subprocess.run(
                [self.docker_executable, *arguments],
                check=False,
                capture_output=True,
                text=True,
                timeout=10,
                env=self.environ,
            )
        except (OSError, subprocess.TimeoutExpired):
            return False
        return result.returncode == 0

    def _run_compose(self, arguments: Sequence[str], *, timeout: float) -> None:
        if self.docker_executable is None:
            raise DockerPrerequisiteError("Docker is not available on PATH")
        command = [
            self.docker_executable,
            "compose",
            "--project-name",
            _COMPOSE_PROJECT,
            "--file",
            str(self.settings.compose_file),
            *arguments,
        ]
        try:
            result = subprocess.run(
                command,
                check=False,
                capture_output=True,
                text=True,
                timeout=timeout,
                env=self.environ,
            )
        except subprocess.TimeoutExpired as error:
            raise DockerPrerequisiteError(
                f"Docker Compose did not finish within {timeout:g} seconds"
            ) from error
        except OSError as error:
            detail = error.strerror or type(error).__name__
            raise DockerPrerequisiteError(
                f"failed to execute Docker Compose: {detail}"
            ) from error
        if result.returncode != 0:
            detail = _command_detail(result.stderr, result.stdout)
            raise DockerPrerequisiteError(
                f"Docker Compose failed with exit {result.returncode}: {detail}"
            )


def _read_cpu_flags(path: Path = Path("/proc/cpuinfo")) -> frozenset[str]:
    try:
        contents = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return frozenset()
    for line in contents.splitlines():
        key, separator, value = line.partition(":")
        if separator and key.strip().casefold() in {"flags", "features"}:
            return frozenset(flag.casefold() for flag in value.split())
    return frozenset()


def _command_detail(*values: str) -> str:
    for value in values:
        detail = " ".join(value.split())
        if detail:
            return detail[:500]
    return "no diagnostic output"
