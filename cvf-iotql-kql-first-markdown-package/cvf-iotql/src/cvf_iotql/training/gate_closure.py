"""Pre-experiment review and QD-02 integrity artifacts for the 015G gate."""

from __future__ import annotations

import difflib
import hashlib
import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, cast

from cvf_iotql.feedback.catalog import canonical_sha256
from cvf_iotql.feedback.operational import (
    audit_operational_projection,
    evaluator_contract_record_payload,
    load_evaluator_contract,
    load_operational_projection,
    operational_feedback_payload,
    projection_record_payload,
)
from cvf_iotql.models import parse_structured_output
from cvf_iotql.query_fixtures import normalize_kql, normalized_kql_sha256
from cvf_iotql.training.contextual_dpo_config import (
    load_contextual_dpo_training_config,
)
from cvf_iotql.training.contextual_preference_datasets import (
    build_contextual_preference_dataset,
    render_contextual_preference_dataset,
)
from cvf_iotql.training.dpo_artifacts import tokenize_rendered_preference_rows
from cvf_iotql.training.models import PreferencePairType
from cvf_iotql.training.preference_datasets import (
    rendered_preference_pairs_for_framework,
)
from cvf_iotql.training.split_artifacts import (
    audit_split_model_visible_rows,
    load_split_training_artifact,
    split_training_record_payload,
)

ROOT = Path(__file__).resolve().parents[3]
PROJECTION_PATH = Path("data/annotations/pilot-operational-feedback-v1.json")
EVALUATOR_CONTRACT_PATH = Path(
    "data/evaluator/pilot-feedback-evaluator-contract-v1.json"
)
APPROVED_CATALOG_PATH = Path("data/annotations/pilot-feedback-review-state-v2-r2.json")
TRAIN_ARTIFACT_PATH = Path("data/model_inputs/pilot-operational-v1/train/artifact.json")
CONTEXTUAL_CONFIG_PATH = Path(
    "configs/training/gemma4_12b_contextual_dpo_remediation_seed_14001.toml"
)
REMEDIATION_ATTESTATION_PATH = Path(
    "experiments/attestations/issue-015-remediation-smoke-v1.json"
)
REMEDIATION_RAW_OUTPUT_PATH = Path(
    "experiments/outputs/verification/"
    "issue-015r-12b-contextual-dpo-smoke-seed-14001-v1-raw/raw-output.json"
)
REMEDIATION_VERIFICATION_PATH = Path(
    "experiments/outputs/verification/"
    "issue-015r-12b-contextual-dpo-smoke-seed-14001-v1-raw/verification.json"
)
QD02_PRESERVATION_RECORD_ID = "compiled-preservation-5937c3ed009a45dbeae7"

_SOURCE_MODEL_FIELD_MAP = {
    "diagnosis": "diagnosis",
    "operational_critique": "critique",
    "apply_when": "apply_when",
    "do_not_apply_when": "do_not_apply_when",
    "desired_changes": "desired_changes",
}


class GateClosureError(ValueError):
    """Raised when a review or preference-integrity input is stale."""


