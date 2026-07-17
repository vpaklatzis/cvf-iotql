"""Immutable native execution evidence for the Issue 009 review candidate."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from cvf_iotql.feedback import load_feedback_catalog
from cvf_iotql.feedback.native_evidence import (
    DEFAULT_NATIVE_EVIDENCE_REPORT,
    NativeEvidenceError,
    QueryEvidenceDisposition,
    load_native_evidence_report,
    native_case_evidence_sha256,
)

EXPECTED_REPORT_SHA256 = (
    "5ad5ccb35ee2f6ef59bf6b0b4802a35b13398ac1ba79a25eec79ebcf071b5d68"
)


def test_native_evidence_is_complete_hash_bound_and_label_isolated() -> None:
    report = load_native_evidence_report()
    catalog = load_feedback_catalog()

    assert report.report_sha256 == EXPECTED_REPORT_SHA256
    assert report.query_visible_tables == ("IoTTelemetry",)
    assert not report.hidden_labels_ingested
    assert len(report.executions) == 14
    assert len(report.case_evidence) == 20
    assert report.availability_cutoff_audit.passed
    assert report.availability_cutoff_audit.causal_result_unchanged
    assert report.availability_cutoff_audit.retrospective_control_changed
    for episode in catalog.episodes:
        assert len(episode.native_execution_evidence) == 3
        for reference in episode.native_execution_evidence:
            evidence = report.evidence_by_id[reference.evidence_id]
            assert reference.evidence_sha256 == native_case_evidence_sha256(evidence)
            assert evidence.accepted.disposition is QueryEvidenceDisposition.EXECUTED
            assert evidence.defective.disposition is QueryEvidenceDisposition.EXECUTED


def test_missing_state_abstention_has_dedicated_native_pair() -> None:
    report = load_native_evidence_report()
    accepted = report.executions_by_id["native-qd-07-missing-state-accepted-result-v1"]
    defective = report.executions_by_id[
        "native-qd-07-missing-state-defective-result-v1"
    ]
    context = report.evidence_by_id["evidence-qd-07-abstention-active-context-v1"]

    assert accepted.rows == ()
    assert len(defective.rows) == 2
    assert context.context_case_id == "case-state-missing-or-stale-abstention-v1"
    assert context.accepted.execution_id == accepted.execution_id
    assert context.defective.execution_id == defective.execution_id


def test_native_report_contains_no_benchmark_timings_or_hidden_label_payloads() -> None:
    raw = DEFAULT_NATIVE_EVIDENCE_REPORT.read_text(encoding="utf-8").lower()

    for forbidden in (
        "elapsed_seconds",
        "execution_time",
        "request_id",
        "label_id",
        "anomaly_type",
        "root_cause",
        "data/labels",
    ):
        assert forbidden not in raw


def test_native_report_rejects_a_tampered_execution_result(tmp_path: Path) -> None:
    decoded = json.loads(DEFAULT_NATIVE_EVIDENCE_REPORT.read_text(encoding="utf-8"))
    decoded["executions"][0]["rows"][0]["Score"] = -1.0
    path = tmp_path / "tampered-native-evidence.json"
    path.write_text(json.dumps(decoded), encoding="utf-8")

    with pytest.raises(NativeEvidenceError, match="native result hash mismatch"):
        load_native_evidence_report(path)
