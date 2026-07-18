"""Strict truncation and fixed-reference artifacts for ordinary DPO."""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from math import isfinite
from pathlib import Path
from typing import Any, cast

from cvf_iotql.domain._validation import require_non_empty
from cvf_iotql.training.manifests import (
    WrittenRecord,
    utc_now_text,
    write_canonical_record,
)


class DPOArtifactError(ValueError):
    """Raised when DPO audit or fixed-reference artifacts are inconsistent."""


@dataclass(frozen=True, slots=True)
class TokenLengthRecord:
    """Exact pre-collator token lengths for one preference pair."""

    record_id: str
    prompt_token_count: int
    chosen_completion_token_count: int
    rejected_completion_token_count: int
    prompt_chosen_token_count: int
    prompt_rejected_token_count: int
    chosen_fits: bool
    rejected_fits: bool

    def __post_init__(self) -> None:
        require_non_empty(self.record_id, field_name="record_id")
        counts = (
            self.prompt_token_count,
            self.chosen_completion_token_count,
            self.rejected_completion_token_count,
            self.prompt_chosen_token_count,
            self.prompt_rejected_token_count,
        )
        if any(value < 0 for value in counts):
            raise ValueError("token counts cannot be negative")
        if self.prompt_token_count <= 0:
            raise ValueError("prompt must contain at least one token")
        if self.prompt_chosen_token_count != (
            self.prompt_token_count + self.chosen_completion_token_count
        ) or self.prompt_rejected_token_count != (
            self.prompt_token_count + self.rejected_completion_token_count
        ):
            raise ValueError("combined token counts are inconsistent")


@dataclass(frozen=True, slots=True)
class TruncationAudit:
    """Pre-optimizer proof that complete chosen/rejected KQL targets fit."""

    max_length: int
    records: tuple[TokenLengthRecord, ...]
    violations: tuple[str, ...]
    passed: bool

    def __post_init__(self) -> None:
        if self.max_length <= 0 or not self.records:
            raise ValueError("truncation audit requires records and max_length")
        record_ids = tuple(item.record_id for item in self.records)
        if len(record_ids) != len(set(record_ids)):
            raise ValueError("truncation audit record IDs must be unique")
        expected = not self.violations and all(
            item.chosen_fits
            and item.rejected_fits
            and item.chosen_completion_token_count > 0
            and item.rejected_completion_token_count > 0
            for item in self.records
        )
        if self.passed is not expected:
            raise ValueError("truncation audit passed flag is inconsistent")


@dataclass(frozen=True, slots=True)
class ReferenceLogProbability:
    """Fixed SFT-reference log probabilities for one ordered preference pair."""

    record_id: str
    chosen_logp: float
    rejected_logp: float

    def __post_init__(self) -> None:
        require_non_empty(self.record_id, field_name="record_id")
        if not isfinite(self.chosen_logp) or not isfinite(self.rejected_logp):
            raise ValueError("reference log probabilities must be finite")


@dataclass(frozen=True, slots=True)
class ReferenceLogProbabilityArtifact:
    """Immutable record-ID-bound fixed-reference cache."""

    schema_version: int
    artifact_kind: str
    created_at_utc: str
    reference_policy_id: str
    reference_storage_policy_id: str
    training_config_sha256: str
    preference_dataset_sha256: str
    framework_dataset_sha256: str
    prompt_rendering_policy_id: str
    dataset_materialization_policy_id: str
    frozen_checkpoint_id: str
    frozen_checkpoint_config_sha256: str
    frozen_sft_adapter_sha256: str
    reference_adapter_tensor_sha256: str
    chat_template_sha256: str
    values: tuple[ReferenceLogProbability, ...]
    final_test_records_used: bool
    hidden_labels_available_to_model: bool

    def __post_init__(self) -> None:
        if self.schema_version != 1 or self.artifact_kind != "dpo_reference_logps":
            raise ValueError("reference-logp artifact identity is unsupported")
        for field_name in (
            "created_at_utc",
            "reference_policy_id",
            "reference_storage_policy_id",
            "frozen_checkpoint_id",
            "prompt_rendering_policy_id",
            "dataset_materialization_policy_id",
        ):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        for field_name in (
            "training_config_sha256",
            "preference_dataset_sha256",
            "framework_dataset_sha256",
            "frozen_checkpoint_config_sha256",
            "frozen_sft_adapter_sha256",
            "reference_adapter_tensor_sha256",
            "chat_template_sha256",
        ):
            _require_digest(getattr(self, field_name), field_name=field_name)
        if not self.values:
            raise ValueError("reference-logp artifact requires values")
        record_ids = tuple(item.record_id for item in self.values)
        if len(record_ids) != len(set(record_ids)):
            raise ValueError("reference-logp record IDs must be unique")
        if self.final_test_records_used or self.hidden_labels_available_to_model:
            raise ValueError("reference-logp artifact cannot use private/test data")


