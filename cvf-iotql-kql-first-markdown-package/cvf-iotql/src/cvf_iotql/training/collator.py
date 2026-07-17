"""Text-only official-template collator with fail-closed completion masking."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, cast

from cvf_iotql.training.formatting import (
    completion_only_labels,
    gemma_assistant_header_ids,
)


class Gemma4CompletionCollator:
    """Render official conversations and supervise assistant completion only."""

    def __init__(self, processor: Any, *, max_length: int) -> None:
        if max_length <= 0:
            raise ValueError("max_length must be positive")
        self._processor = processor
        self._max_length = max_length
        self._header_ids = gemma_assistant_header_ids(processor.tokenizer)
        self._pad_token_id = cast(int | None, processor.tokenizer.pad_token_id)
        processor.tokenizer.padding_side = "right"

    def __call__(self, examples: Sequence[Mapping[str, object]]) -> Mapping[str, Any]:
        """Return a model batch whose labels mask prompt/header/padding tokens."""
        texts: list[str] = []
        for index, example in enumerate(examples):
            messages = example.get("messages")
            if not isinstance(messages, list) or len(messages) != 3:
                raise ValueError(f"training example {index} has invalid messages")
            rendered = self._processor.apply_chat_template(
                messages,
                add_generation_prompt=False,
                tokenize=False,
                enable_thinking=False,
            )
            if not isinstance(rendered, str) or not rendered.strip():
                raise ValueError(f"training example {index} rendered empty text")
            texts.append(rendered.strip())
        batch = self._processor(
            text=texts,
            return_tensors="pt",
            padding=True,
            truncation=True,
            max_length=self._max_length,
        )
        labels = batch["input_ids"].clone()
        attention = batch.get("attention_mask")
        for index in range(len(examples)):
            row = tuple(int(value) for value in batch["input_ids"][index].tolist())
            attention_row = (
                None
                if attention is None
                else tuple(int(value) for value in attention[index].tolist())
            )
            masked = completion_only_labels(
                row,
                assistant_header_ids=self._header_ids,
                attention_mask=attention_row,
                pad_token_id=self._pad_token_id,
            )
            labels[index] = labels[index].new_tensor(masked)
        batch["labels"] = labels
        return cast(Mapping[str, Any], batch)
