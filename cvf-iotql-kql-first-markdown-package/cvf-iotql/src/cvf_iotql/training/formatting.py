"""Completion-only boundaries and labels for official Gemma chat templates."""

from __future__ import annotations

from collections.abc import Sequence


class CompletionMaskError(ValueError):
    """Raised when a rendered conversation cannot be masked safely."""


def find_unique_subsequence(values: Sequence[int], marker: Sequence[int]) -> int:
    """Return the unique marker start or fail closed on missing/ambiguous input."""
    if not marker:
        raise CompletionMaskError("completion marker cannot be empty")
    matches = tuple(
        index
        for index in range(len(values) - len(marker) + 1)
        if tuple(values[index : index + len(marker)]) == tuple(marker)
    )
    if len(matches) != 1:
        raise CompletionMaskError(
            f"completion marker must occur exactly once; observed={len(matches)}"
        )
    return matches[0]


def completion_only_labels(
    input_ids: Sequence[int],
    *,
    assistant_header_ids: Sequence[int],
    attention_mask: Sequence[int] | None = None,
    pad_token_id: int | None = None,
) -> tuple[int, ...]:
    """Mask prompt/header/padding while retaining assistant completion tokens."""
    if not input_ids:
        raise CompletionMaskError("input_ids cannot be empty")
    if attention_mask is not None and len(attention_mask) != len(input_ids):
        raise CompletionMaskError("attention_mask length differs from input_ids")
    marker_start = find_unique_subsequence(input_ids, assistant_header_ids)
    completion_start = marker_start + len(assistant_header_ids)
    if completion_start >= len(input_ids):
        raise CompletionMaskError("assistant completion is empty or truncated")
    labels: list[int] = []
    for index, token_id in enumerate(input_ids):
        is_padding = (attention_mask is not None and attention_mask[index] == 0) or (
            pad_token_id is not None and token_id == pad_token_id
        )
        labels.append(-100 if index < completion_start or is_padding else token_id)
    if all(value == -100 for value in labels):
        raise CompletionMaskError("no supervised completion tokens remain")
    return tuple(labels)


def gemma_assistant_header_ids(tokenizer: object) -> tuple[int, ...]:
    """Resolve the official Gemma assistant-turn header without adding tokens."""
    encoder = getattr(tokenizer, "encode", None)
    if not callable(encoder):
        raise CompletionMaskError("tokenizer cannot encode the Gemma header")
    encoded = encoder("<|turn>model\n", add_special_tokens=False)
    if not isinstance(encoded, list) or any(
        isinstance(token_id, bool) or not isinstance(token_id, int)
        for token_id in encoded
    ):
        raise CompletionMaskError("official Gemma assistant header is invalid")
    resolved = tuple(encoded)
    unknown = getattr(tokenizer, "unk_token_id", None)
    if not resolved or any(
        token_id < 0 or token_id == unknown for token_id in resolved
    ):
        raise CompletionMaskError("official Gemma assistant header is unavailable")
    return resolved