def audit_tokenized_preference_rows(
    rows: Iterable[Mapping[str, object]],
    *,
    expected_record_ids: Sequence[str],
    max_length: int,
    additional_violations: Sequence[str] = (),
) -> TruncationAudit:
    """Measure exact prepared rows without accepting collator truncation."""
    records: list[TokenLengthRecord] = []
    violations = list(additional_violations)
    for index, row in enumerate(rows):
        record_id = _text(row, "record_id", location=f"rows[{index}]")
        prompt_count = len(_token_ids(row, "prompt_ids", location=record_id))
        chosen_count = len(_token_ids(row, "chosen_ids", location=record_id))
        rejected_count = len(_token_ids(row, "rejected_ids", location=record_id))
        chosen_total = prompt_count + chosen_count
        rejected_total = prompt_count + rejected_count
        chosen_fits = chosen_total <= max_length
        rejected_fits = rejected_total <= max_length
        if chosen_count == 0:
            violations.append(f"{record_id}:chosen_completion_empty")
        if rejected_count == 0:
            violations.append(f"{record_id}:rejected_completion_empty")
        if not chosen_fits:
            violations.append(
                f"{record_id}:chosen_total={chosen_total}>max_length={max_length}"
            )
        if not rejected_fits:
            violations.append(
                f"{record_id}:rejected_total={rejected_total}>max_length={max_length}"
            )
        records.append(
            TokenLengthRecord(
                record_id=record_id,
                prompt_token_count=prompt_count,
                chosen_completion_token_count=chosen_count,
                rejected_completion_token_count=rejected_count,
                prompt_chosen_token_count=chosen_total,
                prompt_rejected_token_count=rejected_total,
                chosen_fits=chosen_fits,
                rejected_fits=rejected_fits,
            )
        )
    observed_ids = tuple(item.record_id for item in records)
    if observed_ids != tuple(expected_record_ids):
        raise DPOArtifactError(
            "tokenized preference record order differs from frozen dataset"
        )
    return TruncationAudit(
        max_length=max_length,
        records=tuple(records),
        violations=tuple(violations),
        passed=not violations,
    )


def tokenize_rendered_preference_rows(
    rows: Iterable[Mapping[str, object]],
    *,
    processor: Any,
) -> tuple[tuple[dict[str, object], ...], tuple[str, ...]]:
    """Tokenize exact rendered strings and expose any prompt-prefix mismatch."""
    tokenizer = getattr(processor, "tokenizer", None)
    eos_token = getattr(tokenizer, "eos_token", None)
    if not isinstance(eos_token, str) or not eos_token:
        raise DPOArtifactError("official processor EOS token is missing")
    tokenized: list[dict[str, object]] = []
    violations: list[str] = []
    for index, row in enumerate(rows):
        location = f"rendered_rows[{index}]"
        record_id = _text(row, "record_id", location=location)
        prompt = _text(row, "prompt", location=location)
        chosen = _text(row, "chosen", location=location)
        rejected = _text(row, "rejected", location=location)
        chosen_with_eos = chosen if chosen.endswith(eos_token) else chosen + eos_token
        rejected_with_eos = (
            rejected if rejected.endswith(eos_token) else rejected + eos_token
        )
        prompt_ids = _processor_token_ids(processor, prompt, location=record_id)
        chosen_full = _processor_token_ids(
            processor, prompt + chosen_with_eos, location=f"{record_id}.chosen"
        )
        rejected_full = _processor_token_ids(
            processor, prompt + rejected_with_eos, location=f"{record_id}.rejected"
        )
        chosen_prefix = chosen_full[: len(prompt_ids)] == prompt_ids
        rejected_prefix = rejected_full[: len(prompt_ids)] == prompt_ids
        if not chosen_prefix:
            violations.append(f"{record_id}:chosen_prompt_prefix_mismatch")
        if not rejected_prefix:
            violations.append(f"{record_id}:rejected_prompt_prefix_mismatch")
        tokenized.append(
            {
                "record_id": record_id,
                "prompt_ids": list(prompt_ids),
                "chosen_ids": list(chosen_full[len(prompt_ids) :]),
                "rejected_ids": list(rejected_full[len(prompt_ids) :]),
            }
        )
    return tuple(tokenized), tuple(violations)


