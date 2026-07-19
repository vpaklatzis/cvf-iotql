"""Candidate custody diagnostics and all-failed manifest tests."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from cvf_iotql.baselines.artifacts import (
    load_baseline_run_manifest,
    load_raw_generation_artifact,
)
from cvf_iotql.baselines.candidate_diagnostics import (
    CandidateDiagnosticsError,
    CandidateDisposition,
    candidate_diagnostics_from_payload,
    candidate_diagnostics_json_bytes,
    candidate_diagnostics_to_payload,
    derive_candidate_diagnostics,
)
from cvf_iotql.baselines.models import BaselineRunRecord, RawGenerationArtifact
from cvf_iotql.baselines.terminal_reranking import (
    TerminalCandidateKind,
    TerminalRunDisposition,
    load_terminal_selection,
)
from tests.unit.test_terminal_candidate_reranking import (
    _abstention_output,
    _run_and_select,
)

SOURCE_ATTESTATION = Path(
    "experiments/attestations/issue-016-terminal-gemma-preflight-v1.json"
)


def test_preserved_preflight_candidate_statistics_round_trip() -> None:
    attestation = json.loads(SOURCE_ATTESTATION.read_bytes())
    outputs = attestation["immutable_outputs"]
    run_path = Path(outputs["run_manifest"]["path"])
    selection_path = Path(outputs["terminal_selection"]["path"])
    run = load_baseline_run_manifest(run_path)
    selection = load_terminal_selection(selection_path)
    raw_artifacts = tuple(
        load_raw_generation_artifact(
            run_path.parent
            / f"candidate-{item['candidate_number']:03d}-retry-000.raw.json"
        )
        for item in sorted(
            outputs["raw_candidates"], key=lambda value: value["candidate_number"]
        )
    )
    environment_payload = {
        "model_stack": attestation["model_stack"],
        "source": attestation["source"],
    }
    environment_sha256 = hashlib.sha256(
        json.dumps(
            environment_payload,
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
    ).hexdigest()

    diagnostics = derive_candidate_diagnostics(
        run,
        selection,
        requests=tuple(raw.request for raw in raw_artifacts),
        raw_artifacts=raw_artifacts,
        environment_identity_sha256=environment_sha256,
    )
    payload = candidate_diagnostics_to_payload(diagnostics)

    assert diagnostics.configured_candidate_count == 4
    assert diagnostics.provider_response_count == 4
    assert diagnostics.raw_response_unique_count == 4
    assert diagnostics.parsed_candidate_count == 4
    assert diagnostics.parsed_query_count == 4
    assert diagnostics.parsed_query_unique_count == 1
    assert diagnostics.terminal_valid_candidate_count == 4
    assert diagnostics.terminal_valid_executable_query_count == 4
    assert diagnostics.terminal_valid_abstention_count == 0
    assert diagnostics.invalid_candidate_count == 0
    assert diagnostics.duplicate_raw_response_groups == ()
    assert diagnostics.duplicate_query_groups[0].candidate_numbers == (0, 1, 2, 3)
    assert diagnostics.candidate_1_identity.generation_seed == 16001
    assert diagnostics.candidate_rows[3].identity.generation_seed == 16004
    assert diagnostics.candidate_rows[0].identity.request_id.endswith("-c0-r0")
    assert candidate_diagnostics_from_payload(payload) == diagnostics
    assert candidate_diagnostics_json_bytes(diagnostics).endswith(b"\n")


def test_all_failed_diagnostics_null_every_operational_selection_field(
    tmp_path: Path,
) -> None:
    run, selection, _ = _run_and_select(tmp_path, ["not-json"] * 4)
    raw_artifacts = _raw_artifacts_for_run(tmp_path / "raw", run)
    diagnostics = derive_candidate_diagnostics(
        run,
        selection,
        requests=tuple(raw.request for raw in raw_artifacts),
        raw_artifacts=raw_artifacts,
        environment_identity_sha256="e" * 64,
    )

    assert diagnostics.run_disposition is (
        TerminalRunDisposition.ABSTAIN_NO_TERMINAL_VALID_CANDIDATE
    )
    assert diagnostics.selected_candidate_id is None
    assert diagnostics.selected_candidate_number is None
    assert diagnostics.selected_terminal_kind is None
    assert diagnostics.selected_raw_response_sha256 is None
    assert diagnostics.selected_query is None
    assert diagnostics.selected_query_sha256 is None
    assert diagnostics.behavioral_credit_eligible is False
    assert diagnostics.primary_selected_candidate_identity is None
    assert diagnostics.first_terminal_valid_identity is None
    assert len(diagnostics.failed_candidate_diagnostic_order) == 4
    assert diagnostics.highest_ranked_diagnostic_failure_identity is not None
    assert all(
        row.parse_disposition is CandidateDisposition.FAILED
        for row in diagnostics.candidate_rows
    )
    assert diagnostics.duplicate_raw_response_groups[0].candidate_numbers == (
        0,
        1,
        2,
        3,
    )


def test_valid_abstention_has_selected_candidate_but_no_selected_query(
    tmp_path: Path,
) -> None:
    run, selection, _ = _run_and_select(
        tmp_path,
        [_abstention_output(), "not-json", "not-json", "not-json"],
    )
    raw_artifacts = _raw_artifacts_for_run(tmp_path / "raw", run)
    diagnostics = derive_candidate_diagnostics(
        run,
        selection,
        requests=tuple(raw.request for raw in raw_artifacts),
        raw_artifacts=raw_artifacts,
        environment_identity_sha256="f" * 64,
    )

    assert diagnostics.selected_candidate_id == "candidate-1"
    assert diagnostics.selected_candidate_number == 0
    assert diagnostics.selected_terminal_kind is (
        TerminalCandidateKind.VALID_ABSTENTION
    )
    assert diagnostics.selected_raw_response_sha256 is not None
    assert diagnostics.selected_query is None
    assert diagnostics.selected_query_sha256 is None
    assert diagnostics.behavioral_credit_eligible is True
    assert diagnostics.terminal_valid_abstention_count == 1


def test_diagnostics_reject_raw_artifact_bound_to_another_request(
    tmp_path: Path,
) -> None:
    run, selection, _ = _run_and_select(tmp_path, ["not-json"] * 4)
    raw_artifacts = _raw_artifacts_for_run(tmp_path / "raw", run)
    requests = [raw.request for raw in raw_artifacts]
    requests[0] = requests[1]

    with pytest.raises(CandidateDiagnosticsError, match="duplicated"):
        derive_candidate_diagnostics(
            run,
            selection,
            requests=requests,
            raw_artifacts=raw_artifacts,
            environment_identity_sha256="a" * 64,
        )


def test_diagnostics_schema_rejects_extra_fields() -> None:
    attestation = json.loads(
        Path(
            "experiments/attestations/"
            "issue-016-terminal-gemma-preflight-statistics-v2.json"
        ).read_bytes()
    )
    payload = dict(attestation["candidate_diagnostics"])
    payload["hidden_score"] = 1.0

    with pytest.raises(CandidateDiagnosticsError, match="keys differ"):
        candidate_diagnostics_from_payload(payload)


def _raw_artifacts_for_run(
    output_root: Path,
    run: BaselineRunRecord,
) -> tuple[RawGenerationArtifact, ...]:
    attempts = run.attempts
    paths = tuple(
        output_root.joinpath(*attempt.raw_output.relative_path.parts)
        for attempt in attempts
        if attempt.raw_output is not None
    )
    return tuple(load_raw_generation_artifact(path) for path in paths)
