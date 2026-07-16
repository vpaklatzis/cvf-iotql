"""Tests for canonical serialization and physical hidden-label separation."""

from __future__ import annotations

import csv
import hashlib
import json
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

import pytest

from cvf_iotql.backends.kql.smoke import load_smoke_fixture
from cvf_iotql.generation import (
    TELEMETRY_COLUMNS,
    GenerationAuditError,
    GenerationProvenance,
    audit_artifact_roots,
    audit_kusto_schema,
    build_artifact_hashes,
    generate_pilot,
    load_generator_config,
    write_pilot_artifacts,
)

PROVENANCE = GenerationProvenance(
    generated_at_utc=datetime(2026, 7, 17, 12, 0, tzinfo=UTC),
    generator_git_commit="0123456789abcdef",
    git_dirty=True,
)


def test_writer_creates_exact_kusto_csv_and_separate_private_tree(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    pilot = generate_pilot(
        load_generator_config(
            Path(__file__).parents[2] / "configs/scenarios/pilot.toml"
        )
    )
    written = write_pilot_artifacts(
        pilot,
        provenance=PROVENANCE,
        generated_root=Path("data/generated"),
        hidden_label_root=Path("data/labels"),
    )

    with written.telemetry_path.open(newline="", encoding="utf-8") as stream:
        rows = list(csv.reader(stream))
    assert len(rows) == len(pilot.telemetry)
    assert all(len(row) == len(TELEMETRY_COLUMNS) == 18 for row in rows)
    assert rows[0] != list(TELEMETRY_COLUMNS)
    observed_hash = hashlib.sha256(written.telemetry_path.read_bytes()).hexdigest()
    assert observed_hash == written.hashes.telemetry
    assert written.query_visible_directory.parent == Path("data/generated")
    assert written.hidden_label_directory.parent == Path("data/labels")
    assert not written.hidden_labels_path.is_relative_to(
        written.query_visible_directory
    )

    fixture = load_smoke_fixture(written.kusto_manifest_path)
    assert fixture.dataset == written.dataset_artifact
    assert fixture.expected_devices == written.device_count
    assert fixture.dataset.expected_rows == written.telemetry_rows


def test_public_artifacts_contain_no_hidden_label_fields_or_anomaly_vocabulary(
    tmp_path: Path,
) -> None:
    pilot = generate_pilot(load_generator_config(Path("configs/scenarios/pilot.toml")))
    written = write_pilot_artifacts(
        pilot,
        provenance=PROVENANCE,
        generated_root=tmp_path / "generated",
        hidden_label_root=tmp_path / "labels",
    )
    public_text = "\n".join(
        path.read_text(encoding="utf-8")
        for path in written.query_visible_directory.iterdir()
    ).lower()
    private_text = written.hidden_labels_path.read_text(encoding="utf-8")

    for forbidden in (
        "label_id",
        "anomaly_start",
        "anomaly_end",
        "anomaly_type",
        "root_cause",
        "expected_detection",
    ):
        assert forbidden not in public_text
        assert forbidden in private_text
    for label in pilot.hidden_labels:
        assert label.anomaly_type.value not in public_text
        assert label.anomaly_type.value in private_text

    public_manifest = cast(
        dict[str, object],
        json.loads(written.public_manifest_path.read_text(encoding="utf-8")),
    )
    private_manifest = cast(
        dict[str, object],
        json.loads(written.private_manifest_path.read_text(encoding="utf-8")),
    )
    assert "scenario_metadata" not in public_manifest
    assert "scenario_metadata" in private_manifest


def test_content_hashes_ignore_runtime_provenance(tmp_path: Path) -> None:
    pilot = generate_pilot(load_generator_config(Path("configs/scenarios/pilot.toml")))
    first = write_pilot_artifacts(
        pilot,
        provenance=PROVENANCE,
        generated_root=tmp_path / "first-generated",
        hidden_label_root=tmp_path / "first-labels",
    )
    second = write_pilot_artifacts(
        pilot,
        provenance=replace(
            PROVENANCE,
            generated_at_utc=datetime(2026, 7, 18, 12, 0, tzinfo=UTC),
            git_dirty=False,
        ),
        generated_root=tmp_path / "second-generated",
        hidden_label_root=tmp_path / "second-labels",
    )

    assert first.hashes == second.hashes == build_artifact_hashes(pilot)
    assert first.telemetry_path.read_bytes() == second.telemetry_path.read_bytes()
    assert (
        first.hidden_labels_path.read_bytes() == second.hidden_labels_path.read_bytes()
    )
    assert (
        first.public_manifest_path.read_bytes()
        != second.public_manifest_path.read_bytes()
    )


def test_public_and_private_roots_cannot_overlap(tmp_path: Path) -> None:
    with pytest.raises(GenerationAuditError, match="physically disjoint"):
        audit_artifact_roots(tmp_path / "data", tmp_path / "data/labels")


def test_kusto_schema_contains_no_hidden_label_columns(tmp_path: Path) -> None:
    audit_kusto_schema(
        (
            Path("scripts/kusto/create_iot_telemetry.kql"),
            Path("scripts/kusto/create_iot_telemetry_mapping.kql"),
        )
    )
    unsafe = tmp_path / "unsafe.kql"
    unsafe.write_text(
        ".create table IoTTelemetry (anomaly_type:string)", encoding="utf-8"
    )

    with pytest.raises(GenerationAuditError, match="anomaly_type"):
        audit_kusto_schema((unsafe,))