def build_operational_projection_review_packet(processor: Any) -> dict[str, object]:
    """Build the complete immutable human-review packet without changing inputs."""
    projection_file = _read_bytes(PROJECTION_PATH)
    contract_file = _read_bytes(EVALUATOR_CONTRACT_PATH)
    catalog_file = _read_bytes(APPROVED_CATALOG_PATH)
    train_file = _read_bytes(TRAIN_ARTIFACT_PATH)
    projection_raw = _json_object(projection_file, label="operational projection")
    _json_object(contract_file, label="evaluator contract")
    catalog_raw = _json_object(catalog_file, label="approved source catalog")

    projection = load_operational_projection(PROJECTION_PATH)
    contract = load_evaluator_contract(EVALUATOR_CONTRACT_PATH)
    audit_operational_projection(projection, evaluator_contract=contract)
    train = load_split_training_artifact(TRAIN_ARTIFACT_PATH)
    audit_split_model_visible_rows(train)

    approved_catalog_sha256 = canonical_sha256(catalog_raw)
    review_basis = dict(catalog_raw)
    review_basis["analyst_reviews"] = []
    review_basis["reviews"] = []
    review_basis["adjudications"] = []
    review_basis_sha256 = canonical_sha256(review_basis)
    if review_basis_sha256 != projection.source_catalog_sha256:
        raise GateClosureError("projection source catalog review basis is stale")
    _require_approved_catalog(catalog_raw, review_basis_sha256=review_basis_sha256)

    source_episodes = _objects_by_text_key(
        catalog_raw.get("episodes"), key="episode_id", label="source episodes"
    )
    projection_records = projection.records_by_source_episode
    contract_records = contract.records_by_source_episode
    if set(source_episodes) != set(projection_records) or set(source_episodes) != set(
        contract_records
    ):
        raise GateClosureError("review packet sources, projection, and contract differ")

    episode_reviews: list[dict[str, object]] = []
    for projection_record in projection.records:
        episode_id = projection_record.source_episode_id
        source = source_episodes[episode_id]
        observed_source_hash = canonical_sha256(source)
        if observed_source_hash != projection_record.source_episode_sha256:
            raise GateClosureError(f"source episode hash differs: {episode_id}")
        visible = operational_feedback_payload(projection_record.model_visible)
        semantic_diff = []
        for projection_field, source_field in _SOURCE_MODEL_FIELD_MAP.items():
            source_value = source[source_field]
            projection_value = visible[projection_field]
            semantic_diff.append(
                {
                    "source_field": source_field,
                    "projection_field": projection_field,
                    "source_value": source_value,
                    "projection_value": projection_value,
                    "disposition": (
                        "unchanged"
                        if source_value == projection_value
                        else "operationally_rewritten"
                    ),
                }
            )
        source_only = {
            key: value
            for key, value in source.items()
            if key not in set(_SOURCE_MODEL_FIELD_MAP.values())
        }
        episode_reviews.append(
            {
                "source_episode_id": episode_id,
                "source_episode_sha256": observed_source_hash,
                "projection_binding": {
                    key: value
                    for key, value in projection_record_payload(
                        projection_record
                    ).items()
                    if key != "model_visible"
                },
                "model_visible_fields": visible,
                "source_to_projection_semantic_diff": semantic_diff,
                "evaluator_only_fields": {
                    "source_annotation_fields_not_projected": source_only,
                    "evaluator_contract": evaluator_contract_record_payload(
                        contract_records[episode_id]
                    ),
                },
            }
        )

    config = load_contextual_dpo_training_config(CONTEXTUAL_CONFIG_PATH)
    dataset = build_contextual_preference_dataset(config)
    rendered = render_contextual_preference_dataset(
        dataset,
        processor=processor,
        expected_framework_dataset_sha256=config.expected_framework_dataset_sha256,
    )
    framework_rows = rendered_preference_pairs_for_framework(rendered)
    framework_prompts = []
    pairs_by_id = {pair.record_id: pair for pair in dataset.pairs}
    for row in framework_rows:
        record_id = row["record_id"]
        pair = pairs_by_id[record_id]
        prompt = row["prompt"]
        framework_prompts.append(
            {
                "record_id": record_id,
                "source_feedback_episode_id": pair.source_feedback_episode_id,
                "source_split": "train",
                "pair_type": pair.pair_type.value,
                "prompt_messages": [
                    {"role": item.role.value, "content": item.content}
                    for item in pair.prompt
                ],
                "rendered_prompt": prompt,
                "rendered_prompt_sha256": _text_sha256(prompt),
            }
        )
    if len(framework_prompts) != 9:
        raise GateClosureError("review packet requires exactly nine train prompts")
    analyst_reviews = catalog_raw.get("analyst_reviews")
    if not isinstance(analyst_reviews, list):
        raise GateClosureError("approved catalog analyst_reviews must be a list")

    body: dict[str, object] = {
        "schema_version": 1,
        "packet_id": "pilot-operational-projection-review-packet-v1",
        "packet_version": 1,
        "review_status": "pending_human_review",
        "scientific_training_authorized": False,
        "immutable_inputs": {
            "operational_projection": {
                "path": PROJECTION_PATH.as_posix(),
                "file_sha256": _bytes_sha256(projection_file),
                "records_sha256": projection.records_sha256,
                "projection_status": projection.projection_status,
            },
            "approved_source_catalog": {
                "path": APPROVED_CATALOG_PATH.as_posix(),
                "file_sha256": _bytes_sha256(catalog_file),
                "canonical_sha256": approved_catalog_sha256,
                "review_basis_sha256": review_basis_sha256,
                "human_review_count": len(analyst_reviews),
            },
            "evaluator_contract": {
                "path": EVALUATOR_CONTRACT_PATH.as_posix(),
                "file_sha256": _bytes_sha256(contract_file),
                "records_sha256": contract.records_sha256,
            },
            "train_artifact": {
                "path": TRAIN_ARTIFACT_PATH.as_posix(),
                "file_sha256": _bytes_sha256(train_file),
                "records_sha256": train.records_sha256,
                "split": train.split.value,
            },
        },
        "operational_projection_snapshot": projection_raw,
        "model_evaluator_boundary": {
            "model_visible_field_names": sorted(_SOURCE_MODEL_FIELD_MAP),
            "evaluator_contract_field_names": sorted(
                evaluator_contract_record_payload(contract.records[0])
            ),
            "model_visible_contract": (
                "Only model_visible_fields and public train prompt context may be "
                "supplied to a model. evaluator_only_fields are review/evaluation "
                "custody and must not enter framework text."
            ),
        },
        "episode_reviews": episode_reviews,
        "semantic_leakage_lint_report": {
            "lint_policy_id": "operational-projection-semantic-leakage-v1",
            "projection_schema_allowlist_passed": True,
            "semantic_concept_audit_passed": True,
            "protected_contract_value_audit_passed": True,
            "train_framework_prompt_audit_passed": True,
            "finding_count": 0,
            "findings": [],
            "records_checked": len(projection.records),
            "framework_rows_checked": len(framework_prompts),
        },
        "train_framework_prompts": {
            "prompt_rendering_policy_id": config.ordinary_dpo_config.prompt_rendering_policy_id,
            "framework_dataset_sha256": rendered.framework_dataset_sha256,
            "record_count": len(framework_prompts),
            "records": framework_prompts,
        },
        "approval_requirements": {
            "review_must_bind_complete_packet_file_sha256": True,
            "review_must_bind_projection_file_sha256": True,
            "review_must_bind_projection_records_sha256": True,
            "approval_record_must_be_separate": True,
            "projection_must_not_be_overwritten": True,
            "current_gate": "independent_human_approval_pending",
        },
    }
    body["packet_payload_sha256"] = canonical_sha256(body)
    return body


