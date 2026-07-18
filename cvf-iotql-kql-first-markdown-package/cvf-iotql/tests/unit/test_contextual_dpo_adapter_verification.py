"""Raw-first contextual adapter verification without model, Docker, or Kusto."""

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
    PreferencePairType,
    build_contextual_preference_dataset,
    load_contextual_dpo_training_config,
    verify_contextual_dpo_adapter,
)


class _Provider:
    def __init__(self, *, fenced: bool = False) -> None:
        self._fenced = fenced

    def generate(self, request: GenerationRequest) -> GenerationResult:
        output = (
            '{"abstain":false,"abstain_reason":null,'
            '"applicability_rationale":"The reviewed correction does not apply.",'
            '"change_summary":["Preserve the near-twin query."],'
            '"revised_query":"IoTTelemetry | take 1"}'
        )
        final = f"```json\n{output}\n```" if self._fenced else output
        return GenerationResult(
            request_id=request.request_id,
            provider_request_id=None,
            raw_response_text=final + "<turn|>",
            final_answer_text=final,
            thinking_text=None,
            input_token_count=12,
            output_token_count=24,
            stop_reason="eos_token",
            seed=request.seed,
            candidate_number=request.candidate_number,
            retry_number=request.retry_number,
            decoding=request.decoding,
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


class _Evaluator:
    def __init__(self) -> None:
        self.queries: list[str] = []

    def describe(self) -> NativeEvaluationContext:
        return NativeEvaluationContext(
            evaluator_id="unit-train-kusto",
            evaluator_version=1,
            backend_id="unit-kusto",
            database="train_only",
            analysis_start_utc="2026-01-14T10:00:00Z",
            analysis_end_utc="2026-01-14T10:30:00Z",
            causal_time_policy_id="event-time-half-open-ingestion-cutoff-v1",
            performance_benchmark=False,
            hidden_labels_available_to_model=False,
        )

    def execute(
        self, query: str, *, timeout_seconds: float
    ) -> CandidateExecutionResult:
        assert timeout_seconds == 30.0
        self.queries.append(query)
        return CandidateExecutionResult(
            query_sha256=hashlib.sha256(query.encode("utf-8")).hexdigest(),
            static_valid=True,
            executed=True,
            backend_request_id="unit-request",
            error_code=None,
            error_message=None,
        )


@pytest.mark.parametrize(
    ("fenced", "expected_status"),
    (
        (False, AdapterVerificationStatus.STATIC_VALID_NOT_EXECUTED),
        (True, AdapterVerificationStatus.PARSE_ERROR),
    ),
)
def test_contextual_verification_writes_raw_before_strict_parse(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fenced: bool,
    expected_status: AdapterVerificationStatus,
) -> None:
    config = load_contextual_dpo_training_config()
    dataset = build_contextual_preference_dataset(config)
    baseline_config = load_baseline_config()
    source = next(
        pair
        for pair in dataset.pairs
        if pair.pair_type is PreferencePairType.NON_APPLICABLE_PRESERVATION
    )
    monkeypatch.setattr(
        "cvf_iotql.training.contextual_dpo_adapters."
        "build_contextual_preference_dataset",
        lambda unused: dataset,
    )
    monkeypatch.setattr(
        "cvf_iotql.training.contextual_dpo_adapters.load_baseline_config",
        lambda: baseline_config,
    )
    monkeypatch.setattr(
        "cvf_iotql.training.contextual_dpo_adapters.hash_python_source_tree",
        lambda: config.expected_code_sha256,
    )
    monkeypatch.chdir(tmp_path)
    adapter = tmp_path / "adapter"
    adapter.mkdir()
    (adapter / "adapter.safetensors").write_bytes(b"synthetic-contextual-adapter")

    outcome = verify_contextual_dpo_adapter(
        config,
        adapter_path=adapter,
        run_id=f"contextual-raw-first-{fenced}",
        provider=_Provider(fenced=fenced),
    )

    assert outcome.status is expected_status
    assert outcome.source_record_id == source.record_id
    assert outcome.raw_output is not None
    raw = json.loads(outcome.raw_output.path.read_bytes())
    verification = json.loads(outcome.verification.path.read_bytes())
    assert raw["parsed"] is False
    assert raw["executed"] is False
    assert raw["pair_type"] == "non_applicable_preservation"
    assert raw["context_role"] == "non_applicable"
    assert raw["pair_orientation"] == "defective_over_accepted"
    assert raw["candidate_count"] == 1
    assert raw["provider_retry_count"] == 0
    assert raw["syntax_repair_attempts"] == 0
    assert verification["raw_recorded_before_parse"] is True
    assert verification["native_execution_requested"] is False


def test_contextual_verification_records_raw_before_native_execution(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = load_contextual_dpo_training_config()
    dataset = build_contextual_preference_dataset(config)
    baseline_config = load_baseline_config()
    monkeypatch.setattr(
        "cvf_iotql.training.contextual_dpo_adapters."
        "build_contextual_preference_dataset",
        lambda unused: dataset,
    )
    monkeypatch.setattr(
        "cvf_iotql.training.contextual_dpo_adapters.load_baseline_config",
        lambda: baseline_config,
    )
    monkeypatch.setattr(
        "cvf_iotql.training.contextual_dpo_adapters.hash_python_source_tree",
        lambda: config.expected_code_sha256,
    )
    monkeypatch.chdir(tmp_path)
    adapter = tmp_path / "adapter"
    adapter.mkdir()
    (adapter / "adapter.safetensors").write_bytes(b"synthetic-contextual-adapter")
    evaluator = _Evaluator()

    outcome = verify_contextual_dpo_adapter(
        config,
        adapter_path=adapter,
        run_id="contextual-native-raw-first",
        provider=_Provider(),
        evaluator=evaluator,
    )

    assert outcome.status is AdapterVerificationStatus.EXECUTED
    assert evaluator.queries == ["IoTTelemetry | take 1"]
    assert outcome.raw_output is not None
    raw = json.loads(outcome.raw_output.path.read_bytes())
    verification = json.loads(outcome.verification.path.read_bytes())
    assert raw["parsed"] is False
    assert raw["planned_native_evaluation"]["database"] == "train_only"
    assert verification["raw_recorded_before_execution"] is True
    assert verification["execution"]["executed"] is True
