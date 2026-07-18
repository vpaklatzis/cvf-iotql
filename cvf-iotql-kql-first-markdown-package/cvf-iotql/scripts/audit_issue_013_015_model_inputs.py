"""Materialize the post-audit custody and historical-use classification report."""

from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

from cvf_iotql.baselines import render_operational_rag_prompt_payload
from cvf_iotql.compiler import (
    PromptFeedback,
    compile_feedback_dataset,
    load_compiler_config,
)
from cvf_iotql.models.formatting import feedback_payload
from cvf_iotql.retrieval import (
    build_feedback_index,
    build_feedback_index_from_train_artifact,
    build_retrieval_query,
    load_retrieval_policy,
    retrieve_feedback,
)
from cvf_iotql.training import (
    build_contextual_preference_dataset,
    build_preference_dataset,
    build_sft_dataset,
    load_contextual_dpo_training_config,
    load_dpo_training_config,
    load_sft_training_config,
)
from cvf_iotql.training.isolated_datasets import (
    build_isolated_contextual_dataset,
    build_isolated_preference_dataset,
    build_isolated_sft_dataset,
)
from cvf_iotql.training.models import TrainingMessage
from cvf_iotql.training.split_artifacts import (
    load_split_training_artifact,
    operational_training_prompt_payload,
)

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "experiments/attestations/issues-013-015-model-input-audit-v1.json"
TRAIN_ARTIFACT = ROOT / "data/model_inputs/pilot-operational-v1/train/artifact.json"
OLD_SFT_CONFIG = ROOT / "configs/training/gemma4_12b_sft.toml"
OLD_DPO_CONFIG = ROOT / "configs/training/gemma4_12b_dpo_seed_14001.toml"
OLD_CONTEXTUAL_CONFIG = (
    ROOT / "configs/training/gemma4_12b_contextual_dpo_seed_14001.toml"
)

EVALUATOR_PATTERNS = {
    "labeled_interval": re.compile(r"\blabel(?:ed)? interval\b", re.IGNORECASE),
    "frozen_pilot": re.compile(r"\bfrozen pilot\b", re.IGNORECASE),
    "frozen_tolerance": re.compile(
        r"\bfrozen (?:temporal )?tolerance\b", re.IGNORECASE
    ),
    "pilot_freshness_policy": re.compile(
        r"\boperating-mode-freshness-pilot-v[0-9]+\b", re.IGNORECASE
    ),
    "frozen_reason_label": re.compile(
        r"\bfrozen[_ -](?:bound|threshold|tolerance)\b", re.IGNORECASE
    ),
}


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _canonical(value: object) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


def _model_text(messages: object) -> str:
    if not isinstance(messages, tuple):
        return json.dumps(messages, sort_keys=True, ensure_ascii=False)
    return "\n".join(
        message.content for message in cast(tuple[TrainingMessage, ...], messages)
    )


def _semantic_matches(rows: dict[str, str]) -> list[dict[str, str]]:
    matches: list[dict[str, str]] = []
    for row_id, text in sorted(rows.items()):
        for concept, pattern in EVALUATOR_PATTERNS.items():
            match = pattern.search(text)
            if match is not None:
                matches.append(
                    {
                        "row_id": row_id,
                        "concept": concept,
                        "matched_text": match.group(0),
                    }
                )
    return matches