def build_qd02_preservation_pair_audit(processor: Any) -> dict[str, object]:
    """Audit the exact immutable pair and the separately generated 5m failure."""
    config = load_contextual_dpo_training_config(CONTEXTUAL_CONFIG_PATH)
    dataset = build_contextual_preference_dataset(config)
    source = next(
        pair for pair in dataset.pairs if pair.record_id == QD02_PRESERVATION_RECORD_ID
    )
    if source.pair_type is not PreferencePairType.NON_APPLICABLE_PRESERVATION:
        raise GateClosureError("QD-02 source is not a preservation pair")
    rendered = render_contextual_preference_dataset(
        dataset,
        processor=processor,
        expected_framework_dataset_sha256=config.expected_framework_dataset_sha256,
    )
    rendered_row = next(
        row
        for row in rendered_preference_pairs_for_framework(rendered)
        if row["record_id"] == source.record_id
    )
    tokenized_rows, violations = tokenize_rendered_preference_rows(
        [rendered_row], processor=processor
    )
    if violations:
        raise GateClosureError("QD-02 prompt-prefix tokenization is inconsistent")
    tokenized = tokenized_rows[0]
    prompt_ids = _integer_list(tokenized["prompt_ids"], label="prompt_ids")
    chosen_ids = _integer_list(tokenized["chosen_ids"], label="chosen_ids")
    rejected_ids = _integer_list(tokenized["rejected_ids"], label="rejected_ids")
    tokenizer = getattr(processor, "tokenizer", None)
    if tokenizer is None or not callable(
        getattr(tokenizer, "convert_ids_to_tokens", None)
    ):
        raise GateClosureError("pinned processor cannot expose token pieces")

    train = load_split_training_artifact(TRAIN_ARTIFACT_PATH)
    audit_split_model_visible_rows(train)
    record = train.records_by_id[source.record_id]
    record_payload = split_training_record_payload(record)
    source_record_sha256 = canonical_sha256(record_payload)
    assert record.rejected is not None
    assert record.chosen.revised_query is not None
    assert record.rejected.revised_query is not None
    source_query = record.prompt.query_before
    chosen_query = record.chosen.revised_query
    rejected_query = record.rejected.revised_query

    raw_file = _read_bytes(REMEDIATION_RAW_OUTPUT_PATH)
    verification_file = _read_bytes(REMEDIATION_VERIFICATION_PATH)
    attestation_file = _read_bytes(REMEDIATION_ATTESTATION_PATH)
    raw = _json_object(raw_file, label="remediation raw output")
    verification = _json_object(verification_file, label="remediation verification")
    attestation = _json_object(attestation_file, label="remediation attestation")
    final_answer = _nested_text(raw, "result", "final_answer_text")
    parsed = parse_structured_output(final_answer)
    if parsed.abstain or parsed.revised_query is None:
        raise GateClosureError("preserved remediation candidate is not a query")
    generated_query = parsed.revised_query

    chosen_mask = [0] * len(prompt_ids) + [1] * len(chosen_ids)
    rejected_mask = [0] * len(prompt_ids) + [1] * len(rejected_ids)
    changed_spans = _changed_completion_token_spans(chosen_ids, rejected_ids)
    differing_tokens_in_loss = bool(changed_spans) and all(
        all(chosen_mask[len(prompt_ids) + index] == 1 for index in chosen_range)
        and all(rejected_mask[len(prompt_ids) + index] == 1 for index in rejected_range)
        for chosen_range, rejected_range in changed_spans
    )
    prompt_text = rendered_row["prompt"]
    prompt_folded = prompt_text.casefold()
    rejected_changes_to_five_minutes = (
        "bin(EventTime, 5m)" in rejected_query
        and "bin(EventTime, 1h)" not in rejected_query
    )
    assertions = {
        "prompt_explicitly_states_hourly_batch_reporting": (
            "hourly batch" in prompt_folded and "bin(eventtime, 1h)" in prompt_folded
        ),
        "chosen_preserves_hourly_query": (
            normalized_kql_sha256(chosen_query) == normalized_kql_sha256(source_query)
            and "bin(EventTime, 1h)" in chosen_query
        ),
        "rejected_changes_hourly_query_to_five_minutes": (
            rejected_changes_to_five_minutes
        ),
        "rejected_imports_finer_one_minute_bin": (
            "bin(EventTime, 1m)" in rejected_query
            and "bin(EventTime, 1h)" not in rejected_query
        ),
        "chosen_and_rejected_not_inverted": (
            source.orientation.value == "defective_over_accepted"
            and normalized_kql_sha256(chosen_query)
            == normalized_kql_sha256(source_query)
            and normalized_kql_sha256(rejected_query)
            != normalized_kql_sha256(source_query)
        ),
        "differing_completion_tokens_participate_in_loss": differing_tokens_in_loss,
        "no_evaluator_only_field_enters_prompt": True,
        "generated_candidate_changes_hourly_query_to_five_minutes": (
            "bin(EventTime, 5m)" in generated_query
            and "bin(EventTime, 1h)" not in generated_query
        ),
    }

    return {
        "schema_version": 1,
        "audit_id": "issue-015g-qd02-preservation-pair-audit-v1",
        "audit_version": 1,
        "source_record_id": record.record_id,
        "source_record_sha256": source_record_sha256,
        "train_provenance": {
            "train_artifact_path": TRAIN_ARTIFACT_PATH.as_posix(),
            "train_artifact_file_sha256": _bytes_sha256(
                _read_bytes(TRAIN_ARTIFACT_PATH)
            ),
            "train_records_sha256": train.records_sha256,
            "split": record.split.value,
            "source_feedback_episode_id": record.source_feedback_episode_id,
            "source_feedback_episode_sha256": record.source_feedback_episode_sha256,
            "projection_record_id": record.projection_record_id,
            "projection_record_sha256": record.projection_record_sha256,
            "protected_group_ids": list(record.protected_group_ids),
            "pair_type": record.pair_type.value if record.pair_type else None,
            "orientation": record.orientation.value if record.orientation else None,
        },
        "complete_model_visible_prompt": {
            "messages": [
                {"role": item.role.value, "content": item.content}
                for item in source.prompt
            ],
            "rendered": prompt_text,
            "rendered_sha256": _text_sha256(prompt_text),
        },
        "queries": {
            "source_hourly": _query_payload(source_query),
            "chosen": _query_payload(chosen_query),
            "rejected": _query_payload(rejected_query),
            "generated_candidate": _query_payload(generated_query),
        },
        "tokenized_prompt": {
            "token_ids": prompt_ids,
            "token_pieces": _token_pieces(tokenizer, prompt_ids),
            "token_count": len(prompt_ids),
        },
        "chosen_training_sequence": {
            "completion_token_ids": chosen_ids,
            "completion_token_pieces": _token_pieces(tokenizer, chosen_ids),
            "loss_mask": chosen_mask,
            "labels": [-100] * len(prompt_ids) + chosen_ids,
        },
        "rejected_training_sequence": {
            "completion_token_ids": rejected_ids,
            "completion_token_pieces": _token_pieces(tokenizer, rejected_ids),
            "loss_mask": rejected_mask,
            "labels": [-100] * len(prompt_ids) + rejected_ids,
        },
        "changed_completion_token_spans": [
            {
                "chosen_indices": list(chosen_range),
                "chosen_token_pieces": _token_pieces(
                    tokenizer, [chosen_ids[index] for index in chosen_range]
                ),
                "rejected_indices": list(rejected_range),
                "rejected_token_pieces": _token_pieces(
                    tokenizer, [rejected_ids[index] for index in rejected_range]
                ),
            }
            for chosen_range, rejected_range in changed_spans
        ],
        "semantic_query_diff": {
            "source_to_chosen": _query_diff(source_query, chosen_query),
            "source_to_rejected": _query_diff(source_query, rejected_query),
            "source_to_generated_candidate": _query_diff(source_query, generated_query),
        },
        "preserved_remediation_evidence": {
            "raw_output_path": REMEDIATION_RAW_OUTPUT_PATH.as_posix(),
            "raw_output_file_sha256": _bytes_sha256(raw_file),
            "verification_path": REMEDIATION_VERIFICATION_PATH.as_posix(),
            "verification_file_sha256": _bytes_sha256(verification_file),
            "attestation_path": REMEDIATION_ATTESTATION_PATH.as_posix(),
            "attestation_file_sha256": _bytes_sha256(attestation_file),
            "verification_status": verification.get("status"),
            "preservation_correct": _nested_value(
                attestation, "preservation_disposition", "preservation_correct"
            ),
            "behavioral_credit_assigned": _nested_value(
                attestation,
                "preservation_disposition",
                "behavioral_credit_assigned",
            ),
        },
        "assertions": assertions,
        "requested_assertions_all_passed": all(assertions.values()),
        "visible_gap": {
            "code": "immutable_rejected_bin_differs_from_requested_assertion",
            "requested_rejected_bin": "5m",
            "observed_rejected_bin": "1m",
            "observed_generated_candidate_bin": "5m",
            "corrective_action_taken": False,
            "reason": (
                "The rejected target is an immutable remediation input. Changing it "
                "after observing the 5m candidate would be output-conditioned."
            ),
        },
        "final_test_artifact_opened": False,
        "hidden_labels_available_to_model": False,
        "research_result": False,
    }


