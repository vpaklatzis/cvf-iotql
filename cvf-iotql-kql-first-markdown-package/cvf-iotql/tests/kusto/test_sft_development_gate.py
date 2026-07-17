"""Native model-free proof for the frozen primary SFT development gate."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from uuid import uuid4

import pytest

from cvf_iotql.backends.kql.config import load_kusto_settings
from cvf_iotql.models import (
    Gemma4ProcessorIdentity,
    GenerationRequest,
    GenerationResult,
    ModelDescriptor,
    TokenCount,
)
from cvf_iotql.training import (
    AdapterVerificationStatus,
    SFTGateStatus,
    load_sft_gate_candidate,
    load_sft_gate_resources,
    run_managed_sft_gate,
    verify_adapter,
)

pytestmark = [pytest.mark.integration, pytest.mark.kusto]


class _CanonicalProvider:
    def __init__(self, answer: str) -> None:
        self._answer = answer

    def generate(self, request: GenerationRequest) -> GenerationResult:
        return GenerationResult(
            request_id=request.request_id,
            provider_request_id=None,
            raw_response_text=self._answer + "<end_of_turn>",
            final_answer_text=self._answer,
            thinking_text=None,
            input_token_count=512,
            output_token_count=256,
            stop_reason="eos_token",
            seed=request.seed,
            candidate_number=request.candidate_number,
            retry_number=request.retry_number,
            decoding=request.decoding,
            latency_seconds=None,
            peak_inference_memory_bytes=None,
        )

    def count_tokens(self, request: GenerationRequest) -> TokenCount:
        return TokenCount(input_tokens=len(request.messages))

    def describe(self) -> ModelDescriptor:
        resources = load_sft_gate_resources()
        return resources.training.model.descriptor

    def processor_identity(self) -> Gemma4ProcessorIdentity:
        return Gemma4ProcessorIdentity(
            chat_template_sha256="a" * 64,
            vocabulary_size=262_144,
        )


def test_canonical_strict_output_passes_disposable_native_sft_gate() -> None:
    resources = load_sft_gate_resources()
    run_suffix = uuid4().hex[:10]
    verify_id = f"sft-gate-integration-verify-{run_suffix}"
    gate_id = f"sft-gate-integration-native-{run_suffix}"
    verify_root = Path("experiments/outputs/integration-verification")
    gate_root = Path("experiments/outputs/integration-gates")
    adapter = Path("experiments/outputs/integration-adapters") / run_suffix
    adapter.mkdir(parents=True)
    (adapter / "adapter_model.safetensors").write_bytes(b"synthetic-adapter")
    generated_run = Path("data/generated/sft-gates") / gate_id
    hidden_run = Path("data/labels/sft-gates") / gate_id

    try:
        verification = verify_adapter(
            resources.training,
            adapter_path=adapter,
            run_id=verify_id,
            provider=_CanonicalProvider(resources.source.messages[2].content),
            output_root=verify_root,
        )
        assert (
            verification.status is AdapterVerificationStatus.STATIC_VALID_NOT_EXECUTED
        )
        assert verification.raw_output is not None
        candidate = load_sft_gate_candidate(
            resources,
            verification.raw_output.path,
        )

        outcome = run_managed_sft_gate(
            resources,
            candidate,
            settings=load_kusto_settings(),
            run_id=gate_id,
            output_root=gate_root,
        )

        assert outcome.status is SFTGateStatus.PASSED
        assert outcome.evaluation is not None
        assert outcome.evaluation.behavioral_credit_eligible
        assert outcome.evaluation.behavior_correct
        assert outcome.evaluation.correction_success is True
        assert outcome.evaluation.interval_metrics is not None
        assert outcome.evaluation.interval_metrics.interval_precision == 1.0
        assert outcome.evaluation.interval_metrics.interval_recall == 1.0
        assert all(
            case.correct for case in outcome.evaluation.contextual_assessment.cases
        )
        intent = json.loads(outcome.intent.path.read_bytes())
        assert intent["recorded_before_native_execution"] is True
        assert intent["hidden_labels_available_to_model"] is False
        assert not generated_run.exists()
        assert not hidden_run.exists()
    finally:
        shutil.rmtree(verify_root / verify_id, ignore_errors=True)
        shutil.rmtree(gate_root / gate_id, ignore_errors=True)
        shutil.rmtree(adapter, ignore_errors=True)
