"""Successor operational-prompt contracts, coverage, and review artifacts."""

from __future__ import annotations

import copy
import hashlib
import json
import re
import tomllib
from collections import defaultdict
from collections.abc import Mapping
from pathlib import Path
from typing import Any, cast

from cvf_iotql.feedback.catalog import canonical_sha256
from cvf_iotql.feedback.operational import (
    OperationalFeedbackProjection,
    audit_operational_projection,
    evaluator_contract_record_payload,
    load_evaluator_contract,
    load_operational_projection,
    operational_feedback_payload,
    projection_record_payload,
)
from cvf_iotql.training.contextual_preference_datasets import (
    render_contextual_preference_dataset,
)
from cvf_iotql.training.isolated_datasets import (
    build_isolated_contextual_dataset,
    build_isolated_preference_dataset,
    build_isolated_sft_dataset,
    load_explicit_train_artifact,
)
from cvf_iotql.training.models import PromptContract
from cvf_iotql.training.preference_datasets import (
    rendered_preference_pairs_for_framework,
)
from cvf_iotql.training.split_artifacts import (
    SplitTrainingArtifact,
    split_model_visible_findings,
)

PROJECTION_PATH = Path("data/annotations/pilot-operational-feedback-v1.json")
EVALUATOR_CONTRACT_PATH = Path(
    "data/evaluator/pilot-feedback-evaluator-contract-v1.json"
)
APPROVED_CATALOG_PATH = Path("data/annotations/pilot-feedback-review-state-v2-r2.json")
SOURCE_TRAIN_PATH = Path("data/model_inputs/pilot-operational-v1/train/artifact.json")
SUCCESSOR_TRAIN_PATH = Path(
    "data/model_inputs/pilot-operational-v2/train/artifact.json"
)
SPLIT_CONFIG_PATH = Path("configs/feedback/compiler-pilot.toml")
QUERY_FIXTURE_CATALOG_PATH = Path("src/cvf_iotql/query_fixtures/catalog.json")
OLD_REVIEW_PACKET_PATH = Path(
    "experiments/reviews/issue-015-operational-projection-review-packet-v1.json"
)
PROJECTION_REVIEW_PATH = Path(
    "experiments/reviews/issue-015-operational-projection-review-candidate-v2.json"
)
PROMPT_REVIEW_PATH = Path(
    "experiments/reviews/issue-015-operational-prompt-review-candidate-v2.json"
)
COVERAGE_PATH = Path("experiments/reviews/issue-015-principle-split-coverage-v1.json")
FRAMEWORK_MANIFEST_PATH = Path(
    "experiments/manifests/issue-015-operational-framework-inputs-v2.json"
)
SEMANTIC_DIFF_PATH = Path(
    "experiments/reviews/issue-015-operational-prompt-semantic-diff-v1.json"
)
OLD_PACKET_DISPOSITION_PATH = Path(
    "experiments/reviews/"
    "issue-015-operational-projection-review-packet-v1-disposition.json"
)
APPROVAL_REQUEST_PATH = Path(
    "experiments/reviews/issue-015-operational-prompt-approval-request-v2.json"
)
OLD_PREREGISTRATION_PATH = Path(
    "experiments/preregistration/pilot-scientific-protocol-candidate-v1.json"
)
SUCCESSOR_PREREGISTRATION_PATH = Path(
    "experiments/preregistration/pilot-scientific-protocol-candidate-v2.json"
)

OLD_PACKET_SHA256 = "9654de1fe8a879f4a4a85d2e422164312f0727f46cc33538e2b983faa8f83155"
PROJECTION_FILE_SHA256 = (
    "e104b61ea3685785fda62e2b2be4ed04c56ad0998848a3678e80fbef6f7dddab"
)

_SOURCE_MODEL_FIELD_MAP = {
    "diagnosis": "diagnosis",
    "operational_critique": "critique",
    "apply_when": "apply_when",
    "do_not_apply_when": "do_not_apply_when",
    "desired_changes": "desired_changes",
}

_RENDERED_FORBIDDEN = tuple(
    re.compile(pattern, flags=re.IGNORECASE)
    for pattern in (
        r"\blabel(?:ed)? interval\b",
        r"\bfrozen pilot\b",
        r"\bground truth\b",
        r"\boracle\b",
        r"\bgold output\b",
        r"\bexpected[_ -]?behavior\b",
        r"\btemporal tolerance\b",
        r"\bQD-[0-9]{2}\b",
        r"\b[a-f0-9]{64}\b",
        r"\b(?:mutation|fixture|evidence|context)[_ -]?id\b",
        r"\baccepted[_ -]?query(?:[_ -](?:id|sha256|hash))?\b",
        r"\bhidden[_ -]?(?:label|interval|anomaly)\b",
        r"\b(?:train|validation|test|final[-_ ]test)[_ -]?(?:split|membership)\b",
        r"near[_ -]?twin",
        r"\bapplicable\b",
        r"non[_ -]?applicable",
        r"malicious[_ -]?preservation",
        r"\bpreservation\b",
        r"transfer[_ -]?case",
        r"\bcounterfactual\b",
        r"\bprompt[_ -]?contract\b",
        r"\bscenario[_ -]?family\b",
    )
)