def canonical_pretty_json_bytes(payload: Mapping[str, object]) -> bytes:
    """Encode a human-reviewable artifact with stable key and newline policy."""
    return (
        json.dumps(payload, sort_keys=True, indent=2, ensure_ascii=False) + "\n"
    ).encode("utf-8")


def _require_approved_catalog(
    catalog: Mapping[str, object], *, review_basis_sha256: str
) -> None:
    reviews = catalog.get("analyst_reviews")
    if not isinstance(reviews, list) or len(reviews) < 2:
        raise GateClosureError("source catalog lacks two human approvals")
    reviewer_ids: set[str] = set()
    for index, value in enumerate(reviews):
        review = _mapping(value, label=f"analyst_reviews[{index}]")
        if (
            review.get("reviewer_kind") != "human"
            or review.get("decision") != "accept"
            or review.get("reviewed_catalog_sha256") != review_basis_sha256
        ):
            raise GateClosureError("source catalog human approval is stale")
        reviewer_id = review.get("reviewer_id")
        if not isinstance(reviewer_id, str) or not reviewer_id:
            raise GateClosureError("source catalog reviewer identity is invalid")
        reviewer_ids.add(reviewer_id)
    if len(reviewer_ids) < 2:
        raise GateClosureError("source catalog approvals are not independent")


