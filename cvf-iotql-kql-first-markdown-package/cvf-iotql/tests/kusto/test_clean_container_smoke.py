"""Native clean-database smoke test for an explicitly authorized emulator."""

from pathlib import Path

import pytest

from cvf_iotql.backends.base import BackendError
from cvf_iotql.backends.kql.config import load_kusto_settings
from cvf_iotql.backends.kql.docker import DockerPrerequisiteError
from cvf_iotql.backends.kql.smoke import (
    SmokeFailure,
    load_smoke_fixture,
    run_managed_smoke,
)

pytestmark = [pytest.mark.integration, pytest.mark.kusto]


def test_clean_container_ingestion_and_exact_counts() -> None:
    """Start/connect, initialize, ingest, query, verify, and clean up."""
    settings = load_kusto_settings(Path("configs/backends/kusto.toml"))
    fixture = load_smoke_fixture(settings.fixture_manifest)

    failure: str | None = None
    try:
        result = run_managed_smoke(settings)
    except (BackendError, DockerPrerequisiteError, SmokeFailure) as error:
        failure = str(error)
    if failure is not None:
        pytest.fail(failure, pytrace=False)

    assert result.rows == fixture.dataset.expected_rows
    assert result.devices == fixture.expected_devices
    assert result.causal_rows == fixture.expected_causal_rows
    assert result.causal_devices == fixture.expected_causal_devices
    assert result.source_sha256 == fixture.dataset.sha256
