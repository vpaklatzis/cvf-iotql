"""Deterministic local doubles for Issue 011 unit tests."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

from cvf_iotql.models import (
    GenerationRequest,
    GenerationResult,
    ModelDescriptor,
    ModelProviderError,
    TokenCount,
)

VALID_QUERY = "IoTTelemetry | where EventTime < analysis_end | take 1"
VALID_OUTPUT = (
    '{"abstain":false,"abstain_reason":null,'
    '"applicability_rationale":"The stated device context applies.",'
    '"change_summary":["Preserved causal time bounds"],'
    f'"revised_query":"{VALID_QUERY}"}}'
)
ABSTENTION_OUTPUT = (
    '{"abstain":true,"abstain_reason":"OperatingMode is missing or stale.",'
    '"applicability_rationale":"A state-specific correction is unsafe.",'
    '"change_summary":["Abstained pending fresh state"],"revised_query":null}'
)


@dataclass
class ScriptedProvider:
    """Provider double that returns exact scripted outputs or normalized errors."""

    scripted: list[str | ModelProviderError]
    events: list[str] = field(default_factory=list)
    requests: list[GenerationRequest] = field(default_factory=list)
    input_tokens: int = 200

    def describe(self) -> ModelDescriptor:
        self.events.append("describe")
        return ModelDescriptor(
            provider_id="deterministic-test-provider",
            model_id="synthetic-test-model",
            model_revision="sha256:test-model-revision",
            tokenizer_id="synthetic-test-tokenizer",
            tokenizer_revision="sha256:test-tokenizer-revision",
            context_window_tokens=8192,
            thinking_enabled=False,
        )

    def count_tokens(self, request: GenerationRequest) -> TokenCount:
        self.events.append("count")
        self.requests.append(request)
        return TokenCount(input_tokens=self.input_tokens)

    def generate(self, request: GenerationRequest) -> GenerationResult:
        self.events.append("generate")
        if not self.scripted:
            raise AssertionError("scripted provider response queue is empty")
        value = self.scripted.pop(0)
        if isinstance(value, ModelProviderError):
            raise value
        return GenerationResult(
            request_id=request.request_id,
            provider_request_id=f"provider-{len(self.requests)}",
            raw_response_text=value,
            final_answer_text=value,
            thinking_text=None,
            input_token_count=self.input_tokens,
            output_token_count=40,
            stop_reason="stop",
            seed=request.seed,
            candidate_number=request.candidate_number,
            retry_number=request.retry_number,
            decoding=request.decoding,
        )


@dataclass
class DeterministicMockProvider:
    """Queue-free provider mock that returns the same response for every request."""

    response_text: str = VALID_OUTPUT
    events: list[str] = field(default_factory=list)
    requests: list[GenerationRequest] = field(default_factory=list)
    input_tokens: int = 200

    def describe(self) -> ModelDescriptor:
        self.events.append("describe")
        return ModelDescriptor(
            provider_id="deterministic-mock-provider",
            model_id="synthetic-test-model",
            model_revision="sha256:test-model-revision",
            tokenizer_id="synthetic-test-tokenizer",
            tokenizer_revision="sha256:test-tokenizer-revision",
            context_window_tokens=8192,
            thinking_enabled=False,
        )

    def count_tokens(self, request: GenerationRequest) -> TokenCount:
        self.events.append("count")
        self.requests.append(request)
        return TokenCount(input_tokens=self.input_tokens)

    def generate(self, request: GenerationRequest) -> GenerationResult:
        self.events.append("generate")
        return GenerationResult(
            request_id=request.request_id,
            provider_request_id=f"mock-{request.request_id}",
            raw_response_text=self.response_text,
            final_answer_text=self.response_text,
            thinking_text=None,
            input_token_count=self.input_tokens,
            output_token_count=40,
            stop_reason="stop",
            seed=request.seed,
            candidate_number=request.candidate_number,
            retry_number=request.retry_number,
            decoding=request.decoding,
        )


def scripted_outputs(values: Sequence[str]) -> list[str | ModelProviderError]:
    """Help mypy retain the provider's union-typed script list."""
    return list(values)