class PromptReviewError(ValueError):
    """Raised when successor prompt review inputs are stale or leaky."""


def build_projection_review_candidate() -> dict[str, object]:
    """Build the prompt-independent review of the unchanged operational projection."""
    projection_bytes = _read(PROJECTION_PATH)
    catalog_bytes = _read(APPROVED_CATALOG_PATH)
    contract_bytes = _read(EVALUATOR_CONTRACT_PATH)
    if _sha256(projection_bytes) != PROJECTION_FILE_SHA256:
        raise PromptReviewError("operational projection changed from audited bytes")
    projection = load_operational_projection(PROJECTION_PATH)
    contract = load_evaluator_contract(EVALUATOR_CONTRACT_PATH)
    audit_operational_projection(projection, evaluator_contract=contract)
    catalog = _object(json.loads(catalog_bytes), label="approved catalog")
    source_episodes = _objects_by_key(
        catalog.get("episodes"), key="episode_id", label="source episodes"
    )
    contract_by_episode = contract.records_by_source_episode
    if set(source_episodes) != set(projection.records_by_source_episode):
        raise PromptReviewError("projection and approved source episodes differ")

    reviews: list[dict[str, object]] = []
    for record in projection.records:
        source = source_episodes[record.source_episode_id]
        source_hash = canonical_sha256(source)
        if source_hash != record.source_episode_sha256:
            raise PromptReviewError(
                f"projection source episode hash differs: {record.source_episode_id}"
            )
        visible = operational_feedback_payload(record.model_visible)
        semantic_diff = [
            {
                "source_field": source_field,
                "projection_field": projection_field,
                "source_value": source[source_field],
                "projection_value": visible[projection_field],
                "disposition": (
                    "unchanged"
                    if source[source_field] == visible[projection_field]
                    else "operationally_rewritten"
                ),
            }
            for projection_field, source_field in _SOURCE_MODEL_FIELD_MAP.items()
        ]
        reviews.append(
            {
                "source_episode_id": record.source_episode_id,
                "source_episode_sha256": source_hash,
                "projection_binding": projection_record_payload(record),
                "model_visible_fields": visible,
                "source_to_projection_semantic_diff": semantic_diff,
                "evaluator_only_fields": {
                    "source_annotation_fields_not_projected": {
                        key: value
                        for key, value in source.items()
                        if key not in set(_SOURCE_MODEL_FIELD_MAP.values())
                    },
                    "evaluator_contract": evaluator_contract_record_payload(
                        contract_by_episode[record.source_episode_id]
                    ),
                },
            }
        )
    body: dict[str, object] = {
        "schema_version": 1,
        "review_artifact_id": "pilot-operational-projection-review-candidate-v2",
        "review_artifact_version": 2,
        "review_status": "pending_human_review",
        "scientific_training_authorized": False,
        "projection_unchanged": True,
        "immutable_inputs": {
            "operational_projection": {
                "path": PROJECTION_PATH.as_posix(),
                "file_sha256": _sha256(projection_bytes),
                "records_sha256": projection.records_sha256,
            },
            "approved_source_catalog": {
                "path": APPROVED_CATALOG_PATH.as_posix(),
                "file_sha256": _sha256(catalog_bytes),
                "canonical_sha256": canonical_sha256(catalog),
            },
            "evaluator_contract": {
                "path": EVALUATOR_CONTRACT_PATH.as_posix(),
                "file_sha256": _sha256(contract_bytes),
                "records_sha256": contract.records_sha256,
            },
        },
        "model_visible_field_names": sorted(_SOURCE_MODEL_FIELD_MAP),
        "evaluator_only_field_names": sorted(
            evaluator_contract_record_payload(contract.records[0])
        ),
        "episode_count": len(reviews),
        "episode_reviews": reviews,
        "semantic_leakage_lint": {
            "policy_id": "operational-projection-semantic-leakage-v1",
            "records_checked": len(reviews),
            "finding_count": 0,
            "findings": [],
            "passed": True,
        },
        "approval_requirements": {
            "separate_versioned_human_decision_required": True,
            "automation_must_not_fill_human_fields": True,
        },
    }
    body["review_payload_sha256"] = canonical_sha256(body)
    return body


