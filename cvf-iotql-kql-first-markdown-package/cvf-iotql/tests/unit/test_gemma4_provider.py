"""Concrete Gemma provider behavior through framework-free deterministic fakes."""

from __future__ import annotations

from pathlib import Path

from cvf_iotql.models import (
    ChatMessage,
    ChatRole,
    DecodingConfig,
    Gemma4LoadedComponents,
    Gemma4Provider,
    GenerationRequest,
    load_gemma4_model_config,
)


class _Vector(list[int]):
    pass


class _Matrix(list[_Vector]):
    pass


class _Batch(dict[str, _Matrix]):
    def to(self, device: str) -> _Batch:
        assert device == "cuda:0"
        return self


class _Tokenizer:
    eos_token_id = 1

    def __len__(self) -> int:
        return 262_144


class _Processor:
    tokenizer = _Tokenizer()
    chat_template = "official-gemma-template"
    rendered_messages: list[dict[str, str]] | None = None
    enable_thinking: bool | None = None

    def apply_chat_template(
        self,
        messages: list[dict[str, str]],
        *,
        tokenize: bool,
        add_generation_prompt: bool,
        enable_thinking: bool,
    ) -> str:
        assert tokenize is False
        assert add_generation_prompt is True
        self.rendered_messages = messages
        self.enable_thinking = enable_thinking
        return "official-rendered-prompt"

    def __call__(self, *, text: str, return_tensors: str) -> _Batch:
        assert text == "official-rendered-prompt"
        assert return_tensors == "pt"
        return _Batch(input_ids=_Matrix([_Vector([10, 11, 12])]))

    def decode(self, tokens: _Vector, *, skip_special_tokens: bool) -> str:
        assert tokens == [20, 2]
        if not skip_special_tokens:
            return (
                '<|channel>thought\n<channel|>{"revised_query":"IoTTelemetry | take 1"}'
            )
        return (
            '{"abstain":false,"abstain_reason":null,'
            '"applicability_rationale":"The device context is present.",'
            '"change_summary":["Keep the bounded device query."],'
            '"revised_query":"IoTTelemetry | take 1"}'
        )


class _Model:
    device = "cuda:0"
    config = type("Config", (), {"eos_token_id": [1, 2]})()

    def generate(self, **kwargs: object) -> _Matrix:
        assert kwargs["do_sample"] is False
        assert kwargs["max_new_tokens"] == 32
        return _Matrix([_Vector([10, 11, 12, 20, 2])])


class _Cuda:
    def is_available(self) -> bool:
        return True

    def manual_seed_all(self, seed: int) -> None:
        assert seed == 13

    def reset_peak_memory_stats(self) -> None:
        pass

    def max_memory_allocated(self) -> int:
        return 4096


class _Torch:
    cuda = _Cuda()

    def manual_seed(self, seed: int) -> None:
        assert seed == 13


def _request() -> GenerationRequest:
    return GenerationRequest(
        request_id="gemma-provider-test",
        messages=(
            ChatMessage(role=ChatRole.SYSTEM, content="Return JSON."),
            ChatMessage(role=ChatRole.USER, content="Refine this KQL."),
        ),
        response_schema_id="cvf-iotql-model-output-v1",
        seed=13,
        candidate_number=0,
        retry_number=0,
        decoding=DecodingConfig(
            temperature=0.0,
            top_p=1.0,
            do_sample=False,
            max_output_tokens=32,
        ),
    )


def test_provider_uses_official_template_and_preserves_raw_result() -> None:
    processor = _Processor()
    config = load_gemma4_model_config(Path("configs/models/gemma4_e4b_smoke.toml"))
    provider = Gemma4Provider(
        config,
        Gemma4LoadedComponents(
            torch=_Torch(),
            processor=processor,
            model=_Model(),
            compute_dtype_name="bfloat16",
        ),
    )

    count = provider.count_tokens(_request())
    result = provider.generate(_request())

    assert count.input_tokens == 3
    assert processor.enable_thinking is False
    assert processor.rendered_messages == [
        {"role": "system", "content": "Return JSON."},
        {"role": "user", "content": "Refine this KQL."},
    ]
    assert "<|channel>thought" in result.raw_response_text
    assert result.thinking_text is None
    assert result.final_answer_text.startswith('{"abstain":false')
    assert result.input_token_count == 3
    assert result.output_token_count == 2
    assert result.stop_reason == "eos_token"
    assert result.peak_inference_memory_bytes == 4096
    assert provider.describe() == config.descriptor
    identity = provider.processor_identity()
    assert identity.vocabulary_size == 262_144
    assert len(identity.chat_template_sha256) == 64
