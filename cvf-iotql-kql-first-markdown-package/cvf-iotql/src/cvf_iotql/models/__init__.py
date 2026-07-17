"""Backend-neutral model-provider and structured-output contracts."""

from cvf_iotql.models.parsing import (
    StructuredOutputError,
    StructuredOutputErrorCode,
    parse_structured_output,
)
from cvf_iotql.models.provider import (
    ChatMessage,
    ChatRole,
    DecodingConfig,
    GenerationRequest,
    GenerationResult,
    ModelDescriptor,
    ModelProvider,
    ModelProviderError,
    ModelProviderErrorCode,
    StructuredModelOutput,
    TokenCount,
    require_generation_matches_request,
)

__all__ = [
    "ChatMessage",
    "ChatRole",
    "DecodingConfig",
    "GenerationRequest",
    "GenerationResult",
    "ModelDescriptor",
    "ModelProvider",
    "ModelProviderError",
    "ModelProviderErrorCode",
    "StructuredModelOutput",
    "StructuredOutputError",
    "StructuredOutputErrorCode",
    "TokenCount",
    "parse_structured_output",
    "require_generation_matches_request",
]
