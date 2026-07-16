"""Native ingestion test for an unedited deterministically generated pilot."""

from __future__ import annotations

import shutil
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

import pytest

from cvf_iotql.backends.base import BackendError
from cvf_iotql.backends.kql.config import load_kusto_settings
from cvf_iotql.backends.kql.docker import DockerPrerequisiteError
from cvf_iotql.backends.kql.smoke import SmokeFailure, run_managed_smoke
from cvf_iotql.generation import (
    GenerationProvenance,
    generate_pilot,
    load_generator_config,
    write_pilot_artifacts,
)

pytestmark = [pytest.mark.integration, pytest.mark.kusto]


def test_generated_pilot_ingests_without_manual_edits() -> None:
    """Generate, initialize, hash-check, ingest, count, and clean up."""
    config = replace(
        load_generator_config(Path("configs/scenarios/pilot.toml")),
        seed=205005,
    )
    pilot = generate_pilot(config)
    generated_root = Path("data/generated/integration")
    hidden_root = Path("data/labels/integration")
    written = write_pilot_artifacts(
        pilot,
        provenance=GenerationProvenance(
            generated_at_utc=datetime(2026, 7, 17, 12, 0, tzinfo=UTC),
            generator_git_commit="integration-test",
            git_dirty=True,
        ),
        generated_root=generated_root,
        hidden_label_root=hidden_root,
        container_root=PurePosixPath("/kustodata/generated/integration"),
    )
    settings = replace(
        load_kusto_settings(Path("configs/backends/kusto.toml")),
        fixture_manifest=written.kusto_manifest_path,
    )

    failure: str | None = None
    try:
        result = run_managed_smoke(settings)
    except (BackendError, DockerPrerequisiteError, SmokeFailure) as error:
        failure = str(error)
    finally:
        shutil.rmtree(written.query_visible_directory, ignore_errors=True)
        shutil.rmtree(written.hidden_label_directory, ignore_errors=True)
    if failure is not None:
        pytest.fail(failure, pytrace=False)

    assert result.rows == written.telemetry_rows
    assert result.devices == written.device_count
    assert result.source_sha256 == written.hashes.telemetry