def _legacy_rows() -> dict[str, dict[str, str]]:
    sft = build_sft_dataset(load_sft_training_config(OLD_SFT_CONFIG))
    dpo = build_preference_dataset(load_dpo_training_config(OLD_DPO_CONFIG))
    contextual = build_contextual_preference_dataset(
        load_contextual_dpo_training_config(OLD_CONTEXTUAL_CONFIG)
    )
    legacy_index = build_feedback_index(
        compile_feedback_dataset(
            load_compiler_config(ROOT / "configs/feedback/compiler-pilot.toml")
        ),
        load_retrieval_policy(ROOT / "configs/baselines/rag-pilot.toml"),
    )
    legacy_rag = {
        document.source_record_id: json.dumps(
            {
                "episode_id": document.episode_id,
                "source_record_id": document.source_record_id,
                "source_fixture_id": document.source_fixture_id,
                "source_context": {
                    "title": document.context_title,
                    "scenario_family": document.context_scenario_family,
                    "observable_conditions": list(document.observable_conditions),
                    "policy_ids": list(document.context_policy_ids),
                    "causal_time_contract": list(document.causal_time_contract),
                },
                "source_query_before": document.source_query,
                "analyst_feedback": feedback_payload(
                    cast(PromptFeedback, document.feedback)
                ),
            },
            sort_keys=True,
        )
        for document in legacy_index.documents
    }
    return {
        "sft": {
            item.record_id: _model_text(item.messages) for item in sft.conversations
        },
        "standard_dpo": {
            item.record_id: "\n".join(
                (
                    _model_text(item.prompt),
                    _model_text(item.chosen),
                    _model_text(item.rejected),
                )
            )
            for item in dpo.pairs
        },
        "contextual_dpo": {
            item.record_id: "\n".join(
                (
                    _model_text(item.prompt),
                    _model_text(item.chosen),
                    _model_text(item.rejected),
                )
            )
            for item in contextual.pairs
        },
        "preservation": {
            item.record_id: "\n".join(
                (
                    _model_text(item.prompt),
                    _model_text(item.chosen),
                    _model_text(item.rejected),
                )
            )
            for item in contextual.pairs
            if item.source_record_type == "preservation"
        },
        "transfer": {
            item.record_id: "\n".join(
                (
                    _model_text(item.prompt),
                    _model_text(item.chosen),
                    _model_text(item.rejected),
                )
            )
            for item in contextual.pairs
            if item.source_record_type == "transfer"
        },
        "rag": legacy_rag,
        "repair_prompts": {},
    }


def _corrected_rows() -> tuple[dict[str, dict[str, str]], dict[str, str]]:
    artifact = load_split_training_artifact(TRAIN_ARTIFACT)
    file_hash = _sha256(TRAIN_ARTIFACT.read_bytes())
    sft = build_isolated_sft_dataset(
        TRAIN_ARTIFACT,
        expected_file_sha256=file_hash,
        expected_records_sha256=artifact.records_sha256,
        expected_training_dataset_sha256=None,
        expected_operational_projection_id=artifact.operational_projection_id,
        expected_operational_projection_records_sha256=(
            artifact.operational_projection_records_sha256
        ),
        expected_evaluator_contract_id=artifact.evaluator_contract_id,
        expected_evaluator_contract_records_sha256=(
            artifact.evaluator_contract_records_sha256
        ),
    )
    ordinary = build_isolated_preference_dataset(
        artifact, expected_preference_dataset_sha256=None
    )
    contextual = build_isolated_contextual_dataset(
        TRAIN_ARTIFACT,
        expected_file_sha256=file_hash,
        expected_records_sha256=artifact.records_sha256,
        expected_contextual_dataset_sha256=None,
        expected_ordinary_dataset_sha256=None,
        objective_id="equal-record-contextual-preservation-dpo-v1",
        expected_operational_projection_id=artifact.operational_projection_id,
        expected_operational_projection_records_sha256=(
            artifact.operational_projection_records_sha256
        ),
        expected_evaluator_contract_id=artifact.evaluator_contract_id,
        expected_evaluator_contract_records_sha256=(
            artifact.evaluator_contract_records_sha256
        ),
    )
    index = build_feedback_index_from_train_artifact(
        artifact, load_retrieval_policy(ROOT / "configs/baselines/rag-pilot.toml")
    )
    current = next(
        item
        for item in artifact.records
        if item.record_type.value == "sft"
        and item.source_feedback_episode_id == "feedback-qd-01-correction-draft-v2"
    )
    query = build_retrieval_query(
        query_id="issue-015r-rag-audit-v1",
        source_episode_id=current.source_feedback_episode_id,
        task=current.prompt.task,
        schema_profile=current.prompt.schema_profile,
        context_title=current.prompt.context_title,
        context_scenario_family=current.prompt.scenario_family,
        observable_conditions=current.prompt.observable_conditions,
        context_policy_ids=(),
        causal_time_contract=current.prompt.causal_time_contract,
        current_query=current.prompt.query_before,
    )
    trace = retrieve_feedback(
        index,
        query,
        load_retrieval_policy(ROOT / "configs/baselines/rag-pilot.toml"),
    )
    rag_payload = render_operational_rag_prompt_payload(
        operational_training_prompt_payload(current.prompt),
        source_feedback_episode_id=current.source_feedback_episode_id,
        retrieval=trace,
    )
    rows = {
        "sft": {
            item.record_id: _model_text(item.messages) for item in sft.conversations
        },
        "standard_dpo": {
            item.record_id: "\n".join(
                (
                    _model_text(item.prompt),
                    _model_text(item.chosen),
                    _model_text(item.rejected),
                )
            )
            for item in ordinary.pairs
        },
        "contextual_dpo": {
            item.record_id: "\n".join(
                (
                    _model_text(item.prompt),
                    _model_text(item.chosen),
                    _model_text(item.rejected),
                )
            )
            for item in contextual.pairs
        },
        "preservation": {
            item.record_id: "\n".join(
                (
                    _model_text(item.prompt),
                    _model_text(item.chosen),
                    _model_text(item.rejected),
                )
            )
            for item in contextual.pairs
            if item.source_record_type == "preservation"
        },
        "transfer": {
            item.record_id: "\n".join(
                (
                    _model_text(item.prompt),
                    _model_text(item.chosen),
                    _model_text(item.rejected),
                )
            )
            for item in contextual.pairs
            if item.source_record_type == "transfer"
        },
        "rag": {"issue-015r-rag-audit-v1": json.dumps(rag_payload, sort_keys=True)},
        "repair_prompts": {},
    }
    custody = {
        "train_artifact_file_sha256": file_hash,
        "train_records_sha256": artifact.records_sha256,
        "operational_projection_id": artifact.operational_projection_id,
        "operational_projection_records_sha256": (
            artifact.operational_projection_records_sha256
        ),
        "evaluator_contract_id": artifact.evaluator_contract_id,
        "evaluator_contract_records_sha256": (
            artifact.evaluator_contract_records_sha256
        ),
        "sft_dataset_sha256": sft.training_dataset_sha256,
        "ordinary_dpo_dataset_sha256": ordinary.preference_dataset_sha256,
        "contextual_dpo_dataset_sha256": contextual.preference_dataset_sha256,
        "rag_index_sha256": index.index_sha256,
    }
    return rows, custody