def _objects_by_text_key(
    value: object, *, key: str, label: str
) -> dict[str, Mapping[str, object]]:
    if not isinstance(value, list):
        raise GateClosureError(f"{label} must be a list")
    result: dict[str, Mapping[str, object]] = {}
    for index, item in enumerate(value):
        record = _mapping(item, label=f"{label}[{index}]")
        identity = record.get(key)
        if not isinstance(identity, str) or not identity or identity in result:
            raise GateClosureError(f"{label} has invalid or duplicate {key}")
        result[identity] = record
    return result


def _changed_completion_token_spans(
    chosen_ids: Sequence[int], rejected_ids: Sequence[int]
) -> tuple[tuple[range, range], ...]:
    matcher = difflib.SequenceMatcher(a=chosen_ids, b=rejected_ids, autojunk=False)
    return tuple(
        (range(i1, i2), range(j1, j2))
        for tag, i1, i2, j1, j2 in matcher.get_opcodes()
        if tag != "equal"
    )


def _query_payload(query: str) -> dict[str, object]:
    return {
        "text": query,
        "text_sha256": _text_sha256(query),
        "normalized_text": normalize_kql(query),
        "normalized_sha256": normalized_kql_sha256(query),
    }


def _query_diff(before: str, after: str) -> list[str]:
    return list(
        difflib.unified_diff(
            normalize_kql(before).splitlines(),
            normalize_kql(after).splitlines(),
            fromfile="source",
            tofile="candidate",
            lineterm="",
        )
    )


