"""Unit tests for the backend-neutral model-provider contracts."""

from dataclasses import replace

import pytest

from cvf_iotql.models import (
    ChatMessage,
    ChatRole,
    DecodingConfig,
    GenerationRequest,
    GenerationResult,
    ModelDescriptor,
    ModelProvider,
    ModelProviderError,
    ModelProviderErrorCode,
    require_generation_matches_request,
)


def _request() -> GenerationRequest:
    return GenerationRequest(
        request_id="request-1",
        messages=(
            ChatMessage(ChatRole.SYSTEM, "Return JSON."),
            ChatMessage(ChatRole.USER, "Refine this synthetic KQL."),
        ),
        response_schema_id="cvf-iotql-model-output-v1",
        seed=11,
        candidate_number=0,
        retry_number=0,
        decoding=DecodingConfig(
            temperature=0.0,
            top_p=1.0,
            do_sample=False,
            max_output_tokens=128,
        ),
    )


def _result(request: GenerationRequest) -> GenerationResult:
    return GenerationResult(
        request_id=request.request_id,
        provider_request_id="provider-request-1",
        raw_response_text="{}",
        final_answer_text="{}",
        thinking_text=None,
        input_token_count=12,
        output_token_count=2,
        stop_reason="stop",
        seed=request.seed,
        candidate_number=request.candidate_number,
        retry_number=request.retry_number,
        decoding=request.decoding,
    )


def test_provider_protocol_has_generation_metadata_but_no_executor() -> None:
    assert {"generate", "count_tokens", "describe"} <= set(ModelProvider.__dict__)
    assert "execute" not in ModelProvider.__dict__

    descriptor = ModelDescriptor(
        provider_id="local",
        model_id="model",
        model_revision="immutable-revision",
        tokenizer_id="tokenizer",
        tokenizer_revision="immutable-tokenizer-revision",
        context_window_tokens=8192,
        thinking_enabled=False,
    )
    assert descriptor.context_window_tokens == 8192


def test_model_descriptor_rejects_obviously_mutable_revisions() -> None:
    with pytest.raises(ValueError, match="model_revision must be an immutable"):
        ModelDescriptor(
            provider_id="local",
            model_id="model",
            model_revision="main",
            tokenizer_id="tokenizer",
            tokenizer_revision="immutable-tokenizer-revision",
            context_window_tokens=8192,
            thinking_enabled=False,
        )


def test_generation_result_must_match_exact_request_metadata() -> None:
    request = _request()
    require_generation_matches_request(_result(request), request)

    with pytest.raises(ModelProviderError, match="seed differs") as error_info:
        require_generation_matches_request(replace(_result(request), seed=12), request)
    assert error_info.value.code is ModelProviderErrorCode.INVALID_RESPONSE
    assert error_info.value.retryable is False


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"temperature": -0.1}, "temperature"),
        ({"top_p": 0.0}, "top_p"),
        ({"max_output_tokens": 0}, "max_output_tokens"),
        ({"temperature": 0.1}, "non-sampling"),
    ],
)
def test_decoding_config_rejects_invalid_or_ambiguous_settings(
    changes: dict[str, object], message: str
) -> None:
    base: dict[str, object] = {
        "temperature": 0.0,
        "top_p": 1.0,
        "do_sample": False,
        "max_output_tokens": 128,
    }
    base.update(changes)
    with pytest.raises(ValueError, match=message):
        DecodingConfig(**base)  # type: ignore[arg-type]


def test_provider_errors_retain_normalized_retry_disposition() -> None:
    error = ModelProviderError(
        ModelProviderErrorCode.TIMEOUT,
        "local model invocation timed out",
        retryable=True,
    )
    assert error.code is ModelProviderErrorCode.TIMEOUT
    assert error.retryable is True
    assert str(error) == "local model invocation timed out"
