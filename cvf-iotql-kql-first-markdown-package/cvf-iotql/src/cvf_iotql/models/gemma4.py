"""Pinned Gemma 4 configuration and local provider implementation."""

from __future__ import annotations

import hashlib
import json
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from importlib import import_module
from pathlib import Path
from time import perf_counter
from typing import Any, Final, cast

from cvf_iotql.domain._validation import require_non_empty
from cvf_iotql.models.provider import (
    GenerationRequest,
    GenerationResult,
    ModelDescriptor,
    ModelProviderError,
    ModelProviderErrorCode,
    TokenCount,
)

DEFAULT_GEMMA4_E4B_CONFIG: Final = Path("configs/models/gemma4_e4b_smoke.toml")
DEFAULT_GEMMA4_12B_CONFIG: Final = Path("configs/models/gemma4_12b_primary.toml")

GEMMA4_E4B_ID: Final = "google/gemma-4-E4B-it"
GEMMA4_E4B_REVISION: Final = "fa62d88df2e6df5efa9d26ad6b3beaea2765f0cd"
GEMMA4_12B_ID: Final = "google/gemma-4-12B-it"
GEMMA4_12B_REVISION: Final = "12ace6d648d72bd41519e140f1185f34d38c7e3d"

_PINNED_TARGETS: Final = {
    GEMMA4_E4B_ID: GEMMA4_E4B_REVISION,
    GEMMA4_12B_ID: GEMMA4_12B_REVISION,
}


class Gemma4ConfigurationError(ValueError):
    """Raised when a Gemma target configuration is incomplete or unsafe."""


class Gemma4DependencyError(RuntimeError):
    """Raised when the optional local model stack cannot be imported."""


@dataclass(frozen=True, slots=True)
class Gemma4QuantizationConfig:
    """Frozen QLoRA quantization controls shared by preflight and training."""

    load_in_4bit: bool
    quant_type: str
    use_double_quant: bool
    compute_dtype_policy: str
    quant_storage_policy: str

    def __post_init__(self) -> None:
        if not self.load_in_4bit:
            raise ValueError("Gemma 4 Issue 013 profiles require 4-bit loading")
        if self.quant_type != "nf4":
            raise ValueError("Gemma 4 Issue 013 profiles require NF4 quantization")
        if not self.use_double_quant:
            raise ValueError("Gemma 4 Issue 013 profiles require double quantization")
        if self.compute_dtype_policy != "bf16_if_supported_else_fp16":
            raise ValueError("unsupported Gemma 4 compute dtype policy")
        if self.quant_storage_policy != "same_as_compute_dtype":
            raise ValueError("unsupported Gemma 4 quantization storage policy")


@dataclass(frozen=True, slots=True)
class Gemma4ModelConfig:
    """Complete immutable identity and loading policy for one Gemma 4 target."""

    schema_version: int
    profile_id: str
    profile_version: int
    provider_id: str
    model_id: str
    model_revision: str
    processor_id: str
    processor_revision: str
    context_window_tokens: int
    thinking_enabled: bool
    trust_remote_code: bool
    local_files_only: bool
    device_map: str
    quantization: Gemma4QuantizationConfig
    config_sha256: str

    def __post_init__(self) -> None:
        if self.schema_version != 1:
            raise ValueError("Gemma 4 model schema_version must be 1")
        for field_name in ("profile_id", "provider_id"):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        if self.profile_version <= 0:
            raise ValueError("profile_version must be positive")
        validate_gemma4_target(self.model_id, self.model_revision)
        if self.processor_id != self.model_id:
            raise ValueError("processor_id must match the target model_id")
        if self.processor_revision != self.model_revision:
            raise ValueError("processor_revision must match model_revision")
        if self.provider_id != "local-gemma4-transformers":
            raise ValueError("unsupported Gemma 4 provider_id")
        if self.context_window_tokens <= 0:
            raise ValueError("context_window_tokens must be positive")
        if self.thinking_enabled:
            raise ValueError("thinking must remain disabled for primary Issue 013")
        if self.trust_remote_code:
            raise ValueError("trust_remote_code must remain false")
        if self.device_map != "auto":
            raise ValueError("Issue 013 supports only device_map=auto")
        _require_digest(self.config_sha256, field_name="config_sha256")

    @property
    def descriptor(self) -> ModelDescriptor:
        """Return the provider-neutral immutable model identity."""
        return ModelDescriptor(
            provider_id=self.provider_id,
            model_id=self.model_id,
            model_revision=self.model_revision,
            tokenizer_id=self.processor_id,
            tokenizer_revision=self.processor_revision,
            context_window_tokens=self.context_window_tokens,
            thinking_enabled=self.thinking_enabled,
        )


