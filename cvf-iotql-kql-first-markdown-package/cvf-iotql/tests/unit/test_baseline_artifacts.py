"""Immutable raw model-output artifact tests."""

import hashlib
import json
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest

from cvf_iotql.baselines import (
    BaselineArtifactError,
    BaselineMethod,
    LocalRawOutputRecorder,
    RawGenerationArtifact,
    build_baseline_cases,
    build_generation_request,
    load_baseline_config,
    load_raw_generation_artifact,
    raw_artifact_from_payload,
    raw_artifact_json_bytes,
    raw_artifact_to_payload,
)
from cvf_iotql.compiler import compile_feedback_dataset, load_compiler_config
from cvf_iotql.models import GenerationResult, ModelDescriptor
from tests.unit._baseline_fakes import VALID_OUTPUT


def _artifact(raw_response: str = VALID_OUTPUT) -> RawGenerationArtifact:
    case = build_baseline_cases(compile_feedback_dataset(load_compiler_config()))[0]
    config = load_baseline_config()
    request = build_generation_request(
        run_id="run-artifact-011",
        method=BaselineMethod.FROZEN,
        case=case,
        candidate_number=0,
        retry_number=0,
        config=config,
    )
    result = GenerationResult(
        request_id=request.request_id,
        provider_request_id="provider-request-1",
        raw_response_text=raw_response,
        final_answer_text=raw_response,
        thinking_text=None,
        input_token_count=200,
        output_token_count=40,
        stop_reason="stop",
        seed=request.seed,
        candidate_number=request.candidate_number,
        retry_number=request.retry_number,
        decoding=request.decoding,
    )
    return RawGenerationArtifact(
        schema_version=1,
        artifact_kind="raw_model_output",
        recorded_at_utc="2026-07-17T10:00:00Z",
        run_id="run-artifact-011",
        method=BaselineMethod.FROZEN,
        case_id=case.case_id,
        source_record_id=case.source_record_id,
        source_feedback_episode_id=case.source_feedback_episode_id,
        split=case.split,
        protected_group_ids=case.protected_group_ids,
        generation_policy_id=config.policy_id,
        generation_policy_version=config.policy_version,
        generation_config_sha256=config.config_sha256,
        model=ModelDescriptor(
            provider_id="test-provider",
            model_id="test-model",
            model_revision="immutable-model-revision",
            tokenizer_id="test-tokenizer",
            tokenizer_revision="immutable-tokenizer-revision",
            context_window_tokens=8192,
            thinking_enabled=False,
        ),
        request=request,
        result=result,
        raw_response_sha256=hashlib.sha256(raw_response.encode("utf-8")).hexdigest(),
    )


def test_raw_artifact_round_trips_and_reference_hashes_exact_bytes(
    tmp_path: Path,
) -> None:
    artifact = _artifact()
    recorder = LocalRawOutputRecorder(tmp_path / "outputs")

    reference = recorder.record(artifact)
    path = tmp_path / "outputs" / reference.relative_path

    assert path.exists()
    assert load_raw_generation_artifact(path) == artifact
    assert reference.artifact_sha256 == hashlib.sha256(path.read_bytes()).hexdigest()
    assert reference.raw_response_sha256 == artifact.raw_response_sha256
    assert raw_artifact_from_payload(raw_artifact_to_payload(artifact)) == artifact
    assert raw_artifact_json_bytes(artifact).endswith(b"\n")


def test_recorder_refuses_inconsistent_overwrite(tmp_path: Path) -> None:
    recorder = LocalRawOutputRecorder(tmp_path / "outputs")
    first = _artifact()
    recorder.record(first)
    changed_text = "{}"
    changed = replace(
        first,
        result=replace(
            first.result,
            raw_response_text=changed_text,
            final_answer_text=changed_text,
        ),
        raw_response_sha256=hashlib.sha256(changed_text.encode("utf-8")).hexdigest(),
    )

    with pytest.raises(BaselineArtifactError, match="refusing to overwrite"):
        recorder.record(changed)


def test_recorder_rejects_private_label_tree(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    with pytest.raises(BaselineArtifactError, match="private label"):
        LocalRawOutputRecorder(Path("data/labels/model-output"))


def test_raw_artifact_schema_rejects_extra_fields() -> None:
    payload = raw_artifact_to_payload(_artifact())
    payload["hidden_labels"] = []

    with pytest.raises(ValueError, match="keys differ"):
        raw_artifact_from_payload(json.loads(json.dumps(payload)))


def test_artifact_timestamp_is_explicit_utc_text() -> None:
    observed = datetime.fromisoformat(
        _artifact().recorded_at_utc.replace("Z", "+00:00")
    )
    assert observed.tzinfo is UTC