def require_prepared_tokens_match(
    prepared_rows: Iterable[Mapping[str, object]],
    *,
    expected_rows: Sequence[Mapping[str, object]],
) -> None:
    """Require pinned TRL preprocessing to retain the audited exact token IDs."""
    prepared = tuple(prepared_rows)
    if len(prepared) != len(expected_rows):
        raise DPOArtifactError("prepared DPO row count differs from token audit")
    for index, (observed, expected) in enumerate(
        zip(prepared, expected_rows, strict=True)
    ):
        location = f"prepared_rows[{index}]"
        if _text(observed, "record_id", location=location) != _text(
            expected, "record_id", location=location
        ):
            raise DPOArtifactError("prepared DPO record order differs from token audit")
        for key in ("prompt_ids", "chosen_ids", "rejected_ids"):
            if _token_ids(observed, key, location=location) != _token_ids(
                expected, key, location=location
            ):
                raise DPOArtifactError(
                    f"pinned TRL changed audited token IDs for {location}.{key}"
                )


def require_truncation_audit(audit: TruncationAudit) -> None:
    """Fail before optimization when either completion would be truncated."""
    if not audit.passed:
        raise DPOArtifactError(
            "preference completion truncation audit failed: "
            + "; ".join(audit.violations)
        )


def truncation_audit_payload(audit: TruncationAudit) -> dict[str, object]:
    """Return one machine-readable pre-optimizer truncation audit."""
    return {
        "schema_version": 1,
        "artifact_kind": "dpo_truncation_audit",
        "created_at_utc": utc_now_text(),
        "max_length": audit.max_length,
        "records": [
            {
                "record_id": item.record_id,
                "prompt_token_count": item.prompt_token_count,
                "chosen_completion_token_count": item.chosen_completion_token_count,
                "rejected_completion_token_count": item.rejected_completion_token_count,
                "prompt_chosen_token_count": item.prompt_chosen_token_count,
                "prompt_rejected_token_count": item.prompt_rejected_token_count,
                "chosen_fits": item.chosen_fits,
                "rejected_fits": item.rejected_fits,
            }
            for item in audit.records
        ],
        "violations": list(audit.violations),
        "passed": audit.passed,
        "truncation_permitted": False,
    }


def reference_logps_from_rows(
    rows: Iterable[Mapping[str, object]],
    *,
    expected_record_ids: Sequence[str],
) -> tuple[ReferenceLogProbability, ...]:
    """Extract finite precomputed values in exact protected record order."""
    values = tuple(
        ReferenceLogProbability(
            record_id=_text(row, "record_id", location=f"rows[{index}]"),
            chosen_logp=_float(row, "ref_chosen_logps", location=f"rows[{index}]"),
            rejected_logp=_float(row, "ref_rejected_logps", location=f"rows[{index}]"),
        )
        for index, row in enumerate(rows)
    )
    if tuple(item.record_id for item in values) != tuple(expected_record_ids):
        raise DPOArtifactError(
            "reference-logp record order differs from frozen preference data"
        )
    return values


def write_reference_logps_artifact(
    path: Path,
    artifact: ReferenceLogProbabilityArtifact,
) -> WrittenRecord:
    """Write one canonical immutable fixed-reference cache."""
    return write_canonical_record(path, reference_logps_payload(artifact))