@dataclass(frozen=True, slots=True)
class Gemma4LoadedComponents:
    """Opaque optional-framework objects used by the concrete provider/trainer."""

    torch: Any
    processor: Any
    model: Any
    compute_dtype_name: str


@dataclass(frozen=True, slots=True)
class Gemma4ProcessorIdentity:
    """Measured official-template and unchanged-vocabulary reload identity."""

    chat_template_sha256: str
    vocabulary_size: int

    def __post_init__(self) -> None:
        _require_digest(
            self.chat_template_sha256,
            field_name="chat_template_sha256",
        )
        if self.vocabulary_size <= 0:
            raise ValueError("processor vocabulary size must be positive")


_ROOT_KEYS = {
    "schema_version",
    "profile_id",
    "profile_version",
    "provider_id",
    "model_id",
    "model_revision",
    "processor_id",
    "processor_revision",
    "context_window_tokens",
    "thinking_enabled",
    "trust_remote_code",
    "local_files_only",
    "device_map",
    "quantization",
}
_QUANTIZATION_KEYS = {
    "load_in_4bit",
    "quant_type",
    "use_double_quant",
    "compute_dtype_policy",
    "quant_storage_policy",
}


def validate_gemma4_target(model_id: str, revision: str) -> None:
    """Reject drafter, unsupported, mutable, or unexpectedly revised targets."""
    require_non_empty(model_id, field_name="model_id")
    require_non_empty(revision, field_name="model_revision")
    if model_id.casefold().endswith("-assistant"):
        raise ValueError(
            "Gemma 4 -assistant checkpoints are speculative-decoding drafters, "
            "not Issue 013 target models"
        )
    expected_revision = _PINNED_TARGETS.get(model_id)
    if expected_revision is None:
        raise ValueError("model_id is not an Issue 013 Gemma 4 target")
    if revision != expected_revision:
        raise ValueError(
            f"model_revision for {model_id} must equal the pinned immutable revision"
        )
    _require_commit(revision, field_name="model_revision")


def load_gemma4_model_config(
    path: Path = DEFAULT_GEMMA4_E4B_CONFIG,
) -> Gemma4ModelConfig:
    """Load one strict Gemma 4 TOML profile without importing model libraries."""
    try:
        data = path.read_bytes()
    except FileNotFoundError as error:
        raise Gemma4ConfigurationError(
            f"Gemma 4 configuration does not exist: {path}"
        ) from error
    except OSError as error:
        raise Gemma4ConfigurationError(f"cannot read {path}: {error}") from error
    return parse_gemma4_model_config(data)


def parse_gemma4_model_config(data: bytes) -> Gemma4ModelConfig:
    """Parse, validate, and canonically hash one Gemma 4 model profile."""
    try:
        decoded = tomllib.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise Gemma4ConfigurationError(f"invalid Gemma 4 TOML: {error}") from error
    root = _mapping(decoded, location="root")
    _keys(root, _ROOT_KEYS, location="root")
    quantization = _mapping(root["quantization"], location="quantization")
    _keys(quantization, _QUANTIZATION_KEYS, location="quantization")
    resolved: dict[str, object] = {
        "schema_version": _integer(root, "schema_version", location="root"),
        "profile_id": _string(root, "profile_id", location="root"),
        "profile_version": _integer(root, "profile_version", location="root"),
        "provider_id": _string(root, "provider_id", location="root"),
        "model_id": _string(root, "model_id", location="root"),
        "model_revision": _string(root, "model_revision", location="root"),
        "processor_id": _string(root, "processor_id", location="root"),
        "processor_revision": _string(root, "processor_revision", location="root"),
        "context_window_tokens": _integer(
            root, "context_window_tokens", location="root"
        ),
        "thinking_enabled": _boolean(root, "thinking_enabled", location="root"),
        "trust_remote_code": _boolean(root, "trust_remote_code", location="root"),
        "local_files_only": _boolean(root, "local_files_only", location="root"),
        "device_map": _string(root, "device_map", location="root"),
        "quantization": {
            "load_in_4bit": _boolean(
                quantization, "load_in_4bit", location="quantization"
            ),
            "quant_type": _string(quantization, "quant_type", location="quantization"),
            "use_double_quant": _boolean(
                quantization, "use_double_quant", location="quantization"
            ),
            "compute_dtype_policy": _string(
                quantization, "compute_dtype_policy", location="quantization"
            ),
            "quant_storage_policy": _string(
                quantization, "quant_storage_policy", location="quantization"
            ),
        },
    }
    config_hash = hashlib.sha256(_canonical_json_bytes(resolved)).hexdigest()
    quant_values = cast(dict[str, object], resolved["quantization"])
    try:
        return Gemma4ModelConfig(
            schema_version=cast(int, resolved["schema_version"]),
            profile_id=cast(str, resolved["profile_id"]),
            profile_version=cast(int, resolved["profile_version"]),
            provider_id=cast(str, resolved["provider_id"]),
            model_id=cast(str, resolved["model_id"]),
            model_revision=cast(str, resolved["model_revision"]),
            processor_id=cast(str, resolved["processor_id"]),
            processor_revision=cast(str, resolved["processor_revision"]),
            context_window_tokens=cast(int, resolved["context_window_tokens"]),
            thinking_enabled=cast(bool, resolved["thinking_enabled"]),
            trust_remote_code=cast(bool, resolved["trust_remote_code"]),
            local_files_only=cast(bool, resolved["local_files_only"]),
            device_map=cast(str, resolved["device_map"]),
            quantization=Gemma4QuantizationConfig(
                load_in_4bit=cast(bool, quant_values["load_in_4bit"]),
                quant_type=cast(str, quant_values["quant_type"]),
                use_double_quant=cast(bool, quant_values["use_double_quant"]),
                compute_dtype_policy=cast(str, quant_values["compute_dtype_policy"]),
                quant_storage_policy=cast(str, quant_values["quant_storage_policy"]),
            ),
            config_sha256=config_hash,
        )
    except ValueError as error:
        raise Gemma4ConfigurationError(
            f"invalid Gemma 4 configuration: {error}"
        ) from error