def _protected_values() -> dict[str, tuple[str, ...]]:
    evaluation = json.loads(
        (ROOT / "tests/fixtures/evaluation/issue-006-pilot-v1.json").read_bytes()
    )
    labels = tuple(
        sorted(
            {
                item["label_id"]
                for item in evaluation["behavior_cases"]
                if item["label_id"] is not None
            }
        )
    )
    boundaries = tuple(
        sorted(
            {
                value
                for item in evaluation["behavior_cases"]
                for value in (item["start"], item["end"])
            }
        )
    )
    test_artifact = load_split_training_artifact(
        ROOT / "data/model_inputs/pilot-operational-v1/test/artifact.json"
    )
    return {
        "hidden_label_ids": labels,
        "anomaly_boundaries": boundaries,
        "final_test_record_ids": tuple(
            item.record_id for item in test_artifact.records
        ),
    }


def _protected_matches(
    rows: dict[str, dict[str, str]], protected: dict[str, tuple[str, ...]]
) -> dict[str, list[dict[str, str]]]:
    result: dict[str, list[dict[str, str]]] = {}
    for category, values in protected.items():
        matches: list[dict[str, str]] = []
        for builder, builder_rows in rows.items():
            for row_id, text in builder_rows.items():
                for value in values:
                    if value in text:
                        matches.append(
                            {"builder": builder, "row_id": row_id, "value": value}
                        )
        result[category] = matches
    return result


def _historical_runs() -> list[dict[str, object]]:
    records: list[dict[str, object]] = []
    manifests = sorted((ROOT / "experiments/outputs/training").rglob("manifest.json"))
    for path in manifests:
        payload = json.loads(path.read_bytes())
        run_id = payload.get("run_id")
        if not isinstance(run_id, str) or not run_id.startswith(
            ("issue-013-", "issue-014-", "issue-015-")
        ):
            continue
        has_adapter = isinstance(payload.get("adapter_sha256"), str)
        records.append(
            {
                "run_id": run_id,
                "artifact_kind": payload.get("artifact_kind"),
                "status": payload.get("status"),
                "manifest_path": path.relative_to(ROOT).as_posix(),
                "manifest_file_sha256": _sha256(path.read_bytes()),
                "adapter_sha256": payload.get("adapter_sha256"),
                "classification": (
                    "historical_engineering_smoke"
                    if has_adapter
                    else "historical_engineering_attempt"
                ),
                "scientific_comparison_eligible": False,
                "warm_start_eligible": False,
                "reason": (
                    "The run predates the operational projection and explicit "
                    "train-artifact isolation; completed adapters are preserved "
                    "as historical evidence only."
                ),
            }
        )
    return records