def load_reference_logps_artifact(path: Path) -> ReferenceLogProbabilityArtifact:
    """Strictly reload a written fixed-reference cache."""
    try:
        decoded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise DPOArtifactError(f"cannot load reference logps: {error}") from error
    raw = _mapping(decoded, location="reference_logps")
    expected = {
        "schema_version",
        "artifact_kind",
        "created_at_utc",
        "reference_policy_id",
        "reference_storage_policy_id",
        "training_config_sha256",
        "preference_dataset_sha256",
        "framework_dataset_sha256",
        "prompt_rendering_policy_id",
        "dataset_materialization_policy_id",
        "frozen_checkpoint_id",
        "frozen_checkpoint_config_sha256",
        "frozen_sft_adapter_sha256",
        "reference_adapter_tensor_sha256",
        "chat_template_sha256",
        "values",
        "final_test_records_used",
        "hidden_labels_available_to_model",
    }
    if set(raw) != expected:
        raise DPOArtifactError(
            "reference-logp keys differ: "
            f"missing={sorted(expected - set(raw))}, extra={sorted(set(raw) - expected)}"
        )
    raw_values = raw["values"]
    if not isinstance(raw_values, list):
        raise DPOArtifactError("reference_logps.values must be a list")
    try:
        return ReferenceLogProbabilityArtifact(
            schema_version=_integer(raw, "schema_version", location="reference_logps"),
            artifact_kind=_text(raw, "artifact_kind", location="reference_logps"),
            created_at_utc=_text(raw, "created_at_utc", location="reference_logps"),
            reference_policy_id=_text(
                raw, "reference_policy_id", location="reference_logps"
            ),
            reference_storage_policy_id=_text(
                raw, "reference_storage_policy_id", location="reference_logps"
            ),
            training_config_sha256=_text(
                raw, "training_config_sha256", location="reference_logps"
            ),
            preference_dataset_sha256=_text(
                raw, "preference_dataset_sha256", location="reference_logps"
            ),
            framework_dataset_sha256=_text(
                raw, "framework_dataset_sha256", location="reference_logps"
            ),
            prompt_rendering_policy_id=_text(
                raw, "prompt_rendering_policy_id", location="reference_logps"
            ),
            dataset_materialization_policy_id=_text(
                raw, "dataset_materialization_policy_id", location="reference_logps"
            ),
            frozen_checkpoint_id=_text(
                raw, "frozen_checkpoint_id", location="reference_logps"
            ),
            frozen_checkpoint_config_sha256=_text(
                raw, "frozen_checkpoint_config_sha256", location="reference_logps"
            ),
            frozen_sft_adapter_sha256=_text(
                raw, "frozen_sft_adapter_sha256", location="reference_logps"
            ),
            reference_adapter_tensor_sha256=_text(
                raw, "reference_adapter_tensor_sha256", location="reference_logps"
            ),
            chat_template_sha256=_text(
                raw, "chat_template_sha256", location="reference_logps"
            ),
            values=tuple(
                _parse_reference_value(item, index=index)
                for index, item in enumerate(cast(list[object], raw_values))
            ),
            final_test_records_used=_boolean(
                raw, "final_test_records_used", location="reference_logps"
            ),
            hidden_labels_available_to_model=_boolean(
                raw,
                "hidden_labels_available_to_model",
                location="reference_logps",
            ),
        )
    except ValueError as error:
        raise DPOArtifactError(f"invalid reference logps: {error}") from error


