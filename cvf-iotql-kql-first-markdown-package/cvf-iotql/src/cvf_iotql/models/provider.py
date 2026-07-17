"""Typed model-provider boundary with no query-execution capability."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from math import isfinite
from typing import Protocol

from cvf_iotql.domain._validation import require_non_empty, require_non_empty_items


class ChatRole(StrEnum):
    """Roles supported by the baseline chat envelope."""

    SYSTEM = "system"
    USER = "user"


@dataclass(frozen=True, slots=True)
class ChatMessage:
    """One immutable model-visible chat message."""

    role: ChatRole
    content: str

    def __post_init__(self) -> None:
        require_non_empty(self.content, field_name="content")


@dataclass(frozen=True, slots=True)
class DecodingConfig:
    """Provider-neutral decoding controls copied into every request/result."""

    temperature: float
    top_p: float
    do_sample: bool
    max_output_tokens: int

    def __post_init__(self) -> None:
        if not isfinite(self.temperature) or self.temperature < 0:
            raise ValueError("temperature must be finite and non-negative")
        if not isfinite(self.top_p) or not 0 < self.top_p <= 1:
            raise ValueError("top_p must be finite and in (0, 1]")
        if self.max_output_tokens <= 0:
            raise ValueError("max_output_tokens must be positive")
        if not self.do_sample and (self.temperature != 0.0 or self.top_p != 1.0):
            raise ValueError("non-sampling decoding requires temperature=0 and top_p=1")


@dataclass(frozen=True, slots=True)
class ModelDescriptor:
    """Immutable provider, model, tokenizer, and context identity."""

    provider_id: str
    model_id: str
    model_revision: str
    tokenizer_id: str
    tokenizer_revision: str
    context_window_tokens: int
    thinking_enabled: bool

    def __post_init__(self) -> None:
        for field_name in (
            "provider_id",
            "model_id",
            "model_revision",
            "tokenizer_id",
            "tokenizer_revision",
        ):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        mutable_aliases = {"latest", "main", "master", "default", "unknown"}
        for field_name in ("model_revision", "tokenizer_revision"):
            if getattr(self, field_name).casefold() in mutable_aliases:
                raise ValueError(f"{field_name} must be an immutable revision")
        if self.context_window_tokens <= 0:
            raise ValueError("context_window_tokens must be positive")


@dataclass(frozen=True, slots=True)
class TokenCount:
    """Provider-observed input-token count for one exact request."""

    input_tokens: int

    def __post_init__(self) -> None:
        if self.input_tokens < 0:
            raise ValueError("input_tokens must be non-negative")


@dataclass(frozen=True, slots=True)
class GenerationRequest:
    """One fully specified model-generation request."""

    request_id: str
    messages: tuple[ChatMessage, ...]
    response_schema_id: str
    seed: int
    candidate_number: int
    retry_number: int
    decoding: DecodingConfig

    def __post_init__(self) -> None:
        require_non_empty(self.request_id, field_name="request_id")
        require_non_empty(self.response_schema_id, field_name="response_schema_id")
        if not self.messages:
            raise ValueError("messages must contain at least one item")
        if tuple(message.role for message in self.messages) != (
            ChatRole.SYSTEM,
            ChatRole.USER,
        ):
            raise ValueError("messages must contain one system then one user message")
        if self.seed < 0:
            raise ValueError("seed must be non-negative")
        if self.candidate_number < 0 or self.retry_number < 0:
            raise ValueError("candidate_number and retry_number must be non-negative")


@dataclass(frozen=True, slots=True)
class GenerationResult:
    """Raw provider response and invocation provenance before JSON parsing."""

    request_id: str
    provider_request_id: str | None
    raw_response_text: str
    final_answer_text: str
    thinking_text: str | None
    input_token_count: int
    output_token_count: int
    stop_reason: str
    seed: int
    candidate_number: int
    retry_number: int
    decoding: DecodingConfig
    latency_seconds: float | None = None
    peak_inference_memory_bytes: int | None = None

    def __post_init__(self) -> None:
        require_non_empty(self.request_id, field_name="request_id")
        require_non_empty(self.stop_reason, field_name="stop_reason")
        if self.provider_request_id is not None:
            require_non_empty(
                self.provider_request_id, field_name="provider_request_id"
            )
        if self.input_token_count < 0 or self.output_token_count < 0:
            raise ValueError("token counts must be non-negative")
        if self.seed < 0:
            raise ValueError("seed must be non-negative")
        if self.candidate_number < 0 or self.retry_number < 0:
            raise ValueError("candidate_number and retry_number must be non-negative")
        if self.latency_seconds is not None and (
            not isfinite(self.latency_seconds) or self.latency_seconds < 0
        ):
            raise ValueError("latency_seconds must be finite and non-negative")
        if (
            self.peak_inference_memory_bytes is not None
            and self.peak_inference_memory_bytes < 0
        ):
            raise ValueError("peak_inference_memory_bytes must be non-negative")
        if self.thinking_text is not None:
            require_non_empty(self.thinking_text, field_name="thinking_text")


@dataclass(frozen=True, slots=True)
class StructuredModelOutput:
    """Strictly parsed five-field model response with independently hashed KQL."""

    revised_query: str | None
    revised_query_sha256: str | None
    change_summary: tuple[str, ...]
    applicability_rationale: str
    abstain: bool
    abstain_reason: str | None

    def __post_init__(self) -> None:
        require_non_empty_items(self.change_summary, field_name="change_summary")
        require_non_empty(
            self.applicability_rationale, field_name="applicability_rationale"
        )
        if self.abstain:
            if self.revised_query is not None or self.revised_query_sha256 is not None:
                raise ValueError("abstention output cannot contain a revised query")
            if self.abstain_reason is None:
                raise ValueError("abstention output requires abstain_reason")
            require_non_empty(self.abstain_reason, field_name="abstain_reason")
        else:
            if self.revised_query is None or self.revised_query_sha256 is None:
                raise ValueError(
                    "non-abstention output requires revised query and hash"
                )
            require_non_empty(self.revised_query, field_name="revised_query")
            _require_digest(
                self.revised_query_sha256, field_name="revised_query_sha256"
            )
            if self.abstain_reason is not None:
                raise ValueError("non-abstention output cannot contain abstain_reason")


class ModelProviderErrorCode(StrEnum):
    """Stable model-provider failure categories."""

    CONFIGURATION = "configuration"
    UNAVAILABLE = "unavailable"
    TIMEOUT = "timeout"
    TOKENIZATION = "tokenization"
    GENERATION = "generation"
    INVALID_RESPONSE = "invalid_response"


class ModelProviderError(RuntimeError):
    """Normalized provider error with an explicit retry disposition."""

    code: ModelProviderErrorCode
    retryable: bool

    def __init__(
        self,
        code: ModelProviderErrorCode,
        message: str,
        *,
        retryable: bool = False,
    ) -> None:
        require_non_empty(message, field_name="message")
        super().__init__(message)
        self.code = code
        self.retryable = retryable


class ModelProvider(Protocol):
    """Backend-neutral model interface; deliberately has no KQL executor."""

    def generate(self, request: GenerationRequest) -> GenerationResult:
        """Generate one candidate without parsing or executing its KQL."""

    def count_tokens(self, request: GenerationRequest) -> TokenCount:
        """Count the exact rendered request with the provider tokenizer."""

    def describe(self) -> ModelDescriptor:
        """Return immutable model and tokenizer provenance."""


def require_generation_matches_request(
    result: GenerationResult, request: GenerationRequest
) -> None:
    """Fail closed when provider result metadata differs from its request."""
    expected = (
        ("request_id", result.request_id, request.request_id),
        ("seed", result.seed, request.seed),
        ("candidate_number", result.candidate_number, request.candidate_number),
        ("retry_number", result.retry_number, request.retry_number),
        ("decoding", result.decoding, request.decoding),
    )
    for field_name, observed, requested in expected:
        if observed != requested:
            raise ModelProviderError(
                ModelProviderErrorCode.INVALID_RESPONSE,
                f"provider result {field_name} differs from request",
            )


def _require_digest(value: str, *, field_name: str) -> None:
    if len(value) != 64 or any(
        character not in "0123456789abcdef" for character in value
    ):
        raise ValueError(f"{field_name} must be a lowercase SHA-256 digest")
