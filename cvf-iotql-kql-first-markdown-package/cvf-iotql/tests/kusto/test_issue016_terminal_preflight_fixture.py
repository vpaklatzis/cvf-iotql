"""Native train-family fixture proof for the Issue 016 Gemma preflight."""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import pytest

from cvf_iotql.backends.kql.config import load_kusto_settings
from cvf_iotql.training.issue016_preflight import (
    build_native_evaluator,
    load_issue016_preflight_config,
    managed_train_rate_native_fixture,
)

pytestmark = [pytest.mark.integration, pytest.mark.kusto]


def test_terminal_preflight_fixture_is_train_family_visible_only() -> None:
    config = load_issue016_preflight_config(
        Path("configs/evaluation/issue_016_gemma_terminal_preflight_v1.json")
    )
    settings = load_kusto_settings(Path("configs/backends/kusto.toml"))
    run_id = f"issue-016-native-fixture-{uuid4().hex[:10]}"

    with managed_train_rate_native_fixture(
        settings,
        config,
        run_id=run_id,
    ) as session:
        evidence = session.evidence()
        evaluator = build_native_evaluator(session)
        valid = evaluator.execute(
            "IoTTelemetry | summarize Rows=count()",
            timeout_seconds=30.0,
        )
        invalid = evaluator.execute(".show tables", timeout_seconds=30.0)

    assert evidence["scenario_family"] == "device_rate_fleet_aggregation"
    assert evidence["exact_row_count_verified"] is True
    assert evidence["hidden_label_artifact_created"] is False
    assert evidence["hidden_label_artifact_loaded"] is False
    assert evidence["final_test_artifact_loaded"] is False
    assert valid.static_valid is True
    assert valid.executed is True
    assert invalid.static_valid is False
    assert invalid.executed is False