def reference_logps_payload(
    artifact: ReferenceLogProbabilityArtifact,
) -> dict[str, object]:
    """Return canonical JSON-ready fixed-reference values."""
    return {
        "schema_version": artifact.schema_version,
        "artifact_kind": artifact.artifact_kind,
        "created_at_utc": artifact.created_at_utc,
        "reference_policy_id": artifact.reference_policy_id,
        "reference_storage_policy_id": artifact.reference_storage_policy_id,
        "training_config_sha256": artifact.training_config_sha256,
        "preference_dataset_sha256": artifact.preference_dataset_sha256,
        "framework_dataset_sha256": artifact.framework_dataset_sha256,
        "prompt_rendering_policy_id": artifact.prompt_rendering_policy_id,
        "dataset_materialization_policy_id": (
            artifact.dataset_materialization_policy_id
        ),
        "frozen_checkpoint_id": artifact.frozen_checkpoint_id,
        "frozen_checkpoint_config_sha256": (artifact.frozen_checkpoint_config_sha256),
        "frozen_sft_adapter_sha256": artifact.frozen_sft_adapter_sha256,
        "reference_adapter_tensor_sha256": (artifact.reference_adapter_tensor_sha256),
        "chat_template_sha256": artifact.chat_template_sha256,
        "values": [
            {
                "record_id": item.record_id,
                "chosen_logp": item.chosen_logp,
                "rejected_logp": item.rejected_logp,
            }
            for item in artifact.values
        ],
        "final_test_records_used": artifact.final_test_records_used,
        "hidden_labels_available_to_model": artifact.hidden_labels_available_to_model,
    }


def _parse_reference_value(value: object, *, index: int) -> ReferenceLogProbability:
    location = f"reference_logps.values[{index}]"
    raw = _mapping(value, location=location)
    expected = {"record_id", "chosen_logp", "rejected_logp"}
    if set(raw) != expected:
        raise DPOArtifactError(f"{location} keys differ")
    return ReferenceLogProbability(
        record_id=_text(raw, "record_id", location=location),
        chosen_logp=_float(raw, "chosen_logp", location=location),
        rejected_logp=_float(raw, "rejected_logp", location=location),
    )


def _mapping(value: object, *, location: str) -> Mapping[str, object]:
    if not isinstance(value, dict) or any(not isinstance(key, str) for key in value):
        raise DPOArtifactError(f"{location} must be an object")
    return cast(Mapping[str, object], value)


def _text(raw: Mapping[str, object], key: str, *, location: str) -> str:
    value = raw.get(key)
    if not isinstance(value, str) or not value.strip():
        raise DPOArtifactError(f"{location}.{key} must be non-empty text")
    return value


def _integer(raw: Mapping[str, object], key: str, *, location: str) -> int:
    value = raw.get(key)
    if isinstance(value, bool) or not isinstance(value, int):
        raise DPOArtifactError(f"{location}.{key} must be an integer")
    return value


def _float(raw: Mapping[str, object], key: str, *, location: str) -> float:
    value = raw.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise DPOArtifactError(f"{location}.{key} must be numeric")
    result = float(value)
    if not isfinite(result):
        raise DPOArtifactError(f"{location}.{key} must be finite")
    return result


def _boolean(raw: Mapping[str, object], key: str, *, location: str) -> bool:
    value = raw.get(key)
    if not isinstance(value, bool):
        raise DPOArtifactError(f"{location}.{key} must be boolean")
    return value


def _token_ids(
    raw: Mapping[str, object], key: str, *, location: str
) -> tuple[int, ...]:
    value = raw.get(key)
    if not isinstance(value, (list, tuple)) or any(
        isinstance(item, bool) or not isinstance(item, int) for item in value
    ):
        raise DPOArtifactError(f"{location}.{key} must be integer token IDs")
    return tuple(cast(Sequence[int], value))


def _processor_token_ids(
    processor: Any, text: str, *, location: str
) -> tuple[int, ...]:
    result = processor(text=text)
    if not isinstance(result, Mapping) or "input_ids" not in result:
        raise DPOArtifactError(f"{location} processor output lacks input_ids")
    values = result["input_ids"]
    if not isinstance(values, (list, tuple)) or len(values) != 1:
        raise DPOArtifactError(f"{location} processor input_ids must be one batch")
    first = values[0]
    if hasattr(first, "tolist"):
        first = first.tolist()
    if not isinstance(first, (list, tuple)) or any(
        isinstance(item, bool) or not isinstance(item, int) for item in first
    ):
        raise DPOArtifactError(f"{location} processor input_ids are invalid")
    return tuple(cast(Sequence[int], first))


def _require_digest(value: str, *, field_name: str) -> None:
    if len(value) != 64 or any(
        character not in "0123456789abcdef" for character in value
    ):
        raise ValueError(f"{field_name} must be a lowercase SHA-256 digest")
