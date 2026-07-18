"""Model-free custody tests for the disposable Issue 015G native fixture."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from cvf_iotql.generation import TELEMETRY_COLUMNS
from cvf_iotql.training.native_diagnostics import (
    NativeDiagnosticError,
    materialize_query_visible_pilot,
)


def test_materialized_native_pilot_contains_only_query_visible_telemetry(
    tmp_path: Path,
) -> None:
    materialized = materialize_query_visible_pilot(
        "unit-native-fixture-v1",
        generated_root=tmp_path,
    )

    files = tuple(path.name for path in materialized.visible_directory.iterdir())
    payload = materialized.dataset.host_path.read_bytes()
    evidence = materialized.evidence()

    assert files == ("iot_telemetry.csv",)
    assert len(payload.splitlines()[0].split(b",")) == len(TELEMETRY_COLUMNS)
    assert b"label-" not in payload
    assert hashlib.sha256(payload).hexdigest() == materialized.dataset.sha256
    assert materialized.dataset.expected_rows > 0
    assert evidence["hidden_label_artifact_created"] is False
    assert evidence["hidden_label_artifact_loaded"] is False
    assert evidence["final_test_artifact_loaded"] is False


def test_native_fixture_fails_closed_on_unsafe_or_reused_run_id(
    tmp_path: Path,
) -> None:
    with pytest.raises(NativeDiagnosticError, match="unsafe"):
        materialize_query_visible_pilot("../escape", generated_root=tmp_path)

    materialize_query_visible_pilot("same-run", generated_root=tmp_path)
    with pytest.raises(NativeDiagnosticError, match="already exists"):
        materialize_query_visible_pilot("same-run", generated_root=tmp_path)
