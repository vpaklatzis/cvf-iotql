"""Disposable train-only preference-gradient diagnostics for Issue 015G."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from math import isfinite
from pathlib import Path
from typing import Any

from cvf_iotql.models import chat_template_sha256, tokenizer_vocabulary_size
from cvf_iotql.training.contextual_dpo_config import (
    ContextualDPOTrainingConfig,
    load_contextual_dpo_training_config,
)
from cvf_iotql.training.contextual_preference_datasets import (
    build_contextual_preference_dataset,
    render_contextual_preference_dataset,
)
from cvf_iotql.training.dpo import (
    create_dpo_trainer,
    precompute_fixed_reference_logps,
)
from cvf_iotql.training.dpo_artifacts import (
    audit_tokenized_preference_rows,
    require_prepared_tokens_match,
    require_truncation_audit,
    tokenize_rendered_preference_rows,
    truncation_audit_payload,
)
from cvf_iotql.training.dpo_runtime import (
    PolicyPreferenceMargin,
    adapter_tensor_sha256,
    inspect_fixed_reference_adapters,
    load_and_prepare_dpo_gemma4,
    measure_policy_preference_margins,
    synchronize_reference_adapter_storage,
)
from cvf_iotql.training.frozen import validate_frozen_sft_checkpoint_artifacts
from cvf_iotql.training.manifests import (
    RepositoryIdentity,
    WrittenRecord,
    collect_repository_identity,
    hash_directory,
    safe_run_directory,
    utc_now_text,
    write_canonical_record,
)
from cvf_iotql.training.preference_datasets import (
    rendered_preference_pairs_for_framework,
)
from cvf_iotql.training.runtime import (
    FrameworkStack,
    load_framework_stack,
    reset_cuda_memory,
    runtime_environment,
    set_reproducible_seed,
)


class PreferenceSanityError(ValueError):
    """Raised when a disposable preference diagnostic is incomplete or unsafe."""


@dataclass(frozen=True, slots=True)
class PreferenceSanitySpec:
    """One immutable train-row selection and bounded optimizer schedule."""

    diagnostic_id: str
    purpose: str
    selected_record_ids: tuple[str, ...]
    max_steps: int
    require_each_margin_increase: bool

    def __post_init__(self) -> None:
        if not self.diagnostic_id or not self.purpose:
            raise ValueError("diagnostic identity and purpose must be non-empty")
        if not self.selected_record_ids or len(self.selected_record_ids) != len(
            set(self.selected_record_ids)
        ):
            raise ValueError("diagnostic record IDs must be non-empty and unique")
        if self.max_steps <= 0:
            raise ValueError("diagnostic max_steps must be positive")
        if not self.require_each_margin_increase:
            raise ValueError("preference sanity must fail on any reversed margin")


@dataclass(frozen=True, slots=True)
class PreferenceSanityConfig:
    """Strict engineering-only preference-diagnostic configuration."""

    schema_version: int
    artifact_kind: str
    contextual_config_path: Path
    expected_contextual_config_sha256: str
    output_root: Path
    seed: int
    reload_absolute_tolerance: float
    profiles: tuple[PreferenceSanitySpec, ...]
    config_sha256: str

    def __post_init__(self) -> None:
        if (
            self.schema_version != 1
            or self.artifact_kind != "preference_gradient_diagnostic_config"
        ):
            raise ValueError("unsupported preference sanity configuration")
        for path in (self.contextual_config_path, self.output_root):
            if path.is_absolute() or ".." in path.parts:
                raise ValueError("preference sanity paths must be repository-relative")
        for value in (
            self.expected_contextual_config_sha256,
            self.config_sha256,
        ):
            _require_digest(value)
        if self.seed <= 0:
            raise ValueError("preference sanity seed must be positive")
        if (
            not isfinite(self.reload_absolute_tolerance)
            or self.reload_absolute_tolerance <= 0
        ):
            raise ValueError("reload tolerance must be finite and positive")
        if not self.profiles:
            raise ValueError("preference sanity config requires profiles")
        profile_ids = tuple(item.diagnostic_id for item in self.profiles)
        if len(profile_ids) != len(set(profile_ids)):
            raise ValueError("preference sanity profile IDs must be unique")


@dataclass(frozen=True, slots=True)
class PreferenceSanityOutcome:
    """Written immutable result for one attempted diagnostic."""

    status: str
    run_id: str
    record: WrittenRecord
    adapter_path: Path | None
    adapter_sha256: str | None


def load_preference_sanity_config(path: Path) -> PreferenceSanityConfig:
    """Load and strictly validate one canonical JSON diagnostic configuration."""
    try:
        data = path.read_bytes()
        raw = json.loads(data)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise PreferenceSanityError(
            f"cannot load preference sanity config: {error}"
        ) from error
    if not isinstance(raw, dict):
        raise PreferenceSanityError("preference sanity config must be an object")
    expected_keys = {
        "schema_version",
        "artifact_kind",
        "contextual_config_path",
        "expected_contextual_config_sha256",
        "output_root",
        "seed",
        "reload_absolute_tolerance",
        "profiles",
    }
    if set(raw) != expected_keys:
        raise PreferenceSanityError("preference sanity config keys differ")
    profiles_raw = raw["profiles"]
    if not isinstance(profiles_raw, list):
        raise PreferenceSanityError("preference sanity profiles must be a list")
    profiles: list[PreferenceSanitySpec] = []
    for index, item in enumerate(profiles_raw):
        if not isinstance(item, dict) or set(item) != {
            "diagnostic_id",
            "purpose",
            "selected_record_ids",
            "max_steps",
            "require_each_margin_increase",
        }:
            raise PreferenceSanityError(
                f"preference sanity profile keys differ at index {index}"
            )
        record_ids = item["selected_record_ids"]
        if not isinstance(record_ids, list) or any(
            not isinstance(value, str) for value in record_ids
        ):
            raise PreferenceSanityError("selected_record_ids must be strings")
        profiles.append(
            PreferenceSanitySpec(
                diagnostic_id=_text(item, "diagnostic_id"),
                purpose=_text(item, "purpose"),
                selected_record_ids=tuple(record_ids),
                max_steps=_integer(item, "max_steps"),
                require_each_margin_increase=_boolean(
                    item, "require_each_margin_increase"
                ),
            )
        )
    canonical = _canonical_json_bytes(raw)
    return PreferenceSanityConfig(
        schema_version=_integer(raw, "schema_version"),
        artifact_kind=_text(raw, "artifact_kind"),
        contextual_config_path=Path(_text(raw, "contextual_config_path")),
        expected_contextual_config_sha256=_text(
            raw, "expected_contextual_config_sha256"
        ),
        output_root=Path(_text(raw, "output_root")),
        seed=_integer(raw, "seed"),
        reload_absolute_tolerance=_number(raw, "reload_absolute_tolerance"),
        profiles=tuple(profiles),
        config_sha256=hashlib.sha256(canonical).hexdigest(),
    )


def run_preference_sanity_diagnostic(
    config: PreferenceSanityConfig,
    *,
    diagnostic_id: str,
    run_id: str,
    stack: FrameworkStack | None = None,
) -> PreferenceSanityOutcome:
    """Run one disposable diagnostic from the corrected common SFT upstream."""
    repository = collect_repository_identity(require_clean=True)
    profile = _profile(config, diagnostic_id)
    contextual = load_contextual_dpo_training_config(config.contextual_config_path)
    if contextual.config_sha256 != config.expected_contextual_config_sha256:
        raise PreferenceSanityError("contextual config hash differs from gate binding")
    ordinary = contextual.ordinary_dpo_config
    if config.seed != ordinary.seed:
        raise PreferenceSanityError("diagnostic seed differs from corrected SFT branch")
    run_directory = safe_run_directory(config.output_root, run_id)
    created_at = utc_now_text()
    status = "failed"
    stage = "dataset"
    failure: dict[str, str] | None = None
    adapter_path: Path | None = None
    adapter_hash: str | None = None
    payload_values: dict[str, object] = {}
    active_stack = stack
    try:
        dataset = build_contextual_preference_dataset(contextual)
        selected_pairs = _select_pairs(dataset.pairs, profile.selected_record_ids)
        stage = "frozen_sft_artifacts"
        validate_frozen_sft_checkpoint_artifacts(ordinary.frozen_sft_checkpoint)
        stage = "dependencies"
        active_stack = active_stack or load_framework_stack()
        environment = runtime_environment(active_stack)
        set_reproducible_seed(active_stack, config.seed)
        reset_cuda_memory(active_stack)
        stage = "model_load"
        prepared = load_and_prepare_dpo_gemma4(ordinary, stack=active_stack)
        processor = prepared.components.processor
        vocabulary_before = tokenizer_vocabulary_size(processor)
        stage = "render_and_token_audit"
        rendered = render_contextual_preference_dataset(
            dataset,
            processor=processor,
            expected_framework_dataset_sha256=(
                contextual.expected_framework_dataset_sha256
            ),
        )
        all_framework_rows = rendered_preference_pairs_for_framework(rendered)
        framework_by_id = {str(item["record_id"]): item for item in all_framework_rows}
        framework_rows = [
            framework_by_id[record_id] for record_id in profile.selected_record_ids
        ]
        audited_rows, prefix_violations = tokenize_rendered_preference_rows(
            framework_rows,
            processor=processor,
        )
        audit = audit_tokenized_preference_rows(
            audited_rows,
            expected_record_ids=profile.selected_record_ids,
            max_length=ordinary.max_length,
            additional_violations=prefix_violations,
        )
        truncation = write_canonical_record(
            run_directory / "truncation-audit.json",
            truncation_audit_payload(audit),
        )
        require_truncation_audit(audit)
        stage = "trainer_setup"
        memory_dataset = active_stack.datasets.Dataset.from_list(framework_rows)
        materialized_path = run_directory / "trainer" / "input-dataset"
        memory_dataset.save_to_disk(str(materialized_path))
        framework_dataset = active_stack.datasets.load_from_disk(str(materialized_path))
        trainer = create_dpo_trainer(
            stack=active_stack,
            model=prepared.model,
            processor=processor,
            dataset=framework_dataset,
            config=ordinary,
            max_steps=profile.max_steps,
            trainer_output_directory=run_directory / "trainer",
        )
        require_prepared_tokens_match(
            trainer.train_dataset,
            expected_rows=audited_rows,
        )
        stage = "fixed_reference"
        synchronize_reference_adapter_storage(
            prepared.model,
            train_adapter_name=ordinary.train_adapter_name,
            reference_adapter_name=ordinary.reference_adapter_name,
            torch=active_stack.torch,
        )
        reference = inspect_fixed_reference_adapters(
            prepared.model,
            train_adapter_name=ordinary.train_adapter_name,
            reference_adapter_name=ordinary.reference_adapter_name,
            torch=active_stack.torch,
        )
        reference_before = reference.reference_tensor_sha256
        trainer.train_dataset = precompute_fixed_reference_logps(
            trainer,
            batch_size=ordinary.per_device_train_batch_size,
        )
        require_prepared_tokens_match(
            trainer.train_dataset,
            expected_rows=audited_rows,
        )
        stage = "margin_before"
        margins_before = measure_policy_preference_margins(
            trainer, trainer.train_dataset
        )
        stage = "optimization"
        train_result = trainer.train()
        optimizer_steps = int(trainer.state.global_step)
        if optimizer_steps != profile.max_steps:
            raise PreferenceSanityError("optimizer step count differs from profile")
        training_loss = getattr(train_result, "training_loss", None)
        if training_loss is None or not isfinite(float(training_loss)):
            raise PreferenceSanityError("diagnostic training loss is not finite")
        stage = "margin_after"
        margins_after = measure_policy_preference_margins(
            trainer, trainer.train_dataset
        )
        reference_after = adapter_tensor_sha256(
            prepared.model,
            adapter_name=ordinary.reference_adapter_name,
            torch=active_stack.torch,
        )
        if reference_after != reference_before:
            raise PreferenceSanityError("fixed reference changed during diagnostic")
        stage = "adapter_save"
        adapter_path = run_directory / "adapter"
        prepared.model.save_pretrained(
            str(adapter_path),
            safe_serialization=True,
            selected_adapters=[ordinary.train_adapter_name],
        )
        adapter_hash = hash_directory(adapter_path)
        stage = "adapter_reload"
        reload_adapter_name = "gate_reload"
        prepared.model.load_adapter(
            str(adapter_path),
            adapter_name=reload_adapter_name,
            is_trainable=False,
            autocast_adapter_dtype=False,
        )
        prepared.model.set_adapter(reload_adapter_name, inference_mode=True)
        margins_reloaded = measure_policy_preference_margins(
            trainer, trainer.train_dataset
        )
        stage = "margin_gate"
        margin_checks = _margin_checks(
            margins_before,
            margins_after,
            margins_reloaded,
            reload_absolute_tolerance=config.reload_absolute_tolerance,
        )
        payload_values = {
            "environment": _json_compatible(asdict(environment)),
            "chat_template_sha256": chat_template_sha256(processor),
            "selected_rows": [_pair_provenance(pair) for pair in selected_pairs],
            "framework_rows_sha256": _rows_sha256(framework_rows),
            "truncation_audit": {
                "path": truncation.path.as_posix(),
                "sha256": truncation.sha256,
            },
            "optimizer_steps": optimizer_steps,
            "training_loss": float(training_loss),
            "reference_adapter_sha256_before": reference_before,
            "reference_adapter_sha256_after": reference_after,
            "fixed_reference_unchanged": True,
            "margins_before": _margin_payload(margins_before),
            "margins_after": _margin_payload(margins_after),
            "margins_after_checkpoint_reload": _margin_payload(margins_reloaded),
            "margin_checks": margin_checks,
        }
        if profile.require_each_margin_increase and not all(
            bool(item["moved_in_intended_direction"]) for item in margin_checks
        ):
            raise PreferenceSanityError(
                "one or more chosen-minus-rejected margins moved in the wrong direction"
            )
        if not all(bool(item["reload_within_tolerance"]) for item in margin_checks):
            raise PreferenceSanityError("reloaded policy margins changed")
        if tokenizer_vocabulary_size(processor) != vocabulary_before:
            raise PreferenceSanityError("tokenizer vocabulary changed")
        status = "completed"
    except Exception as error:
        failure = {
            "stage": stage,
            "error_type": type(error).__name__,
            "message": str(error),
        }
    record = write_canonical_record(
        run_directory / "diagnostic.json",
        _diagnostic_payload(
            config=config,
            profile=profile,
            run_id=run_id,
            created_at=created_at,
            completed_at=utc_now_text(),
            status=status,
            repository=repository,
            contextual=contextual,
            adapter_path=adapter_path,
            adapter_hash=adapter_hash,
            payload_values=payload_values,
            failure=failure,
        ),
    )
    return PreferenceSanityOutcome(
        status=status,
        run_id=run_id,
        record=record,
        adapter_path=adapter_path,
        adapter_sha256=adapter_hash,
    )


def _diagnostic_payload(
    *,
    config: PreferenceSanityConfig,
    profile: PreferenceSanitySpec,
    run_id: str,
    created_at: str,
    completed_at: str,
    status: str,
    repository: RepositoryIdentity,
    contextual: ContextualDPOTrainingConfig,
    adapter_path: Path | None,
    adapter_hash: str | None,
    payload_values: Mapping[str, object],
    failure: Mapping[str, str] | None,
) -> dict[str, object]:
    ordinary = contextual.ordinary_dpo_config
    return {
        "schema_version": 1,
        "artifact_kind": "preference_gradient_diagnostic",
        "run_id": run_id,
        "diagnostic_id": profile.diagnostic_id,
        "purpose": profile.purpose,
        "created_at_utc": created_at,
        "completed_at_utc": completed_at,
        "status": status,
        "failure": failure,
        "configuration": {
            "config_sha256": config.config_sha256,
            "contextual_config_path": config.contextual_config_path.as_posix(),
            "contextual_config_sha256": contextual.config_sha256,
            "ordinary_dpo_config_sha256": ordinary.config_sha256,
            "seed": config.seed,
            "max_steps": profile.max_steps,
            "selected_record_ids": list(profile.selected_record_ids),
            "reload_absolute_tolerance": config.reload_absolute_tolerance,
            "require_each_margin_increase": profile.require_each_margin_increase,
        },
        "repository": asdict(repository),
        "model": {
            "model_id": ordinary.model.descriptor.model_id,
            "model_revision": ordinary.model.descriptor.model_revision,
            "tokenizer_id": ordinary.model.descriptor.tokenizer_id,
            "tokenizer_revision": ordinary.model.descriptor.tokenizer_revision,
            "model_config_sha256": ordinary.model.config_sha256,
        },
        "upstream": {
            "checkpoint_id": ordinary.frozen_sft_checkpoint.checkpoint_id,
            "adapter_sha256": ordinary.expected_sft_adapter_sha256,
            "clean_common_upstream": True,
            "pre_remediation_adapter_used": False,
            "remediation_contextual_adapter_used": False,
        },
        "data_custody": {
            "train_artifact_path": (
                None
                if contextual.train_artifact_path is None
                else contextual.train_artifact_path.as_posix()
            ),
            "train_artifact_sha256": contextual.expected_train_artifact_sha256,
            "train_records_sha256": contextual.expected_train_records_sha256,
            "split": "train",
            "validation_artifact_loaded": False,
            "final_test_artifact_loaded": False,
            "runtime_native_evidence_loaded": False,
            "rag_index_loaded": False,
            "hidden_labels_available_to_model": False,
        },
        "adapter": {
            "path": None if adapter_path is None else adapter_path.as_posix(),
            "sha256": adapter_hash,
            "saved": adapter_hash is not None,
            "reloaded_for_margin_check": (
                "margins_after_checkpoint_reload" in payload_values
            ),
        },
        **dict(payload_values),
        "classification": {
            "engineering_only": True,
            "scientific_comparison_eligible": False,
            "warm_start_eligible": False,
            "checkpoint_selection_eligible": False,
            "research_result": False,
            "performance_benchmark": False,
            "disposable_checkpoint": True,
        },
    }


def _select_pairs(pairs: Sequence[Any], record_ids: Sequence[str]) -> tuple[Any, ...]:
    by_id = {pair.record_id: pair for pair in pairs}
    missing = [record_id for record_id in record_ids if record_id not in by_id]
    if missing:
        raise PreferenceSanityError(f"diagnostic record IDs are absent: {missing}")
    return tuple(by_id[record_id] for record_id in record_ids)


def _profile(
    config: PreferenceSanityConfig, diagnostic_id: str
) -> PreferenceSanitySpec:
    matches = [item for item in config.profiles if item.diagnostic_id == diagnostic_id]
    if len(matches) != 1:
        raise PreferenceSanityError("diagnostic ID is not configured exactly once")
    return matches[0]


def _margin_checks(
    before: Sequence[PolicyPreferenceMargin],
    after: Sequence[PolicyPreferenceMargin],
    reloaded: Sequence[PolicyPreferenceMargin],
    *,
    reload_absolute_tolerance: float,
) -> list[dict[str, object]]:
    if not (len(before) == len(after) == len(reloaded)):
        raise PreferenceSanityError("margin snapshots have different lengths")
    result: list[dict[str, object]] = []
    for first, second, third in zip(before, after, reloaded, strict=True):
        if len({first.record_id, second.record_id, third.record_id}) != 1:
            raise PreferenceSanityError("margin snapshot record order changed")
        delta = second.chosen_minus_rejected_margin - first.chosen_minus_rejected_margin
        reload_delta = (
            third.chosen_minus_rejected_margin - second.chosen_minus_rejected_margin
        )
        result.append(
            {
                "record_id": first.record_id,
                "margin_delta_after_optimization": delta,
                "moved_in_intended_direction": delta > 0.0,
                "reload_margin_delta": reload_delta,
                "reload_within_tolerance": (
                    abs(reload_delta) <= reload_absolute_tolerance
                ),
            }
        )
    return result


def _margin_payload(
    values: Sequence[PolicyPreferenceMargin],
) -> list[dict[str, object]]:
    return [asdict(item) for item in values]


def _pair_provenance(pair: Any) -> dict[str, object]:
    return {
        "record_id": pair.record_id,
        "source_feedback_episode_id": pair.source_feedback_episode_id,
        "source_feedback_episode_sha256": pair.source_feedback_episode_sha256,
        "source_scenario_family": pair.source_scenario_family,
        "pair_type": pair.pair_type.value,
        "context_role": pair.context_role.value,
        "context_case_id": pair.context_case_id,
        "context_sha256": pair.context_sha256,
        "mutation_code": pair.mutation_code,
        "split": "train",
    }


def _rows_sha256(rows: Sequence[Mapping[str, object]]) -> str:
    return hashlib.sha256(_canonical_json_bytes(list(rows))).hexdigest()


def _canonical_json_bytes(value: object) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


def _json_compatible(value: object) -> object:
    """Normalize dataclass tuples to the exact form returned by JSON reload."""
    return json.loads(_canonical_json_bytes(value))


def _text(mapping: Mapping[str, object], key: str) -> str:
    value = mapping.get(key)
    if not isinstance(value, str) or not value:
        raise PreferenceSanityError(f"{key} must be non-empty text")
    return value


def _integer(mapping: Mapping[str, object], key: str) -> int:
    value = mapping.get(key)
    if not isinstance(value, int) or isinstance(value, bool):
        raise PreferenceSanityError(f"{key} must be an integer")
    return value


def _number(mapping: Mapping[str, object], key: str) -> float:
    value = mapping.get(key)
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise PreferenceSanityError(f"{key} must be numeric")
    return float(value)


def _boolean(mapping: Mapping[str, object], key: str) -> bool:
    value = mapping.get(key)
    if not isinstance(value, bool):
        raise PreferenceSanityError(f"{key} must be boolean")
    return value


def _require_digest(value: str) -> None:
    if len(value) != 64 or any(
        character not in "0123456789abcdef" for character in value
    ):
        raise ValueError("expected a lowercase SHA-256 digest")