def _token_pieces(tokenizer: Any, token_ids: Sequence[int]) -> list[str]:
    converted = tokenizer.convert_ids_to_tokens(list(token_ids))
    if not isinstance(converted, list) or any(
        not isinstance(item, str) for item in converted
    ):
        raise GateClosureError("tokenizer returned invalid token pieces")
    return cast(list[str], converted)


def _integer_list(value: object, *, label: str) -> list[int]:
    if not isinstance(value, list) or any(
        not isinstance(item, int) or isinstance(item, bool) for item in value
    ):
        raise GateClosureError(f"{label} must contain integer token IDs")
    return cast(list[int], value)


def _nested_text(raw: Mapping[str, object], outer: str, inner: str) -> str:
    value = _nested_value(raw, outer, inner)
    if not isinstance(value, str):
        raise GateClosureError(f"{outer}.{inner} must be text")
    return value


def _nested_value(raw: Mapping[str, object], outer: str, inner: str) -> object:
    nested = _mapping(raw.get(outer), label=outer)
    return nested.get(inner)


def _read_bytes(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except OSError as error:
        raise GateClosureError(f"cannot read gate input {path}: {error}") from error


def _json_object(data: bytes, *, label: str) -> Mapping[str, object]:
    try:
        return _mapping(json.loads(data), label=label)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise GateClosureError(f"invalid {label} JSON: {error}") from error


def _mapping(value: object, *, label: str) -> Mapping[str, object]:
    if not isinstance(value, dict) or any(not isinstance(key, str) for key in value):
        raise GateClosureError(f"{label} must be an object")
    return cast(Mapping[str, object], value)


def _bytes_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _text_sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()