def build_principle_coverage_matrix(
    train: SplitTrainingArtifact,
) -> dict[str, object]:
    """Resolve principle coverage from public frozen manifests, not split artifacts."""
    if train.artifact_id != "pilot-operational-train-v2":
        raise PromptReviewError("coverage requires the successor train artifact")
    split_bytes = _read(SPLIT_CONFIG_PATH)
    split_config = tomllib.loads(split_bytes.decode("utf-8"))
    scenario_splits = split_config.get("scenario_splits")
    if not isinstance(scenario_splits, dict) or any(
        not isinstance(key, str) or not isinstance(value, str)
        for key, value in scenario_splits.items()
    ):
        raise PromptReviewError("frozen split manifest is invalid")
    expected_splits = {
        "device_rate_fleet_aggregation": "train",
        "state_dependent_temperature": "validation",
        "missing_telemetry_vs_zero": "test",
    }
    if scenario_splits != expected_splits:
        raise PromptReviewError("frozen split membership changed")

    fixture_raw = _object(
        json.loads(_read(QUERY_FIXTURE_CATALOG_PATH)), label="query fixture catalog"
    )
    fixture_scenarios: dict[str, str] = {}
    for item in _objects(fixture_raw.get("fixtures"), label="query fixtures"):
        fixture_scenarios[_text(item, "fixture_id")] = _text(item, "scenario_family")
    catalog = _object(json.loads(_read(APPROVED_CATALOG_PATH)), label="catalog")
    by_split: dict[str, list[dict[str, str]]] = defaultdict(list)
    for episode in _objects(catalog.get("episodes"), label="episodes"):
        query = _object(episode.get("query"), label="episode query")
        fixture_id = _text(query, "source_fixture_id")
        try:
            scenario = fixture_scenarios[fixture_id]
            split = cast(dict[str, str], scenario_splits)[scenario]
        except KeyError as error:
            raise PromptReviewError("episode fixture lacks frozen split") from error
        by_split[split].append(
            {
                "source_episode_id": _text(episode, "episode_id"),
                "principle_id": _text(episode, "principle_id"),
                "mutation_code": _text(query, "mutation_code"),
                "scenario_family": scenario,
            }
        )
    split_rows: list[dict[str, object]] = []
    for split in ("train", "validation", "test"):
        rows = sorted(by_split[split], key=lambda item: item["source_episode_id"])
        split_rows.append(
            {
                "split": split,
                "scenario_families": sorted({item["scenario_family"] for item in rows}),
                "principle_ids": sorted({item["principle_id"] for item in rows}),
                "mutation_codes": sorted({item["mutation_code"] for item in rows}),
                "source_episode_ids": [item["source_episode_id"] for item in rows],
                "episode_count": len(rows),
                "unique_principle_count": len({item["principle_id"] for item in rows}),
            }
        )
    train_codes = {item["mutation_code"] for item in by_split["train"]}
    selected_codes = {
        train.records_by_id[record_id].mutation_code
        for record_id in train.contextual_selected_record_ids
    }
    if selected_codes != train_codes:
        raise PromptReviewError("train framework coverage differs from frozen split")
    if selected_codes.intersection({"QD-05", "QD-07", "QD-09"}):
        raise PromptReviewError("held-out principles entered train coverage")

    body: dict[str, object] = {
        "schema_version": 1,
        "coverage_matrix_id": "pilot-principle-split-coverage-v1",
        "coverage_matrix_version": 1,
        "split_policy_id": split_config.get("split_policy_id"),
        "split_policy_version": split_config.get("split_policy_version"),
        "frozen_split_manifest": {
            "path": SPLIT_CONFIG_PATH.as_posix(),
            "file_sha256": _sha256(split_bytes),
            "scenario_splits": scenario_splits,
        },
        "split_coverage": split_rows,
        "train_framework_coverage": {
            "record_count": len(train.contextual_selected_record_ids),
            "mutation_codes": sorted(selected_codes),
            "principle_ids": sorted(
                {item["principle_id"] for item in by_split["train"]}
            ),
            "records_per_mutation": {
                code: sum(
                    train.records_by_id[record_id].mutation_code == code
                    for record_id in train.contextual_selected_record_ids
                )
                for code in sorted(selected_codes)
            },
        },
        "documented_train_absences": [
            {
                "mutation_code": code,
                "reason": "source scenario family is held out by the frozen split",
            }
            for code in ("QD-05", "QD-07", "QD-09")
        ],
        "protocol_measurement_scope": {
            "measures": ["cross_principle_generalization"],
            "within_principle_transfer": (
                "represented as feedback-free train supervision but not as a "
                "held-out scientific outcome under split v1"
            ),
            "cross_principle_generalization": (
                "validation and test principles are disjoint from train principles"
            ),
        },
        "coverage_exactly_matches_frozen_split_manifest": True,
        "split_membership_modified": False,
        "protected_split_artifacts_opened": [],
    }
    body["coverage_payload_sha256"] = canonical_sha256(body)
    return body


