"""Fail-closed validation for the pre-open scientific protocol candidate."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import cast


class PreregistrationError(ValueError):
    """Raised when the scientific protocol candidate is incomplete or unsafe."""


@dataclass(frozen=True, slots=True)
class PreregistrationValidation:
    """Validation result that explicitly records protected artifacts not opened."""

    protocol_id: str
    protocol_version: int
    file_sha256: str
    status: str
    scientific_run_authorized: bool
    authorization_blockers: tuple[str, ...]
    final_test_opened: bool
    protected_artifacts_opened_by_validator: tuple[str, ...]


def validate_preregistration_candidate(path: Path) -> PreregistrationValidation:
    """Validate frozen fields while never opening validation or final-test files."""
    data = _read(path)
    raw = _object(json.loads(data), label="protocol")
    schema_version = raw.get("schema_version")
    if schema_version not in {1, 2}:
        raise PreregistrationError("unsupported preregistration schema")
    if raw.get("status") != "preregistration_candidate":
        raise PreregistrationError("protocol is not a preregistration candidate")
    if raw.get("scientific_run_authorized") is not False:
        raise PreregistrationError("pending candidate cannot authorize science")
    if raw.get("final_test_opened") is not False:
        raise PreregistrationError("final test was marked opened")
    blockers = _strings(raw.get("authorization_blockers"), label="blockers")
    feedback = _object(raw.get("feedback_separation"), label="feedback_separation")
    if (
        feedback.get("operational_projection_human_approved") is not False
        or feedback.get("operational_projection_approval_record") is not None
        or not blockers
    ):
        raise PreregistrationError("pending human projection gate is inconsistent")
    if schema_version == 2 and (
        feedback.get("projection_review_human_approved") is not False
        or feedback.get("projection_review_approval_record") is not None
        or feedback.get("prompt_rendering_human_approved") is not False
        or feedback.get("prompt_rendering_approval_record") is not None
    ):
        raise PreregistrationError("successor human review gates are inconsistent")
    _verify_hash(
        Path(_text(feedback, "operational_projection_path")),
        _digest(feedback, "operational_projection_file_sha256"),
    )
    _verify_hash(
        Path(_text(feedback, "evaluator_contract_path")),
        _digest(feedback, "evaluator_contract_file_sha256"),
    )
    _verify_hash(
        Path(_text(feedback, "review_packet_path")),
        _digest(feedback, "review_packet_file_sha256"),
    )
    if schema_version == 2:
        _verify_hash(
            Path(_text(feedback, "projection_review_path")),
            _digest(feedback, "projection_review_file_sha256"),
        )
    split = _object(raw.get("split_custody"), label="split_custody")
    train = _object(split.get("train"), label="split_custody.train")
    validation = _object(split.get("validation"), label="split_custody.validation")
    test = _object(split.get("test"), label="split_custody.test")
    _verify_hash(Path(_text(train, "path")), _digest(train, "file_sha256"))
    if (
        validation.get("gradient_input") is not False
        or validation.get("rag_input") is not False
        or test.get("opened_while_preparing_protocol") is not False
        or test.get("training_input") is not False
        or test.get("rag_input") is not False
        or test.get("checkpoint_selection_input") is not False
    ):
        raise PreregistrationError("protected split custody is unsafe")
    attestation = _object(
        json.loads(_read(Path(_text(validation, "hash_source")))),
        label="remediation attestation",
    )
    corrected = _object(attestation.get("corrected_inputs"), label="corrected_inputs")
    attested_validation = _object(
        corrected.get("validation_artifact"), label="validation_artifact"
    )
    attested_test = _object(corrected.get("test_artifact"), label="test_artifact")
    if validation.get("file_sha256") != attested_validation.get("file_sha256"):
        raise PreregistrationError("validation hash differs from custody attestation")
    if test.get("file_sha256") != attested_test.get("file_sha256"):
        raise PreregistrationError("test hash differs from custody attestation")
    model = _object(raw.get("model"), label="model")
    _verify_hash(
        Path(_text(model, "model_config_path")),
        _digest(model, "model_config_file_sha256"),
    )
    generation = _object(raw.get("generation"), label="generation")
    _verify_hash(
        Path(_text(generation, "config_path")),
        _digest(generation, "config_file_sha256"),
    )
    if (
        generation.get("candidate_count"),
        generation.get("provider_retry_count"),
        generation.get("syntax_repair_attempts"),
        generation.get("max_output_tokens"),
    ) != (1, 0, 0, 768):
        raise PreregistrationError("generation budget differs from frozen policy")
    evaluation = _object(raw.get("evaluation"), label="evaluation")
    _verify_hash(
        Path(_text(evaluation, "config_path")),
        _digest(evaluation, "config_file_sha256"),
    )
    if (
        evaluation.get("interval_semantics") != "half_open"
        or evaluation.get("invalid_or_non_executable_behavioral_credit") != 0
        or evaluation.get("composite_score_is_only_output") is not False
    ):
        raise PreregistrationError("evaluation validity policy differs")
    primary = _strings(evaluation.get("primary_metrics"), label="primary_metrics")
    if primary != ("correction_gain", "spillover_harm"):
        raise PreregistrationError("primary metrics differ")
    seeds = _object(raw.get("seeds"), label="seeds")
    if (
        len(_integers(seeds.get("sft_training_seeds"), label="sft seeds")) < 3
        or len(
            _integers(seeds.get("preference_training_seeds"), label="preference seeds")
        )
        < 3
    ):
        raise PreregistrationError("fewer than three training seeds are frozen")
    training = _object(raw.get("training"), label="training")
    ordinary = _object(training.get("ordinary_dpo"), label="ordinary_dpo")
    contextual = _object(training.get("contextual_dpo"), label="contextual_dpo")
    preservation = _object(
        training.get("contextual_dpo_plus_preservation"),
        label="contextual_dpo_plus_preservation",
    )
    if ordinary.get("explicit_preservation_examples_included") is not False:
        raise PreregistrationError("ordinary DPO includes preservation examples")
    if set(_strings(contextual.get("pair_types"), label="contextual pairs")) != {
        "applicable_correction",
        "non_applicable_preservation",
    }:
        raise PreregistrationError("contextual DPO pair types differ")
    if "malicious_case_preservation" not in _strings(
        preservation.get("pair_types"), label="preservation pairs"
    ):
        raise PreregistrationError("preservation branch lacks malicious cases")
    if schema_version == 2:
        prompt_contracts = _object(
            raw.get("prompt_contracts"), label="prompt_contracts"
        )
        if (
            prompt_contracts.get("policy_id") != "operational-prompt-contracts-v2"
            or prompt_contracts.get("feedback_free_transfer_excludes_analyst_feedback")
            is not True
            or prompt_contracts.get("prompt_contract_metadata_model_visible")
            is not False
        ):
            raise PreregistrationError("successor prompt contracts differ")
        _verify_hash(
            Path(_text(prompt_contracts, "framework_input_manifest_path")),
            _digest(prompt_contracts, "framework_input_manifest_file_sha256"),
        )
        _verify_hash(
            Path(_text(prompt_contracts, "principle_coverage_matrix_path")),
            _digest(prompt_contracts, "principle_coverage_matrix_file_sha256"),
        )
        scope = _strings(
            prompt_contracts.get("scientific_measurement_scope"),
            label="scientific measurement scope",
        )
        if scope != ("cross_principle_generalization",):
            raise PreregistrationError("successor measurement scope differs")
        expected_payload_hash = raw.get("protocol_payload_sha256")
        if not isinstance(expected_payload_hash, str):
            raise PreregistrationError("successor protocol payload hash is missing")
        payload_without_hash = dict(raw)
        del payload_without_hash["protocol_payload_sha256"]
        observed_payload_hash = hashlib.sha256(
            json.dumps(
                payload_without_hash,
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=False,
            ).encode("utf-8")
        ).hexdigest()
        if observed_payload_hash != expected_payload_hash:
            raise PreregistrationError("successor protocol payload hash differs")
    opening = _object(
        raw.get("final_test_opening_procedure"), label="final_test_opening_procedure"
    )
    if opening.get("required_approver_count") != 2:
        raise PreregistrationError("final-test opening lacks two-person review")
    return PreregistrationValidation(
        protocol_id=_text(raw, "protocol_id"),
        protocol_version=_integer(raw, "protocol_version"),
        file_sha256=hashlib.sha256(data).hexdigest(),
        status=cast(str, raw["status"]),
        scientific_run_authorized=False,
        authorization_blockers=blockers,
        final_test_opened=False,
        protected_artifacts_opened_by_validator=(),
    )


def _verify_hash(path: Path, expected: str) -> None:
    protected_parts = {"validation", "test"}
    if protected_parts.intersection(path.parts):
        raise PreregistrationError(
            f"validator refused to open protected artifact: {path}"
        )
    if hashlib.sha256(_read(path)).hexdigest() != expected:
        raise PreregistrationError(f"file hash differs: {path}")


def _read(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except OSError as error:
        raise PreregistrationError(f"cannot read {path}: {error}") from error


def _object(value: object, *, label: str) -> dict[str, object]:
    if not isinstance(value, dict) or any(not isinstance(key, str) for key in value):
        raise PreregistrationError(f"{label} must be an object")
    return cast(dict[str, object], value)


def _text(value: dict[str, object], key: str) -> str:
    item = value.get(key)
    if not isinstance(item, str) or not item:
        raise PreregistrationError(f"{key} must be non-empty text")
    return item


def _integer(value: dict[str, object], key: str) -> int:
    item = value.get(key)
    if not isinstance(item, int) or isinstance(item, bool):
        raise PreregistrationError(f"{key} must be an integer")
    return item


def _digest(value: dict[str, object], key: str) -> str:
    item = _text(value, key)
    if len(item) != 64 or any(
        character not in "0123456789abcdef" for character in item
    ):
        raise PreregistrationError(f"{key} must be a SHA-256 digest")
    return item


def _strings(value: object, *, label: str) -> tuple[str, ...]:
    if not isinstance(value, list) or any(
        not isinstance(item, str) or not item for item in value
    ):
        raise PreregistrationError(f"{label} must contain text")
    return tuple(cast(list[str], value))


def _integers(value: object, *, label: str) -> tuple[int, ...]:
    if not isinstance(value, list) or any(
        not isinstance(item, int) or isinstance(item, bool) for item in value
    ):
        raise PreregistrationError(f"{label} must contain integers")
    return tuple(cast(list[int], value))
