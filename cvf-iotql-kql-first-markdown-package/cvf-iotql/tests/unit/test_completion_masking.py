"""Completion-only loss boundary tests independent of a model framework."""

from typing import Any

import pytest

from cvf_iotql.training import (
    CompletionMaskError,
    completion_only_labels,
    gemma_assistant_header_ids,
)


class _HeaderTokenizer:
    unk_token_id = 3

    def encode(self, text: str, *, add_special_tokens: bool) -> list[int]:
        assert text == "<|turn>model\n"
        assert add_special_tokens is False
        return [105, 4368, 107]


class _BrokenHeaderTokenizer:
    unk_token_id = 3

    def encode(self, text: str, *, add_special_tokens: bool) -> Any:
        del text, add_special_tokens
        return [105, 4368, 3]


def test_completion_mask_excludes_prompt_header_and_padding() -> None:
    labels = completion_only_labels(
        (1, 2, 3, 40, 41, 42, 50, 51, 0, 0),
        assistant_header_ids=(40, 41, 42),
        attention_mask=(1, 1, 1, 1, 1, 1, 1, 1, 0, 0),
        pad_token_id=0,
    )

    assert labels == (-100, -100, -100, -100, -100, -100, 50, 51, -100, -100)


def test_completion_mask_rejects_missing_header() -> None:
    with pytest.raises(CompletionMaskError, match="observed=0"):
        completion_only_labels((1, 2, 3), assistant_header_ids=(40, 41, 42))


def test_completion_mask_rejects_ambiguous_header() -> None:
    with pytest.raises(CompletionMaskError, match="observed=2"):
        completion_only_labels(
            (40, 41, 42, 5, 40, 41, 42, 6),
            assistant_header_ids=(40, 41, 42),
        )


def test_completion_mask_rejects_truncated_completion() -> None:
    with pytest.raises(CompletionMaskError, match="empty or truncated"):
        completion_only_labels(
            (1, 40, 41, 42),
            assistant_header_ids=(40, 41, 42),
        )


def test_gemma_header_is_encoded_as_exact_text_without_special_tokens() -> None:
    assert gemma_assistant_header_ids(_HeaderTokenizer()) == (105, 4368, 107)


def test_gemma_header_rejects_unknown_tokens() -> None:
    with pytest.raises(CompletionMaskError, match="unavailable"):
        gemma_assistant_header_ids(_BrokenHeaderTokenizer())