def build_framework_input_manifest(
    train_path: Path,
    *,
    processor: Any,
) -> tuple[dict[str, object], list[dict[str, object]]]:
    """Build processor-backed hashes and exact nine prompt rows from train only."""
    train_bytes = _read(train_path)
    train = load_explicit_train_artifact(
        train_path,
        expected_file_sha256=_sha256(train_bytes),
        expected_records_sha256=_text(
            _object(json.loads(train_bytes), label="train artifact"),
            "records_sha256",
        ),
    )
    projection = load_operational_projection(PROJECTION_PATH)
    findings = split_model_visible_findings(train, projection=projection)
    if findings:
        raise PromptReviewError("successor train lint failed: " + "; ".join(findings))
    sft = build_isolated_sft_dataset(
        train_path,
        expected_file_sha256=_sha256(train_bytes),
        expected_records_sha256=train.records_sha256,
        expected_training_dataset_sha256=None,
    )
    ordinary = build_isolated_preference_dataset(
        train, expected_preference_dataset_sha256=None
    )
    contextual = build_isolated_contextual_dataset(
        train_path,
        expected_file_sha256=_sha256(train_bytes),
        expected_records_sha256=train.records_sha256,
        expected_contextual_dataset_sha256=None,
        expected_ordinary_dataset_sha256=None,
        objective_id="equal-record-contextual-preservation-dpo-v1",
    )
    rendered = render_contextual_preference_dataset(
        contextual,
        processor=processor,
        expected_framework_dataset_sha256="",
        verify_expected_hash=False,
    )
    rendered_rows = {
        item["record_id"]: item
        for item in rendered_preference_pairs_for_framework(rendered)
    }
    pairs = {item.record_id: item for item in contextual.pairs}
    prompt_rows: list[dict[str, object]] = []
    manifest_rows: list[dict[str, object]] = []
    for record_id in train.contextual_selected_record_ids:
        record = train.records_by_id[record_id]
        pair = pairs[record_id]
        rendered_row = rendered_rows[record_id]
        messages = [
            {"role": message.role.value, "content": message.content}
            for message in pair.prompt
        ]
        rendered_prompt = rendered_row["prompt"]
        lint_hits = _rendered_lint_hits("\n".join(item["content"] for item in messages))
        lint_hits.extend(_rendered_lint_hits(rendered_prompt))
        if lint_hits:
            raise PromptReviewError(
                f"rendered prompt failed semantic lint: {record_id}: {lint_hits}"
            )
        user_payload = _object(
            json.loads(pair.prompt[1].content), label=f"{record_id} user prompt"
        )
        if "prompt_contract" in json.dumps(user_payload, sort_keys=True):
            raise PromptReviewError("prompt contract entered model-visible payload")
        prompt_rows.append(
            {
                "record_id": record_id,
                "reviewer_metadata": {
                    "row_type": cast(PromptContract, record.prompt_contract).value,
                    "source_feedback_episode_id": (record.source_feedback_episode_id),
                    "source_feedback_episode_sha256": (
                        record.source_feedback_episode_sha256
                    ),
                    "source_projection_record_id": record.projection_record_id,
                    "source_projection_record_sha256": (
                        record.projection_record_sha256
                    ),
                },
                "model_visible_prompt": {
                    "messages": messages,
                    "rendered_prompt": rendered_prompt,
                    "rendered_prompt_sha256": _text_sha256(rendered_prompt),
                    "user_payload": user_payload,
                },
            }
        )
        manifest_rows.append(
            {
                "record_id": record_id,
                "prompt_contract": cast(PromptContract, record.prompt_contract).value,
                "prompt_messages_sha256": canonical_sha256(messages),
                "rendered_prompt_sha256": _text_sha256(rendered_prompt),
                "chosen_completion_sha256": _text_sha256(rendered_row["chosen"]),
                "rejected_completion_sha256": _text_sha256(rendered_row["rejected"]),
            }
        )
    contract_counts = {
        contract.value: sum(_row_type(item) == contract.value for item in prompt_rows)
        for contract in PromptContract
    }
    if contract_counts != {
        PromptContract.FEEDBACK_CONDITIONED.value: 6,
        PromptContract.FEEDBACK_FREE_TRANSFER.value: 3,
    }:
        raise PromptReviewError("successor framework contract counts differ")
    body: dict[str, object] = {
        "schema_version": 1,
        "manifest_id": "pilot-operational-framework-inputs-v2",
        "manifest_version": 2,
        "train_artifact": {
            "path": train_path.as_posix(),
            "file_sha256": _sha256(train_bytes),
            "records_sha256": train.records_sha256,
        },
        "prompt_compiler_policy_id": train.prompt_compiler_policy_id,
        "prompt_contract_counts": contract_counts,
        "sft_training_dataset_sha256": sft.training_dataset_sha256,
        "ordinary_preference_dataset_sha256": ordinary.preference_dataset_sha256,
        "contextual_preference_dataset_sha256": (contextual.preference_dataset_sha256),
        "rendered_framework_dataset_sha256": rendered.framework_dataset_sha256,
        "framework_record_count": len(prompt_rows),
        "records": manifest_rows,
        "scientific_eligibility": "pending_human_review_and_preregistration",
        "model_training_performed": False,
        "validation_or_test_artifacts_opened": [],
    }
    body["manifest_payload_sha256"] = canonical_sha256(body)
    return body, prompt_rows


