"""Raw-first model-free SFT gate tests without Docker, Kusto, or a model."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path

import pytest

from cvf_iotql.backends.base import QueryResult, ValidationResult
from cvf_iotql.evaluation import CausalAuditRecord
from cvf_iotql.models import parse_structured_output
from cvf_iotql.training import (
    SFTGateError,
    evaluate_sft_gate_candidate,
    hash_directory,
    load_sft_gate_candidate,
    load_sft_gate_resources,
)


class _Backend:
    def __init__(self, result: QueryResult) -> None:
        self.result = result
        self.queries: list[str] = []

    def validate(self, query: str) -> ValidationResult:
        self.queries.append(query)
        return ValidationResult(valid=True)

    def execute(
        self,
        query: str,
        *,
        database: str | None = None,
        timeout_seconds: float | None = None,
        analysis_start: datetime | None = None,
        analysis_end: datetime | None = None,
    ) -> QueryResult:
        assert database == "synthetic_gate"
        assert timeout_seconds == 30.0
        assert analysis_start is not None and analysis_end is not None
        self.queries.append(query)
        return self.result


def _write_candidate_pair(
    root: Path,
    *,
    final_answer: str | None = None,
) -> Path:
    resources = load_sft_gate_resources()
    system, user, chosen = resources.source.messages
    answer = chosen.content if final_answer is None else final_answer
    parsed = parse_structured_output(chosen.content)
    assert parsed.revised_query_sha256 is not None
    adapter = root / "adapter"
    adapter.mkdir(parents=True)
    (adapter / "adapter_model.safetensors").write_bytes(b"synthetic-adapter")
    adapter_hash = hash_directory(adapter)
    request_id = "unit-gate:adapter-verification:c0:r0"
    raw_response = answer + "<end_of_turn>"
    raw = {
        "schema_version": 1,
        "artifact_kind": "adapter_raw_model_output",
        "recorded_at_utc": "2026-07-17T12:00:00Z",
        "run_id": "unit-gate",
        "adapter_path": adapter.as_posix(),
        "adapter_sha256": adapter_hash,
        "model": {
            "model_id": resources.config.expected_model_id,
            "model_revision": resources.config.expected_model_revision,
        },
        "model_config_sha256": resources.config.expected_model_config_sha256,
        "processor_identity": {
            "chat_template_sha256": "a" * 64,
            "vocabulary_size": 262_144,
        },
        "training_dataset_sha256": resources.dataset.training_dataset_sha256,
        "source_record_id": resources.source.record_id,
        "source_split": "train",
        "request": {
            "request_id": request_id,
            "messages": [
                {"role": "system", "content": system.content},
                {"role": "user", "content": user.content},
            ],
            "response_schema_id": resources.baseline.response_schema_id,
            "seed": resources.baseline.generation_seed,
            "candidate_number": 0,
            "retry_number": 0,
            "decoding": {
                "temperature": resources.baseline.temperature,
                "top_p": resources.baseline.top_p,
                "do_sample": resources.baseline.do_sample,
                "max_output_tokens": resources.baseline.max_output_tokens,
            },
        },
        "result": {
            "request_id": request_id,
            "raw_response_text": raw_response,
            "final_answer_text": answer,
        },
        "raw_response_sha256": hashlib.sha256(raw_response.encode()).hexdigest(),
        "planned_native_evaluation": None,
        "parsed": False,
        "executed": False,
    }
    output = root / "verification" / "raw-output.json"
    output.parent.mkdir(parents=True)
    output.write_text(
        json.dumps(raw, sort_keys=True, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    raw_file_hash = hashlib.sha256(output.read_bytes()).hexdigest()
    verification = {
        "schema_version": 1,
        "artifact_kind": "adapter_verification",
        "status": "static_valid_not_executed",
        "adapter_sha256": adapter_hash,
        "training_dataset_sha256": resources.dataset.training_dataset_sha256,
        "source_record_id": resources.source.record_id,
        "query_sha256": parsed.revised_query_sha256,
        "raw_output": {"path": output.as_posix(), "sha256": raw_file_hash},
        "execution": None,
        "native_evaluation": None,
        "raw_recorded_before_parse": True,
        "raw_recorded_before_execution": True,
        "hidden_labels_available_to_model": False,
    }
    output.with_name("verification.json").write_text(
        json.dumps(verification, sort_keys=True, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    return output


def _passed_audit() -> CausalAuditRecord:
    config = load_sft_gate_resources().config
    return CausalAuditRecord(
        analysis_start=config.analysis_start,
        analysis_end=config.analysis_end,
        earliest_perturbation_time=config.analysis_end.replace(minute=31),
        baseline_causal_sha256="a" * 64,
        perturbed_causal_sha256="a" * 64,
        baseline_retrospective_sha256="b" * 64,
        perturbed_retrospective_sha256="c" * 64,
        causal_result_unchanged=True,
        retrospective_control_changed=True,
        passed=True,
    )


def test_candidate_requires_immutable_strict_unexecuted_pair(tmp_path: Path) -> None:
    resources = load_sft_gate_resources()
    raw_path = _write_candidate_pair(tmp_path)

    candidate = load_sft_gate_candidate(resources, raw_path)

    assert candidate.query_text == resources.reference_fixture.artifact.query_text
    assert candidate.query_sha256 == resources.config.canonical_reference_query_sha256
    raw_text = raw_path.read_text(encoding="utf-8")
    assert all(
        label.label_id not in raw_text for label in resources.pilot.hidden_labels
    )


def test_candidate_does_not_strip_markdown_fences(tmp_path: Path) -> None:
    resources = load_sft_gate_resources()
    chosen = resources.source.messages[2].content
    raw_path = _write_candidate_pair(
        tmp_path,
        final_answer=f"```json\n{chosen}\n```",
    )

    with pytest.raises(SFTGateError, match="strict structured output failed"):
        load_sft_gate_candidate(resources, raw_path)


def test_candidate_rejects_tampered_raw_reference(tmp_path: Path) -> None:
    resources = load_sft_gate_resources()
    raw_path = _write_candidate_pair(tmp_path)
    verification_path = raw_path.with_name("verification.json")
    verification = json.loads(verification_path.read_text(encoding="utf-8"))
    verification["raw_output"]["sha256"] = "0" * 64
    verification_path.write_text(json.dumps(verification) + "\n", encoding="utf-8")

    with pytest.raises(SFTGateError, match="raw reference is inconsistent"):
        load_sft_gate_candidate(resources, raw_path)


def test_model_free_candidate_receives_frozen_interval_behavior(tmp_path: Path) -> None:
    resources = load_sft_gate_resources()
    candidate = load_sft_gate_candidate(resources, _write_candidate_pair(tmp_path))
    expected = resources.expectations.outputs_by_fixture_id[
        resources.reference_fixture.fixture_id
    ]
    backend = _Backend(
        QueryResult(
            columns=resources.expectations.output_columns,
            rows=tuple(row.as_native_mapping() for row in expected.rows),
            request_id="unit-native-gate",
        )
    )

    record = evaluate_sft_gate_candidate(
        resources,
        candidate,
        backend=backend,
        database="synthetic_gate",
        causal_audit=_passed_audit(),
    )

    assert record.behavioral_credit_eligible
    assert record.behavior_correct
    assert record.correction_success is True
    assert record.interval_metrics is not None
    assert record.interval_metrics.interval_precision == 1.0
    assert record.interval_metrics.interval_recall == 1.0
    assert record.interval_metrics.duplicate_alert_count == 0
    assert all(case.correct for case in record.contextual_assessment.cases)