class Gemma4Provider:
    """Local Transformers provider with no KQL execution capability."""

    def __init__(
        self,
        config: Gemma4ModelConfig,
        components: Gemma4LoadedComponents,
    ) -> None:
        self._config = config
        self._torch = components.torch
        self._processor = components.processor
        self._model = components.model

    @classmethod
    def load(
        cls,
        config: Gemma4ModelConfig,
        *,
        adapter_path: Path | None = None,
    ) -> Gemma4Provider:
        """Load the exact target and optional local adapter."""
        return cls(config, load_gemma4_components(config, adapter_path=adapter_path))

    def describe(self) -> ModelDescriptor:
        """Return immutable model and processor identity."""
        return self._config.descriptor

    def processor_identity(self) -> Gemma4ProcessorIdentity:
        """Measure the exact reloaded official template and vocabulary."""
        return Gemma4ProcessorIdentity(
            chat_template_sha256=chat_template_sha256(self._processor),
            vocabulary_size=tokenizer_vocabulary_size(self._processor),
        )

    def count_tokens(self, request: GenerationRequest) -> TokenCount:
        """Count the official rendered prompt with the exact processor."""
        input_count, _ = self._render_and_tokenize(request)
        return TokenCount(input_tokens=input_count)

    def generate(self, request: GenerationRequest) -> GenerationResult:
        """Generate one raw candidate under the provider-neutral request."""
        input_count, inputs = self._render_and_tokenize(request)
        maximum = input_count + request.decoding.max_output_tokens
        if maximum > self._config.context_window_tokens:
            raise ModelProviderError(
                ModelProviderErrorCode.TOKENIZATION,
                "rendered request plus output budget exceeds context window",
            )
        self._seed(request.seed)
        self._reset_peak_memory()
        generation_kwargs: dict[str, object] = {
            "max_new_tokens": request.decoding.max_output_tokens,
            "do_sample": request.decoding.do_sample,
        }
        if request.decoding.do_sample:
            generation_kwargs.update(
                temperature=request.decoding.temperature,
                top_p=request.decoding.top_p,
            )
        started = perf_counter()
        try:
            outputs = self._model.generate(**inputs, **generation_kwargs)
        except Exception as error:
            raise ModelProviderError(
                ModelProviderErrorCode.GENERATION,
                f"Gemma 4 generation failed: {type(error).__name__}: {error}",
            ) from error
        latency = perf_counter() - started
        generated_ids = outputs[0][input_count:]
        output_count = _sequence_length(generated_ids)
        raw_text = cast(
            str,
            self._processor.decode(generated_ids, skip_special_tokens=False),
        )
        final_text = cast(
            str,
            self._processor.decode(generated_ids, skip_special_tokens=True),
        ).strip()
        thinking_text = _extract_thinking(raw_text)
        return GenerationResult(
            request_id=request.request_id,
            provider_request_id=None,
            raw_response_text=raw_text,
            final_answer_text=final_text,
            thinking_text=thinking_text,
            input_token_count=input_count,
            output_token_count=output_count,
            stop_reason=self._stop_reason(
                generated_ids,
                max_output_tokens=request.decoding.max_output_tokens,
            ),
            seed=request.seed,
            candidate_number=request.candidate_number,
            retry_number=request.retry_number,
            decoding=request.decoding,
            latency_seconds=latency,
            peak_inference_memory_bytes=self._peak_memory(),
        )

    def _render_and_tokenize(
        self, request: GenerationRequest
    ) -> tuple[int, Mapping[str, Any]]:
        messages = [
            {"role": message.role.value, "content": message.content}
            for message in request.messages
        ]
        try:
            rendered = self._processor.apply_chat_template(
                messages,
                tokenize=False,
                add_generation_prompt=True,
                enable_thinking=False,
            )
            inputs = self._processor(text=rendered, return_tensors="pt")
            input_count = _sequence_length(inputs["input_ids"][0])
            model_inputs = inputs.to(self._model.device)
        except Exception as error:
            raise ModelProviderError(
                ModelProviderErrorCode.TOKENIZATION,
                f"Gemma 4 prompt rendering failed: {type(error).__name__}: {error}",
            ) from error
        return input_count, cast(Mapping[str, Any], model_inputs)

    def _seed(self, seed: int) -> None:
        self._torch.manual_seed(seed)
        if self._torch.cuda.is_available():
            self._torch.cuda.manual_seed_all(seed)

    def _reset_peak_memory(self) -> None:
        if self._torch.cuda.is_available():
            self._torch.cuda.reset_peak_memory_stats()

    def _peak_memory(self) -> int | None:
        if not self._torch.cuda.is_available():
            return None
        return int(self._torch.cuda.max_memory_allocated())

    def _stop_reason(self, generated_ids: Any, *, max_output_tokens: int) -> str:
        if _sequence_length(generated_ids) == 0:
            return "empty"
        eos_token_ids: set[int] = set()
        for source in (
            self._processor.tokenizer,
            getattr(self._model, "config", None),
            getattr(self._model, "generation_config", None),
        ):
            value = getattr(source, "eos_token_id", None)
            if isinstance(value, int) and not isinstance(value, bool):
                eos_token_ids.add(value)
            elif isinstance(value, (list, tuple)):
                eos_token_ids.update(
                    token_id
                    for token_id in value
                    if isinstance(token_id, int) and not isinstance(token_id, bool)
                )
        last_token = _last_token(generated_ids)
        if last_token in eos_token_ids:
            return "eos_token"
        if _sequence_length(generated_ids) < max_output_tokens:
            return "stop_sequence"
        return "max_output_tokens"