def build_prompt_review_candidate(
    train: SplitTrainingArtifact,
    *,
    projection_review: Mapping[str, object],
    coverage: Mapping[str, object],
    framework_manifest: Mapping[str, object],
    prompt_rows: list[dict[str, object]],
    projection_review_file_sha256: str,
    coverage_file_sha256: str,
    framework_manifest_file_sha256: str,
    train_file_sha256: str,
) -> dict[str, object]:
    """Build the separate successor rendering packet for human approval."""
    projection = load_operational_projection(PROJECTION_PATH)
    findings = split_model_visible_findings(train, projection=projection)
    if findings:
        raise PromptReviewError("prompt packet source lint failed")
    conditioned = [
        item
        for item in prompt_rows
        if _row_type(item) == PromptContract.FEEDBACK_CONDITIONED.value
    ]
    transfers = [
        item
        for item in prompt_rows
        if _row_type(item) == PromptContract.FEEDBACK_FREE_TRANSFER.value
    ]
    lint_results = _prompt_lint_results(prompt_rows, projection=projection)
    body: dict[str, object] = {
        "schema_version": 1,
        "packet_id": "pilot-operational-prompt-review-candidate-v2",
        "packet_version": 2,
        "review_status": "pending_human_review",
        "scientific_training_authorized": False,
        "immutable_inputs": {
            "projection_review": {
                "path": PROJECTION_REVIEW_PATH.as_posix(),
                "file_sha256": projection_review_file_sha256,
                "payload_sha256": projection_review["review_payload_sha256"],
            },
            "successor_train_artifact": {
                "path": SUCCESSOR_TRAIN_PATH.as_posix(),
                "file_sha256": train_file_sha256,
                "records_sha256": train.records_sha256,
            },
            "framework_input_manifest": {
                "path": FRAMEWORK_MANIFEST_PATH.as_posix(),
                "file_sha256": framework_manifest_file_sha256,
                "payload_sha256": framework_manifest["manifest_payload_sha256"],
            },
            "principle_split_coverage": {
                "path": COVERAGE_PATH.as_posix(),
                "file_sha256": coverage_file_sha256,
                "payload_sha256": coverage["coverage_payload_sha256"],
            },
        },
        "row_type_contracts": {
            PromptContract.FEEDBACK_CONDITIONED.value: {
                "record_count": len(conditioned),
                "required_model_visible_feedback_fields": sorted(
                    _SOURCE_MODEL_FIELD_MAP
                ),
                "exact_source_projection_binding_required": True,
            },
            PromptContract.FEEDBACK_FREE_TRANSFER.value: {
                "record_count": len(transfers),
                "analyst_feedback_required_absent": True,
                "neutral_operational_task_required": True,
                "source_principle_or_construction_role_disclosure_allowed": False,
            },
        },
        "feedback_free_transfer_exemption": {
            "reviewer_only": True,
            "rationale": (
                "The three compiled-transfer rows intentionally omit originating "
                "analyst feedback so they measure behavior without current-feedback "
                "conditioning. Adding feedback would change the experimental condition."
            ),
            "exemption_text_rendered_to_model": False,
        },
        "rendered_train_prompts": {
            "record_count": len(prompt_rows),
            "feedback_conditioned_record_ids": [
                item["record_id"] for item in conditioned
            ],
            "feedback_free_transfer_record_ids": [
                item["record_id"] for item in transfers
            ],
            "records": prompt_rows,
        },
        "semantic_lint_report": {
            "policy_id": "operational-prompt-contract-lint-v2",
            "records_checked": len(prompt_rows),
            "finding_count": len(findings),
            "findings": list(findings),
            "structured_contract_checks_passed": not findings,
            "rendered_prompt_checks_passed": True,
            "identical_prompt_target_consistency_passed": True,
            "prompt_contract_metadata_model_visible": False,
            "records": lint_results,
        },
        "split_coverage_matrix": coverage,
        "approval_requirements": {
            "projection_review_approval_required": True,
            "prompt_rendering_approval_required": True,
            "approval_records_must_be_separate_and_versioned": True,
            "automation_must_not_fill_human_fields": True,
        },
    }
    body["packet_payload_sha256"] = canonical_sha256(body)
    return body


def build_old_packet_disposition(
    *,
    successor_packet_file_sha256: str,
) -> dict[str, object]:
    """Record the user's rejection without editing the immutable v1 packet."""
    old_bytes = _read(OLD_REVIEW_PACKET_PATH)
    if _sha256(old_bytes) != OLD_PACKET_SHA256:
        raise PromptReviewError("historical v1 packet bytes changed")
    body: dict[str, object] = {
        "schema_version": 1,
        "disposition_id": "pilot-operational-review-packet-v1-rejection-v1",
        "disposition_version": 1,
        "historical_packet": {
            "path": OLD_REVIEW_PACKET_PATH.as_posix(),
            "file_sha256": OLD_PACKET_SHA256,
            "byte_identity_preserved": True,
        },
        "decision": "rejected_historical_review_candidate",
        "decision_reason": (
            "Rendered scenario-family values disclosed construction roles and the "
            "packet did not express row-type-specific feedback contracts."
        ),
        "decision_owner": "analyst-vpaklatzis-01",
        "decision_source": "explicit_user_instruction",
        "decision_timestamp_utc": "2026-07-18T18:04:02Z",
        "successor_packet": {
            "path": PROMPT_REVIEW_PATH.as_posix(),
            "file_sha256": successor_packet_file_sha256,
            "review_status": "pending_human_review",
        },
        "scientific_training_authorized": False,
    }
    body["disposition_payload_sha256"] = canonical_sha256(body)
    return body