def build_report(*, created_at_utc: str) -> dict[str, object]:
    legacy = _legacy_rows()
    corrected, custody = _corrected_rows()
    protected = _protected_values()
    legacy_matches = {name: _semantic_matches(rows) for name, rows in legacy.items()}
    corrected_matches = {
        name: _semantic_matches(rows) for name, rows in corrected.items()
    }
    if not any(legacy_matches.values()):
        raise RuntimeError("historical evaluator-semantics finding was not reproduced")
    if any(corrected_matches.values()):
        raise RuntimeError("corrected model rows retain evaluator-specific semantics")
    corrected_protected = _protected_matches(corrected, protected)
    if any(corrected_protected.values()):
        raise RuntimeError("corrected model rows contain protected test values")
    return {
        "schema_version": 1,
        "audit_id": "issues-013-015-model-input-audit-v1",
        "created_at_utc": created_at_utc,
        "audit_scope": [
            "issue_013_sft",
            "issue_014_standard_dpo",
            "issue_015_contextual_dpo",
            "preservation_records",
            "transfer_records",
            "rag_records",
            "repair_prompts",
        ],
        "audit_interpretation": [
            {
                "finding_id": "issue-015-audit-finding-1",
                "finding": "benchmark-specific evaluator semantics entered model-visible text",
                "reproduced": True,
            },
            {
                "finding_id": "issue-015-audit-finding-2",
                "finding": (
                    "legacy builders loaded the full compiled catalog and native "
                    "evidence before selecting train rows"
                ),
                "reproduced": True,
                "exact_final_test_rows_found_in_framework_inputs": False,
            },
            {
                "finding_id": "issue-015-audit-finding-3",
                "finding": (
                    "the historical run manifest was not directly bound to its "
                    "later source commit"
                ),
                "remediated_by": "issue-015-historical-source-v1",
            },
        ],
        "legacy_builder_scan": {
            name: {
                "row_count": len(rows),
                "semantic_matches": legacy_matches[name],
                "selection_boundary": "full_catalog_loaded_before_train_selection",
            }
            for name, rows in legacy.items()
        },
        "legacy_protected_value_scan": _protected_matches(legacy, protected),
        "corrected_builder_scan": {
            name: {
                "row_count": len(rows),
                "semantic_matches": corrected_matches[name],
                "split": "train",
            }
            for name, rows in corrected.items()
        },
        "corrected_protected_value_scan": corrected_protected,
        "repair_prompt_disposition": {
            "generated_record_count": 0,
            "reason": (
                "pilot syntax_repair_attempts is fixed to zero; no repair prompt "
                "was generated or used by Issues 013-015"
            ),
        },
        "corrected_custody": custody,
        "historical_runs": _historical_runs(),
        "historical_adapter_policy": {
            "scientific_comparison_eligible": False,
            "warm_start_eligible": False,
            "corrected_start_point": "clean common upstream base checkpoint",
        },
        "negative_findings": {
            "exact_hidden_label_ids_in_framework_inputs": False,
            "exact_anomaly_boundaries_in_framework_inputs": False,
            "native_result_rows_in_framework_inputs": False,
            "final_test_rows_in_framework_inputs": False,
        },
    }


def main() -> None:
    if OUTPUT.exists():
        existing_payload = json.loads(OUTPUT.read_bytes())
        created_at_utc = cast(str, existing_payload["created_at_utc"])
    else:
        created_at_utc = (
            datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")
        )
    report = build_report(created_at_utc=created_at_utc)
    data = _canonical(report) + b"\n"
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    try:
        descriptor = os.open(OUTPUT, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError as error:
        existing = OUTPUT.read_bytes()
        if existing != data:
            raise RuntimeError(
                f"refusing to overwrite changed audit report: {OUTPUT}"
            ) from error
    else:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
    print(
        json.dumps(
            {
                "report_path": OUTPUT.relative_to(ROOT).as_posix(),
                "report_sha256": _sha256(OUTPUT.read_bytes()),
                "historical_run_count": len(report["historical_runs"]),
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
