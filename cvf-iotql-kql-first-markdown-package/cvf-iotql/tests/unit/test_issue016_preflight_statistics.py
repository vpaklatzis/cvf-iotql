"""Deterministic successor-attestation custody tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from cvf_iotql.training.issue016_preflight_statistics import (
    SOURCE_ATTESTATION_PATH,
    STATISTICS_ATTESTATION_PATH,
    build_preflight_statistics_artifacts,
    validate_preflight_statistics_attestation,
)


def test_successor_attestation_reproduces_preflight_statistics() -> None:
    artifacts = build_preflight_statistics_artifacts()
    result = validate_preflight_statistics_attestation()
    diagnostics = artifacts.diagnostics

    assert STATISTICS_ATTESTATION_PATH.read_bytes() == artifacts.attestation_bytes
    assert result.file_sha256 == artifacts.file_sha256
    assert result.payload_sha256 == artifacts.payload_sha256
    assert diagnostics.configured_candidate_count == 4
    assert diagnostics.provider_response_count == 4
    assert diagnostics.raw_response_unique_count == 4
    assert diagnostics.parsed_query_unique_count == 1
    assert diagnostics.terminal_valid_candidate_count == 4
    assert diagnostics.duplicate_raw_response_groups == ()
    assert diagnostics.duplicate_query_groups[0].count == 4


def test_successor_attestation_preserves_source_and_declines_replay_guarantee() -> None:
    source_before = SOURCE_ATTESTATION_PATH.read_bytes()
    payload = json.loads(STATISTICS_ATTESTATION_PATH.read_bytes())
    artifact_replay = payload["reproducibility_scope"]["artifact_reproducibility"]
    model_replay = payload["reproducibility_scope"]["model_regeneration"]

    assert artifact_replay["byte_exact_raw_artifact_reload_observed"] is True
    assert artifact_replay["exact_selection_recomputation_observed"] is True
    assert artifact_replay["original_provider_outputs_immutable"] is True
    assert model_replay["real_model_replay_performed"] is False
    assert model_replay["byte_identical_regeneration_required"] is False
    assert model_replay["gpu_or_model_regeneration_may_be_nondeterministic"] is True
    assert model_replay["regenerated_outputs_may_replace_original_outputs"] is False
    assert SOURCE_ATTESTATION_PATH.read_bytes() == source_before


def test_successor_attestation_records_distinct_seeded_requests() -> None:
    payload = json.loads(STATISTICS_ATTESTATION_PATH.read_bytes())
    requests = payload["provider_requests"]

    assert [item["candidate_number"] for item in requests] == [0, 1, 2, 3]
    assert [item["generation_seed_argument"] for item in requests] == [
        16001,
        16002,
        16003,
        16004,
    ]
    assert len({item["request_id"] for item in requests}) == 4
    assert len({item["raw_response_sha256"] for item in requests}) == 4
    assert {item["sampling_enabled"] for item in requests} == {True}
    assert len({item["environment_identity_sha256"] for item in requests}) == 1
    assert payload["custody"]["protected_artifact_opens"] == []


def test_successor_attestation_opens_only_declared_nonprotected_paths(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened: list[str] = []
    original = Path.read_bytes

    def tracked(path: Path) -> bytes:
        opened.append(path.as_posix())
        return original(path)

    monkeypatch.setattr(Path, "read_bytes", tracked)
    build_preflight_statistics_artifacts()

    assert opened
    assert all("/test/" not in path for path in opened)
    assert all("final-test" not in path for path in opened)