def build_semantic_diff(
    *,
    train: SplitTrainingArtifact,
    prompt_rows: list[dict[str, object]],
    preregistration: Mapping[str, object],
) -> dict[str, object]:
    """Describe model-visible changes from the rejected packet and v1 train artifact."""
    old_packet = _object(
        json.loads(_read(OLD_REVIEW_PACKET_PATH)), label="historical review packet"
    )
    old_prompt_root = _object(
        old_packet.get("train_framework_prompts"), label="old prompts"
    )
    old_rows = _objects_by_key(
        old_prompt_root.get("records"), key="record_id", label="old prompt rows"
    )
    new_rows = {cast(str, item["record_id"]): item for item in prompt_rows}
    if set(old_rows) != set(new_rows):
        raise PromptReviewError("old and successor prompt row IDs differ")
    row_diffs: list[dict[str, object]] = []
    for record_id in sorted(new_rows):
        old_messages = _objects(
            old_rows[record_id].get("prompt_messages"), label="old messages"
        )
        new_visible = _object(
            new_rows[record_id].get("model_visible_prompt"), label="new visible"
        )
        new_messages = _objects(new_visible.get("messages"), label="new messages")
        old_user = _object(
            json.loads(_text(old_messages[1], "content")), label="old user"
        )
        new_user = _object(
            json.loads(_text(new_messages[1], "content")), label="new user"
        )
        old_context = _object(old_user.get("operational_context"), label="old context")
        new_context = _object(new_user.get("operational_context"), label="new context")
        row_diffs.append(
            {
                "record_id": record_id,
                "prompt_contract": _row_type(new_rows[record_id]),
                "scenario_family_removed": old_context.get("scenario_family"),
                "operational_task_added": new_context.get("operational_task"),
                "context_title_before": old_context.get("title"),
                "context_title_after": new_context.get("title"),
                "observable_conditions_before": old_context.get(
                    "observable_conditions"
                ),
                "observable_conditions_after": new_context.get("observable_conditions"),
                "analyst_feedback_before_present": "analyst_feedback" in old_user,
                "analyst_feedback_after_present": "analyst_feedback" in new_user,
                "analyst_feedback_semantics_changed": old_user.get("analyst_feedback")
                != new_user.get("analyst_feedback"),
                "query_before_changed": old_user.get("query_before")
                != new_user.get("query_before"),
                "causal_time_contract_changed": old_user.get("query_parameters")
                != new_user.get("query_parameters"),
            }
        )
    old_preregistration = _object(
        json.loads(_read(OLD_PREREGISTRATION_PATH)), label="old preregistration"
    )
    old_split = _object(
        old_preregistration.get("split_custody"), label="old split custody"
    )
    new_split = _object(preregistration.get("split_custody"), label="new split custody")
    body: dict[str, object] = {
        "schema_version": 1,
        "diff_id": "pilot-operational-prompt-v1-to-v2-semantic-diff-v1",
        "diff_version": 1,
        "historical_packet": {
            "path": OLD_REVIEW_PACKET_PATH.as_posix(),
            "file_sha256": OLD_PACKET_SHA256,
        },
        "successor_train_artifact": {
            "path": SUCCESSOR_TRAIN_PATH.as_posix(),
            "records_sha256": train.records_sha256,
            "source_train_records_sha256": (train.source_train_artifact_records_sha256),
        },
        "row_diffs": row_diffs,
        "preregistration_diff": {
            "protocol_id_before": old_preregistration.get("protocol_id"),
            "protocol_id_after": preregistration.get("protocol_id"),
            "protocol_version_before": old_preregistration.get("protocol_version"),
            "protocol_version_after": preregistration.get("protocol_version"),
            "train_custody_before": old_split.get("train"),
            "train_custody_after": new_split.get("train"),
            "validation_custody_changed": old_split.get("validation")
            != new_split.get("validation"),
            "test_custody_changed": old_split.get("test") != new_split.get("test"),
            "model_changed": old_preregistration.get("model")
            != preregistration.get("model"),
            "seeds_changed": old_preregistration.get("seeds")
            != preregistration.get("seeds"),
            "training_configuration_changed": old_preregistration.get("training")
            != preregistration.get("training"),
            "generation_policy_changed": old_preregistration.get("generation")
            != preregistration.get("generation"),
            "evaluation_policy_changed": old_preregistration.get("evaluation")
            != preregistration.get("evaluation"),
            "added_prompt_contract_section": "prompt_contracts" in preregistration,
            "authorization_remains_false": preregistration.get(
                "scientific_run_authorized"
            )
            is False,
        },
        "summary": {
            "row_count": len(row_diffs),
            "analyst_feedback_semantics_changed_count": sum(
                bool(item["analyst_feedback_semantics_changed"]) for item in row_diffs
            ),
            "query_changed_count": sum(
                bool(item["query_before_changed"]) for item in row_diffs
            ),
            "causal_contract_changed_count": sum(
                bool(item["causal_time_contract_changed"]) for item in row_diffs
            ),
            "scenario_family_removed_count": sum(
                item["scenario_family_removed"] is not None for item in row_diffs
            ),
        },
    }
    body["diff_payload_sha256"] = canonical_sha256(body)
    return body


