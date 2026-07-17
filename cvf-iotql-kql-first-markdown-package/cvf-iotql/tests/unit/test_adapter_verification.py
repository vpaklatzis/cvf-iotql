"""Raw-first adapter verification tests with no model, Docker, or Kusto."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from cvf_iotql.baselines import (
    CandidateExecutionResult,
    NativeEvaluationContext,
    load_baseline_config,
)
from cvf_iotql.models import (
    Gemma4ProcessorIdentity,
    GenerationRequest,
    GenerationResult,
    ModelDescriptor,
    TokenCount,
)
from cvf_iotql.training import (
    AdapterVerificationStatus,
    SFTConversation,
    SFTDataset,
    TrainingMessage,
    TrainingRole,
    load_sft_training_config,
    verify_adapter,
)


class _Provider:
    def generate(self, request: GenerationRequest) -> GenerationResult:
        output = (
            '{"abstain":false,"abstain_reason":null,'
            '"applicability_rationale":"The bounded query remains applicable.",'
            '"change_summary":["Keep the synthetic read-only query."],'
            '"revised_query":"IoTTelemetry | take 1"}'
        )
        return GenerationResult(
            request_id=request.request_id,
            provider_request_id=None,
            raw_response_text=output + "<turn|>",
            final_answer_text=output,
            thinking_text=None,
            input_token_count=12,
            output_token_count=24,
            stop_reason="eos_token",
            seed=request.seed,
            candidate_number=request.candidate_number,
            retry_number=request.retry_number,
            decoding=request.decoding,
            latency_seconds=0.01,
            peak_inference_memory_bytes=1024,
        )

    def count_tokens(self, request: GenerationRequest) -> TokenCount:
        return TokenCount(input_tokens=len(request.messages))

    def describe(self) -> ModelDescriptor:
        return ModelDescriptor(
            provider_id="unit-provider",
            model_id="unit-model",
            model_revision="unit-revision",
            tokenizer_id="unit-tokenizer",
            tokenizer_revision="unit-tokenizer-revision",
            context_window_tokens=128,
            thinking_enabled=False,
        )

    def processor_identity(self) -> Gemma4ProcessorIdentity:
        return Gemma4ProcessorIdentity(
            chat_template_sha256="d" * 64,
            vocabulary_size=262_144,
        )


class _RawFirstEvaluator:
    def __init__(self, expected_raw_path: Path) -> None:
        self._expected_raw_path = expected_raw_path

    def describe(self) -> NativeEvaluationContext:
        return NativeEvaluationContext(
            evaluator_id="native-candidate-evaluator-v1",
            evaluator_version=1,
            backend_id="fake-kusto",
            database="synthetic_dev",
            analysis_start_utc="2026-01-14T10:00:00Z",
            analysis_end_utc="2026-01-14T10:02:00Z",
            causal_time_policy_id="event-time-half-open-ingestion-cutoff-v1",
            performance_benchmark=False,
            hidden_labels_available_to_model=False,
        )

    def execute(
        self, query: str, *, timeout_seconds: float
    ) -> CandidateExecutionResult:
        assert timeout_seconds == 17.0
        raw = json.loads(self._expected_raw_path.read_bytes())
        assert raw["parsed"] is False
        assert raw["executed"] is False
        assert raw["planned_native_evaluation"]["analysis_end_utc"] == (
            "2026-01-14T10:02:00Z"
        )
        return CandidateExecutionResult(
            query_sha256=hashlib.sha256(query.encode("utf-8")).hexdigest(),
            static_valid=True,
            executed=True,
            backend_request_id="fake-request",
            error_code=None,
            error_message=None,
        )


def _dataset() -> SFTDataset:
    digest = "a" * 64
    return SFTDataset(
        dataset_id="adapter-verification-unit",
        dataset_version=1,
        source_records_sha256=digest,
        compiler_config_sha256="b" * 64,
        training_dataset_sha256="c" * 64,
        conversations=(
            SFTConversation(
                record_id="compiled-sft-unit",
                source_feedback_episode_id="feedback-unit",
                source_scenario_family="synthetic-unit",
                mutation_code="QD-02",
                protected_group_ids=("protected-unit",),
                messages=(
                    TrainingMessage(TrainingRole.SYSTEM, "Return strict JSON."),
                    TrainingMessage(TrainingRole.USER, "Refine the bounded query."),
                    TrainingMessage(
                        TrainingRole.ASSISTANT,
                        '{"revised_query":"IoTTelemetry | take 1"}',
                    ),
                ),
            ),
        ),
    )


def test_verification_records_causal_context_before_native_execution(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = load_sft_training_config()
    baseline_config = load_baseline_config()
    monkeypatch.setattr(
        "cvf_iotql.training.adapters.build_sft_dataset", lambda unused: _dataset()
    )
    monkeypatch.setattr(
        "cvf_iotql.training.adapters.load_baseline_config",
        lambda: baseline_config,
    )
    monkeypatch.chdir(tmp_path)
    adapter = tmp_path / "adapter"
    adapter.mkdir()
    (adapter / "adapter.safetensors").write_bytes(b"synthetic-adapter")
    raw_path = (
        tmp_path / "experiments/outputs/verification/raw-first-unit/raw-output.json"
    )

    outcome = verify_adapter(
        config,
        adapter_path=adapter,
        run_id="raw-first-unit",
        provider=_Provider(),
        evaluator=_RawFirstEvaluator(raw_path),
        execution_timeout_seconds=17.0,
    )

    assert outcome.status is AdapterVerificationStatus.EXECUTED
    verification = json.loads(outcome.verification.path.read_bytes())
    assert verification["raw_recorded_before_parse"] is True
    assert verification["raw_recorded_before_execution"] is True
    assert verification["native_evaluation"]["execution_timeout_seconds"] == 17.0
    assert verification["execution"]["executed"] is True
    assert verification["processor_identity"] == {
        "chat_template_sha256": "d" * 64,
        "vocabulary_size": 262_144,
    }


def test_verification_rejects_nonpositive_native_timeout(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="finite and positive"):
        verify_adapter(
            load_sft_training_config(),
            adapter_path=tmp_path,
            run_id="invalid-timeout",
            provider=_Provider(),
            execution_timeout_seconds=0.0,
        )
