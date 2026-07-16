"""Unit tests for actionable Kusto emulator prerequisite failures."""

from pathlib import Path

from cvf_iotql.backends.kql.docker import HostPrerequisites, prerequisite_errors


def compatible_prerequisites(
    *,
    architecture: str = "x86_64",
    cpu_flags: frozenset[str] = frozenset({"sse4_2", "avx2"}),
    docker_available: bool = True,
    daemon_available: bool = True,
    compose_available: bool = True,
    eula_accepted: bool = True,
) -> HostPrerequisites:
    return HostPrerequisites(
        architecture=architecture,
        cpu_flags=cpu_flags,
        docker_available=docker_available,
        daemon_available=daemon_available,
        compose_available=compose_available,
        eula_accepted=eula_accepted,
    )


def test_compatible_host_has_no_prerequisite_errors() -> None:
    assert prerequisite_errors(compatible_prerequisites(), require_eula=True) == ()


def test_missing_docker_has_actionable_error() -> None:
    errors = prerequisite_errors(
        compatible_prerequisites(
            docker_available=False,
            daemon_available=False,
            compose_available=False,
        ),
        require_eula=False,
    )

    assert any("Docker is not installed" in error for error in errors)


def test_unavailable_daemon_has_distinct_error() -> None:
    errors = prerequisite_errors(
        compatible_prerequisites(daemon_available=False), require_eula=False
    )

    assert any("daemon is unavailable" in error for error in errors)


def test_unsupported_architecture_and_cpu_are_explained() -> None:
    errors = prerequisite_errors(
        compatible_prerequisites(architecture="aarch64", cpu_flags=frozenset()),
        require_eula=False,
    )

    assert any("unsupported architecture" in error for error in errors)
    assert any("avx2" in error and "sse4_2" in error for error in errors)


def test_missing_license_acceptance_is_explicit() -> None:
    errors = prerequisite_errors(
        compatible_prerequisites(eula_accepted=False), require_eula=True
    )

    assert any("ACCEPT_KUSTO_EULA=Y" in error for error in errors)


def test_compose_mounts_no_hidden_label_directory() -> None:
    compose = Path("docker-compose.yml").read_text(encoding="utf-8")

    assert '"127.0.0.1:${KUSTO_PORT:-8080}:8080"' in compose
    assert "./tests/fixtures/kusto:/kustodata/fixtures:ro" in compose
    assert "./data/generated:/kustodata/generated:ro" in compose
    assert "data/labels" not in compose