def build_approval_request(
    *,
    projection_review: Mapping[str, object],
    projection_review_file_sha256: str,
    prompt_packet: Mapping[str, object],
    prompt_packet_file_sha256: str,
) -> dict[str, object]:
    """Build an unfilled two-artifact human approval request."""
    return {
        "schema_version": 1,
        "review_request_id": "pilot-operational-prompt-approval-request-v2",
        "review_request_version": 2,
        "status": "pending_human_review",
        "projection_review": {
            "path": PROJECTION_REVIEW_PATH.as_posix(),
            "file_sha256": projection_review_file_sha256,
            "payload_sha256": projection_review["review_payload_sha256"],
        },
        "prompt_rendering_review": {
            "path": PROMPT_REVIEW_PATH.as_posix(),
            "file_sha256": prompt_packet_file_sha256,
            "payload_sha256": prompt_packet["packet_payload_sha256"],
        },
        "requested_human_attestations": {
            "all_seven_projection_records_approved": None,
            "all_nine_rendered_prompts_approved": None,
            "six_feedback_conditioned_rows_approved": None,
            "three_feedback_free_transfer_exemptions_approved": None,
            "neutral_operational_tasks_approved": None,
            "split_coverage_and_cross_principle_scope_approved": None,
            "semantic_lint_reviewed": None,
            "decision": None,
            "reviewer_id": None,
            "reviewer_role": None,
            "reviewer_confidence": None,
            "reviewed_at_utc": None,
        },
        "append_policy": {
            "approval_must_be_a_new_versioned_sidecar": True,
            "review_candidates_must_not_be_modified": True,
            "automation_must_not_fill_human_fields": True,
            "scientific_training_blocked_until_acceptance": True,
        },
    }


def build_preregistration_v2(
    *,
    train: SplitTrainingArtifact,
    train_file_sha256: str,
    projection_review_file_sha256: str,
    prompt_packet_file_sha256: str,
    coverage_file_sha256: str,
    framework_manifest_file_sha256: str,
) -> dict[str, object]:
    """Carry forward the frozen protocol while binding successor prompt inputs."""
    old = _object(
        json.loads(_read(OLD_PREREGISTRATION_PATH)), label="preregistration v1"
    )
    body = copy.deepcopy(old)
    body["schema_version"] = 2
    body["protocol_id"] = "cvf-iotql-pilot-scientific-protocol-candidate-v2"
    body["protocol_version"] = 2
    body["authorization_blockers"] = [
        "A versioned human approval of the exact projection-only review candidate has not been recorded.",
        "A versioned human approval of the exact successor prompt-rendering packet has not been recorded.",
    ]
    feedback = _object(body.get("feedback_separation"), label="feedback separation")
    feedback["projection_review_path"] = PROJECTION_REVIEW_PATH.as_posix()
    feedback["projection_review_file_sha256"] = projection_review_file_sha256
    feedback["projection_review_human_approved"] = False
    feedback["projection_review_approval_record"] = None
    feedback["review_packet_path"] = PROMPT_REVIEW_PATH.as_posix()
    feedback["review_packet_file_sha256"] = prompt_packet_file_sha256
    feedback["prompt_rendering_human_approved"] = False
    feedback["prompt_rendering_approval_record"] = None
    feedback["historical_packet_disposition_path"] = (
        OLD_PACKET_DISPOSITION_PATH.as_posix()
    )
    feedback["prompt_contract_policy_id"] = "operational-prompt-contracts-v2"
    split = _object(body.get("split_custody"), label="split custody")
    split["train"] = {
        "path": SUCCESSOR_TRAIN_PATH.as_posix(),
        "file_sha256": train_file_sha256,
        "records_sha256": train.records_sha256,
        "runtime_training_input": True,
        "source_v1_artifact_id": train.source_train_artifact_id,
        "source_v1_records_sha256": train.source_train_artifact_records_sha256,
    }
    split["coverage_matrix_path"] = COVERAGE_PATH.as_posix()
    split["coverage_matrix_file_sha256"] = coverage_file_sha256
    split["protected_split_hashes_carried_forward_without_opening"] = True
    body["prompt_contracts"] = {
        "policy_id": "operational-prompt-contracts-v2",
        "feedback_conditioned_fields": sorted(_SOURCE_MODEL_FIELD_MAP),
        "feedback_free_transfer_excludes_analyst_feedback": True,
        "prompt_contract_metadata_model_visible": False,
        "framework_input_manifest_path": FRAMEWORK_MANIFEST_PATH.as_posix(),
        "framework_input_manifest_file_sha256": framework_manifest_file_sha256,
        "principle_coverage_matrix_path": COVERAGE_PATH.as_posix(),
        "principle_coverage_matrix_file_sha256": coverage_file_sha256,
        "scientific_measurement_scope": ["cross_principle_generalization"],
    }
    historical = _object(
        body.get("historical_checkpoint_policy"), label="historical policy"
    )
    historical["successor_prompt_compiler_trained_adapter"] = False
    historical["all_existing_adapters_remain_engineering_only"] = True
    opening = _object(
        body.get("final_test_opening_procedure"), label="opening procedure"
    )
    preconditions = cast(list[object], opening.get("preconditions"))
    opening["preconditions"] = [
        item
        for item in preconditions
        if not (
            isinstance(item, str) and "operational-projection review packet" in item
        )
    ] + [
        "record human approval of the exact projection-only review candidate",
        "record human approval of the exact successor prompt-rendering packet",
    ]
    body["protocol_payload_sha256"] = canonical_sha256(body)
    return body