def load_gemma4_components(
    config: Gemma4ModelConfig,
    *,
    adapter_path: Path | None = None,
) -> Gemma4LoadedComponents:
    """Load the optional pinned stack and one quantized local target."""
    try:
        torch = import_module("torch")
        transformers = import_module("transformers")
    except ImportError as error:
        raise Gemma4DependencyError(
            "Gemma 4 requires the optional 'training' dependency group"
        ) from error
    if not bool(torch.cuda.is_available()):
        raise Gemma4DependencyError("Gemma 4 QLoRA requires an available CUDA device")
    compute_dtype = torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
    quantization_config = transformers.BitsAndBytesConfig(
        load_in_4bit=config.quantization.load_in_4bit,
        bnb_4bit_use_double_quant=config.quantization.use_double_quant,
        bnb_4bit_quant_type=config.quantization.quant_type,
        bnb_4bit_compute_dtype=compute_dtype,
        bnb_4bit_quant_storage=compute_dtype,
    )
    load_kwargs: dict[str, object] = {
        "revision": config.model_revision,
        "trust_remote_code": config.trust_remote_code,
        "local_files_only": config.local_files_only,
        "device_map": config.device_map,
        "dtype": compute_dtype,
        "quantization_config": quantization_config,
    }
    try:
        processor = transformers.AutoProcessor.from_pretrained(
            config.processor_id,
            revision=config.processor_revision,
            trust_remote_code=config.trust_remote_code,
            local_files_only=config.local_files_only,
        )
        model = transformers.AutoModelForMultimodalLM.from_pretrained(
            config.model_id,
            **load_kwargs,
        )
        if adapter_path is not None:
            peft = import_module("peft")
            model = peft.PeftModel.from_pretrained(
                model,
                str(adapter_path),
                is_trainable=False,
            )
        model.eval()
    except Exception as error:
        raise Gemma4DependencyError(
            f"cannot load pinned Gemma 4 target: {type(error).__name__}: {error}"
        ) from error
    return Gemma4LoadedComponents(
        torch=torch,
        processor=processor,
        model=model,
        compute_dtype_name=str(compute_dtype).removeprefix("torch."),
    )


