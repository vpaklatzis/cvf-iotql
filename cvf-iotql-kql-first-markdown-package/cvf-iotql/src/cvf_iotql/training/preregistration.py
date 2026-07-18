"""Fail-closed validation for the pre-open scientific protocol candidate."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from cvf_iotql.baselines.config import load_baseline_config
from cvf_iotql.baselines.reranking import load_candidate_reranking_policy
from cvf_iotql.training.review_approvals import (
    PROJECTION_APPROVAL_PATH,
    PROMPT_APPROVAL_PATH,
    approval_record_payload_sha256,
    validate_issue_015_human_review_approvals,
)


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
    if schema_version not in {1, 2, 3}:
        raise PreregistrationError("unsupported preregistration schema")
    if raw.get("status") != "preregistration_candidate":
        raise PreregistrationError("protocol is not a preregistration candidate")
    if raw.get("scientific_run_authorized") is not False:
        raise PreregistrationError("pending candidate cannot authorize science")
    if raw.get("final_test_opened") is not False:
        raise PreregistrationError("final test was marked opened")
    blockers = _strings(raw.get("authorization_blockers"), label="blockers")
    feedback = _object(raw.get("feedback_separation"), label="feedback_separation")
    if not blockers:
        raise PreregistrationError(
            "pending candidate requires an authorization blocker"
        )
    if schema_version < 3:
        if (
            feedback.get("operational_projection_human_approved") is not False
            or feedback.get("operational_projection_approval_record") is not None
        ):
            raise PreregistrationError("pending human projection gate is inconsistent")
        if schema_version == 2 and (
            feedback.get("projection_review_human_approved") is not False
            or feedback.get("projection_review_approval_record") is not None
            or feedback.get("prompt_rendering_human_approved") is not False
            or feedback.get("prompt_rendering_approval_record") is not None
        ):
            raise PreregistrationError("successor human review gates are inconsistent")
    else:
        _validate_successor_approvals(feedback, blockers=blockers)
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
    if schema_version >= 2:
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
    expected_generation_budget = (
        (4, 0, 0, 768) if schema_version == 3 else (1, 0, 0, 768)
    )
    if (
        generation.get("candidate_count"),
        generation.get("provider_retry_count"),
        generation.get("syntax_repair_attempts"),
        generation.get("max_output_tokens"),
    ) != expected_generation_budget:
        raise PreregistrationError("generation budget differs from frozen policy")
    if schema_version == 3:
        _validate_issue_016_protocol(raw, generation=generation)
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
    if schema_version >= 2:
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


def _validate_successor_approvals(
    feedback: dict[str, object],
    *,
    blockers: tuple[str, ...],
) -> None:
    expected_blocker = (
        "Human approval of the exact post-Issue-016 preregistration candidate "
        "SHA-256 has not been recorded.",
    )
    if blockers != expected_blocker:
        raise PreregistrationError("post-Issue-016 authorization blocker differs")
    if (
        feedback.get("operational_projection_human_approved") is not True
        or feedback.get("projection_review_human_approved") is not True
        or feedback.get("prompt_rendering_human_approved") is not True
    ):
        raise PreregistrationError("Issue 015 successor approvals are not recorded")
    projection_path = Path(_text(feedback, "projection_review_approval_record"))
    prompt_path = Path(_text(feedback, "prompt_rendering_approval_record"))
    if (
        projection_path != PROJECTION_APPROVAL_PATH
        or Path(_text(feedback, "operational_projection_approval_record"))
        != PROJECTION_APPROVAL_PATH
        or prompt_path != PROMPT_APPROVAL_PATH
    ):
        raise PreregistrationError("Issue 015 approval path differs")
    projection_file_sha256 = _digest(feedback, "projection_review_approval_file_sha256")
    prompt_file_sha256 = _digest(feedback, "prompt_rendering_approval_file_sha256")
    _verify_hash(projection_path, projection_file_sha256)
    _verify_hash(prompt_path, prompt_file_sha256)
    projection_record = _object(
        json.loads(_read(projection_path)), label="projection approval"
    )
    prompt_record = _object(json.loads(_read(prompt_path)), label="prompt approval")
    if approval_record_payload_sha256(projection_record) != _digest(
        feedback, "projection_review_approval_payload_sha256"
    ) or approval_record_payload_sha256(prompt_record) != _digest(
        feedback, "prompt_rendering_approval_payload_sha256"
    ):
        raise PreregistrationError("Issue 015 approval payload hash differs")
    approvals = validate_issue_015_human_review_approvals(
        projection_approval_path=projection_path,
        prompt_approval_path=prompt_path,
    )
    if (
        approvals.projection_approval_file_sha256 != projection_file_sha256
        or approvals.prompt_approval_file_sha256 != prompt_file_sha256
        or approvals.scientific_training_authorized
        or approvals.final_test_access_authorized
        or approvals.protected_split_artifacts_opened
    ):
        raise PreregistrationError("Issue 015 approval custody differs")


def _validate_issue_016_protocol(
    raw: dict[str, object],
    *,
    generation: dict[str, object],
) -> None:
    generation_config = load_baseline_config(Path(_text(generation, "config_path")))
    if (
        generation_config.config_sha256 != _digest(generation, "config_semantic_sha256")
        or generation_config.policy_id != "pilot-candidate-rerank-generation-v1"
        or generation_config.candidate_count != 4
        or generation_config.generation_seed != 16001
        or generation_config.temperature != 0.2
        or generation_config.top_p != 0.95
        or generation_config.do_sample is not True
        or generation_config.selection_policy_id != "validity-first-label-blind-v1"
        or generation.get("candidate_seeds") != [16001, 16002, 16003, 16004]
    ):
        raise PreregistrationError("Issue 016 generation policy differs")

    selection = _object(raw.get("candidate_selection"), label="candidate_selection")
    primary = _object(selection.get("primary"), label="candidate_selection.primary")
    behavior = _object(
        selection.get("behavior_aware_development"),
        label="candidate_selection.behavior_aware_development",
    )
    execution = _object(
        selection.get("execution"), label="candidate_selection.execution"
    )
    primary_path = Path(_text(primary, "config_path"))
    behavior_path = Path(_text(behavior, "config_path"))
    _verify_hash(primary_path, _digest(primary, "config_file_sha256"))
    _verify_hash(behavior_path, _digest(behavior, "config_file_sha256"))
    primary_policy = load_candidate_reranking_policy(primary_path)
    behavior_policy = load_candidate_reranking_policy(behavior_path)
    if (
        primary_policy.config_sha256 != _digest(primary, "config_semantic_sha256")
        or primary.get("mode") != "label_blind"
        or primary.get("policy_id") != primary_policy.policy_id
        or primary.get("candidate_count") != 4
        or primary.get("selection_order") != list(primary_policy.selection_order)
        or primary.get("final_test_selector") is not True
        or primary.get("behavior_evidence_used") is not False
        or primary.get("final_test_labels_used") is not False
        or primary.get("native_result_rows_available_to_selector") is not False
    ):
        raise PreregistrationError("label-blind candidate selector differs")
    if (
        behavior_policy.config_sha256 != _digest(behavior, "config_semantic_sha256")
        or behavior.get("mode") != "behavior_aware_development"
        or behavior.get("policy_id") != behavior_policy.policy_id
        or behavior.get("candidate_count") != 4
        or behavior.get("selection_order") != list(behavior_policy.selection_order)
        or behavior.get("allowed_source_splits") != ["train", "validation"]
        or behavior.get("final_test_eligible") is not False
        or behavior.get("final_test_labels_allowed") is not False
    ):
        raise PreregistrationError("development candidate selector differs")
    if (
        execution.get("execute_every_parsed_non_abstaining_candidate") is not True
        or execution.get("raw_output_recorded_before_parse_and_execution") is not True
        or execution.get("candidate_failures_retained") is not True
        or execution.get("execution_timeout_seconds") != 30.0
        or execution.get("invalid_or_non_executable_behavioral_credit") != 0
        or execution.get("native_rows_returned_to_model_or_selector") is not False
        or execution.get("performance_benchmark") is not False
    ):
        raise PreregistrationError("candidate execution custody differs")

    implementation = _object(
        raw.get("issue_016_engineering_gate"), label="issue_016_engineering_gate"
    )
    if (
        implementation.get("engineering_only") is not True
        or implementation.get("scientific_training_performed") is not False
        or implementation.get("scientific_model_generation_performed") is not False
        or implementation.get("final_test_artifact_opened") is not False
        or implementation.get("candidate_selection_record_schema_version") != 1
    ):
        raise PreregistrationError("Issue 016 engineering disposition differs")
    source_files = _object(
        implementation.get("source_file_sha256"),
        label="issue_016_engineering_gate.source_file_sha256",
    )
    required_sources = {
        "src/cvf_iotql/baselines/config.py",
        "src/cvf_iotql/baselines/evaluator.py",
        "src/cvf_iotql/baselines/reranking.py",
        "src/cvf_iotql/baselines/runner.py",
        "src/cvf_iotql/training/preregistration.py",
    }
    if set(source_files) != required_sources:
        raise PreregistrationError("Issue 016 source-file binding differs")
    for source_path, source_sha256 in source_files.items():
        if not isinstance(source_sha256, str):
            raise PreregistrationError("Issue 016 source hash must be text")
        _verify_hash(Path(source_path), source_sha256)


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