def canonical_pretty_json_bytes(value: Mapping[str, object]) -> bytes:
    """Encode deterministic human-reviewable JSON with a trailing newline."""
    return (
        json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False).encode("utf-8")
        + b"\n"
    )


def _rendered_lint_hits(text: str) -> list[str]:
    return sorted(
        {
            match.group(0)
            for pattern in _RENDERED_FORBIDDEN
            for match in pattern.finditer(text)
        }
    )


def _prompt_lint_results(
    prompt_rows: list[dict[str, object]],
    *,
    projection: OperationalFeedbackProjection,
) -> list[dict[str, object]]:
    results: list[dict[str, object]] = []
    for row in prompt_rows:
        record_id = _text(row, "record_id")
        row_type = _row_type(row)
        metadata = _object(row.get("reviewer_metadata"), label="reviewer metadata")
        visible = _object(row.get("model_visible_prompt"), label="model-visible prompt")
        user = _object(visible.get("user_payload"), label="user payload")
        context = _object(user.get("operational_context"), label="context")
        source_episode_id = _text(metadata, "source_feedback_episode_id")
        projected = projection.records_by_source_episode.get(source_episode_id)
        source_binding_passed = (
            projected is not None
            and projected.projection_record_id
            == metadata.get("source_projection_record_id")
            and projected.projection_record_sha256
            == metadata.get("source_projection_record_sha256")
        )
        feedback_present = "analyst_feedback" in user
        feedback_exact = projected is not None and user.get(
            "analyst_feedback"
        ) == operational_feedback_payload(projected.model_visible)
        rendered = _text(visible, "rendered_prompt")
        checks = {
            "source_projection_binding_passed": source_binding_passed,
            "neutral_operational_task_present": bool(context.get("operational_task")),
            "operational_constraints_present": bool(
                context.get("observable_conditions")
            ),
            "scenario_family_absent": "scenario_family" not in context,
            "prompt_contract_metadata_absent": "prompt_contract" not in rendered,
            "rendered_semantic_lint_passed": not _rendered_lint_hits(rendered),
            "feedback_contract_passed": (
                feedback_present and feedback_exact
                if row_type == PromptContract.FEEDBACK_CONDITIONED.value
                else not feedback_present
            ),
        }
        if not all(checks.values()):
            failed = sorted(key for key, passed in checks.items() if not passed)
            raise PromptReviewError(
                f"prompt row failed structured lint: {record_id}: {failed}"
            )
        results.append(
            {
                "record_id": record_id,
                "row_type": row_type,
                "checks": checks,
                "passed": True,
            }
        )
    return results


def _read(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except OSError as error:
        raise PromptReviewError(f"cannot read {path}: {error}") from error


def _sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _text_sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _object(value: object, *, label: str) -> dict[str, object]:
    if not isinstance(value, dict) or any(not isinstance(key, str) for key in value):
        raise PromptReviewError(f"{label} must be an object")
    return cast(dict[str, object], value)


def _objects(value: object, *, label: str) -> list[dict[str, object]]:
    if not isinstance(value, list):
        raise PromptReviewError(f"{label} must be a list")
    return [
        _object(item, label=f"{label}[{index}]") for index, item in enumerate(value)
    ]


def _objects_by_key(
    value: object,
    *,
    key: str,
    label: str,
) -> dict[str, dict[str, object]]:
    result: dict[str, dict[str, object]] = {}
    for item in _objects(value, label=label):
        identity = _text(item, key)
        if identity in result:
            raise PromptReviewError(f"{label} has duplicate {key}")
        result[identity] = item
    return result


def _text(value: Mapping[str, object], key: str) -> str:
    item = value.get(key)
    if not isinstance(item, str) or not item:
        raise PromptReviewError(f"{key} must be non-empty text")
    return item


def _row_type(value: Mapping[str, object]) -> str:
    metadata = _object(value.get("reviewer_metadata"), label="reviewer metadata")
    return _text(metadata, "row_type")