def load_gemma4_processor(config: Gemma4ModelConfig) -> Any:
    """Load only the exact pinned processor for offline prompt/token audits."""
    try:
        transformers = import_module("transformers")
    except ImportError as error:
        raise Gemma4DependencyError(
            "Gemma 4 processor audits require the optional 'training' dependency group"
        ) from error
    try:
        return transformers.AutoProcessor.from_pretrained(
            config.processor_id,
            revision=config.processor_revision,
            trust_remote_code=config.trust_remote_code,
            local_files_only=config.local_files_only,
        )
    except Exception as error:
        raise Gemma4DependencyError(
            f"cannot load pinned Gemma 4 processor: {type(error).__name__}: {error}"
        ) from error


def official_chat_template(processor: Any) -> str:
    """Return the exact official processor template or fail closed."""
    template = getattr(processor, "chat_template", None)
    if template is None:
        template = getattr(getattr(processor, "tokenizer", None), "chat_template", None)
    if not isinstance(template, str) or not template.strip():
        raise Gemma4ConfigurationError("official processor chat template is missing")
    return template


def chat_template_sha256(processor: Any) -> str:
    """Hash the exact official processor template."""
    return hashlib.sha256(official_chat_template(processor).encode("utf-8")).hexdigest()


def tokenizer_vocabulary_size(processor: Any) -> int:
    """Return the full processor-tokenizer vocabulary size."""
    tokenizer = getattr(processor, "tokenizer", None)
    if tokenizer is None:
        raise Gemma4ConfigurationError("processor tokenizer is missing")
    size = len(tokenizer)
    if isinstance(size, bool) or not isinstance(size, int) or size <= 0:
        raise Gemma4ConfigurationError("processor tokenizer size is invalid")
    return size


def _extract_thinking(raw_text: str) -> str | None:
    start_marker = "<|channel>thought"
    end_marker = "<channel|>"
    start = raw_text.find(start_marker)
    if start < 0:
        return None
    content_start = raw_text.find("\n", start + len(start_marker))
    if content_start < 0:
        return None
    end = raw_text.find(end_marker, content_start + 1)
    if end < 0:
        return None
    value = raw_text[content_start + 1 : end].strip()
    return value or None


def _sequence_length(value: Any) -> int:
    shape = getattr(value, "shape", None)
    if shape is not None:
        return int(shape[-1])
    return len(value)


def _last_token(value: Any) -> int:
    token = value[-1]
    item = getattr(token, "item", None)
    return int(item() if callable(item) else token)


def _canonical_json_bytes(value: object) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


def _mapping(value: object, *, location: str) -> Mapping[str, object]:
    if not isinstance(value, dict) or any(not isinstance(key, str) for key in value):
        raise Gemma4ConfigurationError(f"{location} must be a TOML table")
    return cast(Mapping[str, object], value)


def _keys(raw: Mapping[str, object], expected: set[str], *, location: str) -> None:
    if set(raw) != expected:
        missing = sorted(expected - set(raw))
        extra = sorted(set(raw) - expected)
        raise Gemma4ConfigurationError(
            f"{location} keys differ: missing={missing}, extra={extra}"
        )


def _string(raw: Mapping[str, object], key: str, *, location: str) -> str:
    value = raw[key]
    if not isinstance(value, str) or not value.strip():
        raise Gemma4ConfigurationError(f"{location}.{key} must be non-empty text")
    return value


def _integer(raw: Mapping[str, object], key: str, *, location: str) -> int:
    value = raw[key]
    if isinstance(value, bool) or not isinstance(value, int):
        raise Gemma4ConfigurationError(f"{location}.{key} must be an integer")
    return value


def _boolean(raw: Mapping[str, object], key: str, *, location: str) -> bool:
    value = raw[key]
    if not isinstance(value, bool):
        raise Gemma4ConfigurationError(f"{location}.{key} must be a boolean")
    return value


def _require_commit(value: str, *, field_name: str) -> None:
    if len(value) != 40 or any(
        character not in "0123456789abcdef" for character in value
    ):
        raise ValueError(f"{field_name} must be a lowercase 40-character commit")


def _require_digest(value: str, *, field_name: str) -> None:
    if len(value) != 64 or any(
        character not in "0123456789abcdef" for character in value
    ):
        raise ValueError(f"{field_name} must be a lowercase SHA-256 digest")
