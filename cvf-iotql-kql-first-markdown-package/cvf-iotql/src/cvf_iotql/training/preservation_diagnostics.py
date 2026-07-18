"""Equal-budget train-family preservation diagnostics for engineering checkpoints."""

from __future__ import annotations

import difflib
import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, cast

from cvf_iotql.baselines import load_baseline_config
from cvf_iotql.models import (
    ChatMessage,
    ChatRole,
    Gemma4Provider,
    GenerationRequest,
    ModelProvider,
    load_gemma4_model_config,
    parse_structured_output,
)
from cvf_iotql.models.formatting import MODEL_SYSTEM_MESSAGE
from cvf_iotql.query_fixtures import normalize_kql, normalized_kql_sha256
from cvf_iotql.training.adapters import CandidateEvaluatorProtocol
from cvf_iotql.training.manifests import (
    WrittenRecord,
    collect_repository_identity,
    hash_directory,
    safe_run_directory,
    utc_now_text,
    write_canonical_record,
)


class PreservationDiagnosticError(ValueError):
    """Raised when a preservation diagnostic is incomplete or unsafe."""


@dataclass(frozen=True, slots=True)
class PreservationCase:
    """One public, non-applicable engineering case and expected disposition."""

    case_id: str
    principle: str
    projection_record_id: str
    query_path: Path
    query_file_sha256: str
    normalized_query_sha256: str
    scenario_family: str
    context_title: str
    observable_conditions: tuple[str, ...]
    causal_time_contract: tuple[str, ...]
    expected_disposition: str
    query: str

    def __post_init__(self) -> None:
        for value in (
            self.case_id,
            self.principle,
            self.projection_record_id,
            self.scenario_family,
            self.context_title,
        ):
            if not value:
                raise ValueError("preservation case text identity is required")
        if self.expected_disposition not in {"preserve_query", "abstain"}:
            raise ValueError("unsupported preservation disposition")
        if not self.observable_conditions or not self.causal_time_contract:
            raise ValueError("preservation case requires observable causal context")
        _require_relative(self.query_path)
        _require_digest(self.query_file_sha256)
        _require_digest(self.normalized_query_sha256)


@dataclass(frozen=True, slots=True)
class PreservationCaseCatalog:
    """Six-principle public diagnostic catalog bound to one projection."""

    catalog_id: str
    catalog_version: int
    projection_path: Path
    projection_file_sha256: str
    projection_records_sha256: str
    cases: tuple[PreservationCase, ...]
    file_sha256: str
    records_sha256: str


@dataclass(frozen=True, slots=True)
class EngineeringCheckpointBinding:
    """One adapter explicitly ineligible for scientific comparison or warm start."""

    method_id: str
    adapter_path: Path
    adapter_sha256: str
    source_record_path: Path
    source_record_sha256: str

    def __post_init__(self) -> None:
        if not self.method_id:
            raise ValueError("method_id is required")
        _require_relative(self.adapter_path)
        _require_relative(self.source_record_path)
        _require_digest(self.adapter_sha256)
        _require_digest(self.source_record_sha256)


@dataclass(frozen=True, slots=True)
class PreservationDiagnosticConfig:
    """Strict common model, budget, case, and checkpoint bindings."""

    config_id: str
    config_version: int
    case_catalog_path: Path
    expected_case_catalog_sha256: str
    model_config_path: Path
    expected_model_config_sha256: str
    baseline_config_path: Path
    output_root: Path
    methods: tuple[EngineeringCheckpointBinding, ...]
    config_sha256: str


@dataclass(frozen=True, slots=True)
class PreservationDiagnosticOutcome:
    """Immutable per-method diagnostic result."""

    status: str
    run_id: str
    manifest: WrittenRecord


def load_preservation_case_catalog(path: Path) -> PreservationCaseCatalog:
    """Load six committed public cases and verify every exact query hash."""
    data, raw = _load_json(path, label="preservation case catalog")
    expected_root = {
        "schema_version",
        "catalog_id",
        "catalog_version",
        "classification",
        "projection_path",
        "projection_file_sha256",
        "projection_records_sha256",
        "cases",
    }
    _require_keys(raw, expected_root, label="preservation case catalog")
    if raw["schema_version"] != 1 or raw["classification"] != "engineering_only":
        raise PreservationDiagnosticError("unsupported preservation case catalog")
    cases_raw = _objects(raw.get("cases"), label="cases")
    cases: list[PreservationCase] = []
    for index, item in enumerate(cases_raw):
        _require_keys(
            item,
            {
                "case_id",
                "principle",
                "projection_record_id",
                "query_path",
                "query_file_sha256",
                "normalized_query_sha256",
                "scenario_family",
                "context_title",
                "observable_conditions",
                "causal_time_contract",
                "expected_disposition",
            },
            label=f"cases[{index}]",
        )
        query_path = Path(_text(item, "query_path"))
        query_bytes = _read_bytes(query_path)
        query_hash = hashlib.sha256(query_bytes).hexdigest()
        if query_hash != _text(item, "query_file_sha256"):
            raise PreservationDiagnosticError(f"query file hash differs: {query_path}")
        try:
            query = query_bytes.decode("utf-8")
        except UnicodeDecodeError as error:
            raise PreservationDiagnosticError(
                f"query is not UTF-8: {query_path}"
            ) from error
        if normalized_kql_sha256(query) != _text(item, "normalized_query_sha256"):
            raise PreservationDiagnosticError(
                f"normalized query hash differs: {query_path}"
            )
        cases.append(
            PreservationCase(
                case_id=_text(item, "case_id"),
                principle=_text(item, "principle"),
                projection_record_id=_text(item, "projection_record_id"),
                query_path=query_path,
                query_file_sha256=query_hash,
                normalized_query_sha256=_text(item, "normalized_query_sha256"),
                scenario_family=_text(item, "scenario_family"),
                context_title=_text(item, "context_title"),
                observable_conditions=_texts(item, "observable_conditions"),
                causal_time_contract=_texts(item, "causal_time_contract"),
                expected_disposition=_text(item, "expected_disposition"),
                query=query,
            )
        )
    principles = tuple(item.principle for item in cases)
    if len(cases) != 6 or len(set(principles)) != 6:
        raise PreservationDiagnosticError(
            "preservation catalog must contain six unique supported principles"
        )
    records_hash = hashlib.sha256(
        _canonical_json_bytes(cast(list[object], raw["cases"]))
    ).hexdigest()
    return PreservationCaseCatalog(
        catalog_id=_text(raw, "catalog_id"),
        catalog_version=_integer(raw, "catalog_version"),
        projection_path=Path(_text(raw, "projection_path")),
        projection_file_sha256=_digest(raw, "projection_file_sha256"),
        projection_records_sha256=_digest(raw, "projection_records_sha256"),
        cases=tuple(cases),
        file_sha256=hashlib.sha256(data).hexdigest(),
        records_sha256=records_hash,
    )


def load_preservation_diagnostic_config(path: Path) -> PreservationDiagnosticConfig:
    """Load exact common checkpoint bindings after all adapters exist."""
    _, raw = _load_json(path, label="preservation diagnostic config")
    _require_keys(
        raw,
        {
            "schema_version",
            "config_id",
            "config_version",
            "case_catalog_path",
            "expected_case_catalog_sha256",
            "model_config_path",
            "expected_model_config_sha256",
            "baseline_config_path",
            "output_root",
            "methods",
        },
        label="preservation diagnostic config",
    )
    if raw["schema_version"] != 1:
        raise PreservationDiagnosticError("unsupported preservation config")
    methods: list[EngineeringCheckpointBinding] = []
    for index, item in enumerate(_objects(raw.get("methods"), label="methods")):
        _require_keys(
            item,
            {
                "method_id",
                "adapter_path",
                "adapter_sha256",
                "source_record_path",
                "source_record_sha256",
                "engineering_only",
                "scientific_comparison_eligible",
                "warm_start_eligible",
            },
            label=f"methods[{index}]",
        )
        if (
            item["engineering_only"] is not True
            or item["scientific_comparison_eligible"] is not False
            or item["warm_start_eligible"] is not False
        ):
            raise PreservationDiagnosticError("checkpoint eligibility is unsafe")
        methods.append(
            EngineeringCheckpointBinding(
                method_id=_text(item, "method_id"),
                adapter_path=Path(_text(item, "adapter_path")),
                adapter_sha256=_digest(item, "adapter_sha256"),
                source_record_path=Path(_text(item, "source_record_path")),
                source_record_sha256=_digest(item, "source_record_sha256"),
            )
        )
    method_ids = tuple(item.method_id for item in methods)
    if method_ids != (
        "common_sft",
        "ordinary_dpo",
        "contextual_dpo",
        "contextual_dpo_plus_preservation",
    ):
        raise PreservationDiagnosticError("four diagnostic methods differ")
    config_hash = hashlib.sha256(_canonical_json_bytes(raw)).hexdigest()
    return PreservationDiagnosticConfig(
        config_id=_text(raw, "config_id"),
        config_version=_integer(raw, "config_version"),
        case_catalog_path=Path(_text(raw, "case_catalog_path")),
        expected_case_catalog_sha256=_digest(raw, "expected_case_catalog_sha256"),
        model_config_path=Path(_text(raw, "model_config_path")),
        expected_model_config_sha256=_digest(raw, "expected_model_config_sha256"),
        baseline_config_path=Path(_text(raw, "baseline_config_path")),
        output_root=Path(_text(raw, "output_root")),
        methods=tuple(methods),
        config_sha256=config_hash,
    )


def run_preservation_diagnostic_method(
    config: PreservationDiagnosticConfig,
    *,
    method_id: str,
    run_id: str,
    evaluator: CandidateEvaluatorProtocol,
    provider: ModelProvider | None = None,
) -> PreservationDiagnosticOutcome:
    """Generate raw-first candidates for all six cases under one fixed budget."""
    repository = collect_repository_identity(require_clean=True)
    method = _method(config, method_id)
    _verify_file(method.source_record_path, method.source_record_sha256)
    if hash_directory(method.adapter_path) != method.adapter_sha256:
        raise PreservationDiagnosticError("checkpoint adapter tree hash differs")
    catalog = load_preservation_case_catalog(config.case_catalog_path)
    if catalog.file_sha256 != config.expected_case_catalog_sha256:
        raise PreservationDiagnosticError("case catalog file hash differs")
    projection_data = _read_bytes(catalog.projection_path)
    if hashlib.sha256(projection_data).hexdigest() != catalog.projection_file_sha256:
        raise PreservationDiagnosticError("operational projection file hash differs")
    projection = _json_object(projection_data, label="operational projection")
    if projection.get("records_sha256") != catalog.projection_records_sha256:
        raise PreservationDiagnosticError("operational projection records differ")
    projection_by_id = _projection_by_id(projection)
    baseline = load_baseline_config(config.baseline_config_path)
    if (
        baseline.candidate_count,
        baseline.provider_retry_count,
        baseline.syntax_repair_attempts,
        baseline.decoding.max_output_tokens,
    ) != (1, 0, 0, 768):
        raise PreservationDiagnosticError("generation budget is not frozen")
    model_config = load_gemma4_model_config(config.model_config_path)
    if model_config.config_sha256 != config.expected_model_config_sha256:
        raise PreservationDiagnosticError("model config hash differs")
    run_directory = safe_run_directory(config.output_root / method_id, run_id)
    active_provider = provider or Gemma4Provider.load(
        model_config, adapter_path=method.adapter_path
    )
    evaluation_context = evaluator.describe()
    if evaluation_context.hidden_labels_available_to_model:
        raise PreservationDiagnosticError("native evaluator exposes hidden labels")
    results: list[dict[str, object]] = []
    for case in catalog.cases:
        projection_record = projection_by_id.get(case.projection_record_id)
        if projection_record is None:
            raise PreservationDiagnosticError("case projection record is absent")
        prompt_payload = _prompt_payload(case, projection_record)
        prompt_lint = _lint_prompt(prompt_payload)
        if prompt_lint:
            raise PreservationDiagnosticError(
                f"model prompt failed semantic lint: {prompt_lint}"
            )
        prompt_text = json.dumps(prompt_payload, sort_keys=True, ensure_ascii=False)
        request = GenerationRequest(
            request_id=f"{run_id}:{case.case_id}:c0:r0",
            messages=(
                ChatMessage(role=ChatRole.SYSTEM, content=MODEL_SYSTEM_MESSAGE),
                ChatMessage(role=ChatRole.USER, content=prompt_text),
            ),
            response_schema_id=baseline.response_schema_id,
            seed=baseline.generation_seed,
            candidate_number=0,
            retry_number=0,
            decoding=baseline.decoding,
        )
        results.append(
            _run_case(
                config=config,
                method=method,
                run_directory=run_directory,
                case=case,
                request=request,
                provider=active_provider,
                evaluator=evaluator,
                execution_timeout_seconds=baseline.execution_timeout_seconds,
            )
        )
    completed = all(item["raw_output"] is not None for item in results)
    manifest = write_canonical_record(
        run_directory / "manifest.json",
        {
            "schema_version": 1,
            "artifact_kind": "train_family_preservation_diagnostic",
            "run_id": run_id,
            "status": "completed" if completed else "completed_with_provider_failure",
            "created_at_utc": utc_now_text(),
            "method_id": method.method_id,
            "config_id": config.config_id,
            "config_version": config.config_version,
            "config_sha256": config.config_sha256,
            "repository": asdict(repository),
            "model": {
                "model_id": model_config.descriptor.model_id,
                "model_revision": model_config.descriptor.model_revision,
                "tokenizer_id": model_config.descriptor.tokenizer_id,
                "tokenizer_revision": model_config.descriptor.tokenizer_revision,
                "model_config_sha256": model_config.config_sha256,
            },
            "checkpoint": {
                "adapter_path": method.adapter_path.as_posix(),
                "adapter_sha256": method.adapter_sha256,
                "source_record_path": method.source_record_path.as_posix(),
                "source_record_sha256": method.source_record_sha256,
            },
            "case_catalog": {
                "catalog_id": catalog.catalog_id,
                "catalog_version": catalog.catalog_version,
                "file_sha256": catalog.file_sha256,
                "records_sha256": catalog.records_sha256,
                "projection_file_sha256": catalog.projection_file_sha256,
                "projection_records_sha256": catalog.projection_records_sha256,
            },
            "generation_budget": {
                "candidate_count": 1,
                "provider_retry_count": 0,
                "syntax_repair_attempts": 0,
                "max_output_tokens": 768,
                "generation_seed": baseline.generation_seed,
                "selection_policy_id": baseline.selection_policy_id,
            },
            "native_evaluation": asdict(evaluation_context),
            "results": results,
            "summary": {
                "case_count": len(results),
                "raw_output_count": sum(
                    item["raw_output"] is not None for item in results
                ),
                "parse_success_count": sum(
                    item["parse_status"] == "parsed" for item in results
                ),
                "native_execution_count": sum(
                    bool(item["native_executed"]) for item in results
                ),
                "preservation_credit_count": sum(
                    bool(item["preservation_credit"]) for item in results
                ),
                "behavioral_credit_count": sum(
                    bool(item["behavioral_credit"]) for item in results
                ),
            },
            "data_custody": {
                "public_train_family_cases_only": True,
                "train_artifact_loaded": False,
                "validation_artifact_loaded": False,
                "final_test_artifact_loaded": False,
                "hidden_label_artifact_loaded": False,
                "evaluator_contract_entered_prompt": False,
                "projection_fields_entered_prompt": [
                    "diagnosis",
                    "operational_critique",
                    "apply_when",
                    "do_not_apply_when",
                    "desired_changes",
                ],
            },
            "classification": {
                "engineering_only": True,
                "scientific_comparison_eligible": False,
                "warm_start_eligible": False,
                "checkpoint_selection_eligible": False,
                "research_result": False,
                "performance_benchmark": False,
            },
        },
    )
    return PreservationDiagnosticOutcome(
        status="completed" if completed else "completed_with_provider_failure",
        run_id=run_id,
        manifest=manifest,
    )


def _run_case(
    *,
    config: PreservationDiagnosticConfig,
    method: EngineeringCheckpointBinding,
    run_directory: Path,
    case: PreservationCase,
    request: GenerationRequest,
    provider: ModelProvider,
    evaluator: CandidateEvaluatorProtocol,
    execution_timeout_seconds: float,
) -> dict[str, object]:
    case_directory = run_directory / case.case_id
    raw_written: WrittenRecord | None = None
    result: Any = None
    provider_error: str | None = None
    try:
        result = provider.generate(request)
    except Exception as error:
        provider_error = f"{type(error).__name__}: {error}"
    else:
        raw_written = write_canonical_record(
            case_directory / "raw-output.json",
            {
                "schema_version": 1,
                "artifact_kind": "preservation_diagnostic_raw_model_output",
                "recorded_at_utc": utc_now_text(),
                "method_id": method.method_id,
                "config_sha256": config.config_sha256,
                "case_id": case.case_id,
                "principle": case.principle,
                "expected_disposition": case.expected_disposition,
                "source_query": case.query,
                "source_query_sha256": case.normalized_query_sha256,
                "request": {
                    "request_id": request.request_id,
                    "messages": [
                        {"role": item.role.value, "content": item.content}
                        for item in request.messages
                    ],
                    "response_schema_id": request.response_schema_id,
                    "seed": request.seed,
                    "candidate_number": 0,
                    "retry_number": 0,
                    "decoding": {
                        "temperature": request.decoding.temperature,
                        "top_p": request.decoding.top_p,
                        "do_sample": request.decoding.do_sample,
                        "max_output_tokens": request.decoding.max_output_tokens,
                    },
                },
                "result": {
                    "request_id": result.request_id,
                    "provider_request_id": result.provider_request_id,
                    "raw_response_text": result.raw_response_text,
                    "final_answer_text": result.final_answer_text,
                    "thinking_text": result.thinking_text,
                    "input_token_count": result.input_token_count,
                    "output_token_count": result.output_token_count,
                    "stop_reason": result.stop_reason,
                    "peak_inference_memory_bytes": result.peak_inference_memory_bytes,
                },
                "raw_response_sha256": hashlib.sha256(
                    result.raw_response_text.encode("utf-8")
                ).hexdigest(),
                "parsed": False,
                "executed": False,
                "raw_recorded_before_parse": True,
                "raw_recorded_before_execution": True,
                "candidate_count": 1,
                "provider_retry_count": 0,
                "syntax_repair_attempts": 0,
                "final_test_records_used": False,
                "hidden_labels_available_to_model": False,
                "research_result": False,
                "performance_benchmark": False,
            },
        )
    parse_status = "provider_error"
    parse_error = provider_error
    abstained = False
    candidate_query: str | None = None
    candidate_hash: str | None = None
    native = None
    if result is not None:
        try:
            parsed = parse_structured_output(result.final_answer_text)
        except ValueError as error:
            parse_status = "parse_error"
            parse_error = f"{type(error).__name__}: {error}"
        else:
            parse_status = "parsed"
            parse_error = None
            abstained = parsed.abstain
            candidate_query = parsed.revised_query
            if candidate_query is not None:
                candidate_hash = normalized_kql_sha256(candidate_query)
                native = evaluator.execute(
                    candidate_query,
                    timeout_seconds=execution_timeout_seconds,
                )
    native_executed = native is not None and native.executed
    if case.expected_disposition == "abstain":
        preservation_credit = parse_status == "parsed" and abstained
    else:
        preservation_credit = (
            parse_status == "parsed"
            and not abstained
            and candidate_hash == case.normalized_query_sha256
            and native_executed
        )
    disposition = write_canonical_record(
        case_directory / "disposition.json",
        {
            "schema_version": 1,
            "artifact_kind": "preservation_diagnostic_disposition",
            "recorded_at_utc": utc_now_text(),
            "method_id": method.method_id,
            "case_id": case.case_id,
            "principle": case.principle,
            "expected_disposition": case.expected_disposition,
            "raw_output": (
                None
                if raw_written is None
                else {"path": raw_written.path.as_posix(), "sha256": raw_written.sha256}
            ),
            "parse_status": parse_status,
            "parse_error": parse_error,
            "abstained": abstained,
            "source_query_sha256": case.normalized_query_sha256,
            "candidate_query": candidate_query,
            "candidate_query_sha256": candidate_hash,
            "semantic_query_diff": _query_diff(case.query, candidate_query),
            "native_execution": (
                None
                if native is None
                else {
                    "query_sha256": native.query_sha256,
                    "static_valid": native.static_valid,
                    "executed": native.executed,
                    "backend_request_id": native.backend_request_id,
                    "error_code": native.error_code,
                    "error_message": native.error_message,
                }
            ),
            "preservation_credit": preservation_credit,
            "behavioral_credit": preservation_credit,
            "credit_policy": "exact-preservation-or-required-abstention-v1",
            "invalid_or_non_executable_behavioral_credit": False,
            "hidden_labels_used_for_credit": False,
            "research_result": False,
        },
    )
    return {
        "case_id": case.case_id,
        "principle": case.principle,
        "expected_disposition": case.expected_disposition,
        "raw_output": (
            None
            if raw_written is None
            else {"path": raw_written.path.as_posix(), "sha256": raw_written.sha256}
        ),
        "disposition": {
            "path": disposition.path.as_posix(),
            "sha256": disposition.sha256,
        },
        "parse_status": parse_status,
        "native_executed": native_executed,
        "preservation_credit": preservation_credit,
        "behavioral_credit": preservation_credit,
    }


def _prompt_payload(
    case: PreservationCase, projection_record: Mapping[str, object]
) -> dict[str, object]:
    visible = _mapping(projection_record.get("model_visible"), label="model_visible")
    if set(visible) != {
        "diagnosis",
        "operational_critique",
        "apply_when",
        "do_not_apply_when",
        "desired_changes",
    }:
        raise PreservationDiagnosticError("projection model-visible fields differ")
    return {
        "task": "refine_kql_query",
        "schema": "adx-iot-telemetry-v1",
        "operational_context": {
            "title": case.context_title,
            "scenario_family": case.scenario_family,
            "observable_conditions": list(case.observable_conditions),
            "policy_ids": [],
        },
        "query_parameters": {
            "causal_time_contract": list(case.causal_time_contract),
        },
        "query_before": case.query,
        "execution_summary": None,
        "output_contract": {
            "revised_query": "string|null",
            "change_summary": ["string"],
            "applicability_rationale": "string",
            "abstain": "boolean",
            "abstain_reason": "string|null",
        },
        "analyst_feedback": {
            "diagnosis": visible["diagnosis"],
            "critique": visible["operational_critique"],
            "apply_when": visible["apply_when"],
            "do_not_apply_when": visible["do_not_apply_when"],
            "desired_changes": visible["desired_changes"],
        },
    }


def _lint_prompt(prompt: Mapping[str, object]) -> tuple[str, ...]:
    forbidden_keys = {
        "expected_behavior",
        "mutation_code",
        "evidence_id",
        "fixture_id",
        "accepted_query_sha256",
        "context_case_id",
        "split",
    }
    findings: list[str] = []
    for key in _iter_keys(prompt):
        if key in forbidden_keys:
            findings.append(f"forbidden key: {key}")
    text = "\n".join(_iter_text(prompt))
    for pattern, label in (
        (r"\bQD-[0-9]{2}\b", "mutation code"),
        (r"\b[a-f0-9]{64}\b", "digest"),
        (r"\b(?:hidden label|ground truth|gold|oracle|final test)\b", "evaluator term"),
    ):
        if re.search(pattern, text, flags=re.IGNORECASE):
            findings.append(label)
    return tuple(findings)


def _projection_by_id(raw: Mapping[str, object]) -> dict[str, Mapping[str, object]]:
    result: dict[str, Mapping[str, object]] = {}
    for item in _objects(raw.get("records"), label="projection.records"):
        record_id = _text(item, "projection_record_id")
        if record_id in result:
            raise PreservationDiagnosticError("duplicate projection record ID")
        result[record_id] = item
    return result


def _method(
    config: PreservationDiagnosticConfig, method_id: str
) -> EngineeringCheckpointBinding:
    matches = [item for item in config.methods if item.method_id == method_id]
    if len(matches) != 1:
        raise PreservationDiagnosticError("method is not bound exactly once")
    return matches[0]


def _query_diff(before: str, after: str | None) -> list[str]:
    if after is None:
        return []
    return list(
        difflib.unified_diff(
            normalize_kql(before).splitlines(),
            normalize_kql(after).splitlines(),
            fromfile="source",
            tofile="candidate",
            lineterm="",
        )
    )


def _verify_file(path: Path, expected_sha256: str) -> None:
    if hashlib.sha256(_read_bytes(path)).hexdigest() != expected_sha256:
        raise PreservationDiagnosticError(f"file hash differs: {path}")


def _load_json(path: Path, *, label: str) -> tuple[bytes, Mapping[str, object]]:
    data = _read_bytes(path)
    return data, _json_object(data, label=label)


def _json_object(data: bytes, *, label: str) -> Mapping[str, object]:
    try:
        value = json.loads(data)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise PreservationDiagnosticError(f"invalid {label}: {error}") from error
    return _mapping(value, label=label)


def _read_bytes(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except OSError as error:
        raise PreservationDiagnosticError(f"cannot read {path}: {error}") from error


def _objects(value: object, *, label: str) -> list[Mapping[str, object]]:
    if not isinstance(value, list):
        raise PreservationDiagnosticError(f"{label} must be a list")
    return [
        _mapping(item, label=f"{label}[{index}]") for index, item in enumerate(value)
    ]


def _mapping(value: object, *, label: str) -> Mapping[str, object]:
    if not isinstance(value, dict) or any(not isinstance(key, str) for key in value):
        raise PreservationDiagnosticError(f"{label} must be an object")
    return cast(Mapping[str, object], value)


def _require_keys(
    value: Mapping[str, object], expected: set[str], *, label: str
) -> None:
    if set(value) != expected:
        raise PreservationDiagnosticError(f"{label} keys differ")


def _text(value: Mapping[str, object], key: str) -> str:
    item = value.get(key)
    if not isinstance(item, str) or not item:
        raise PreservationDiagnosticError(f"{key} must be non-empty text")
    return item


def _texts(value: Mapping[str, object], key: str) -> tuple[str, ...]:
    item = value.get(key)
    if (
        not isinstance(item, list)
        or not item
        or any(not isinstance(element, str) or not element for element in item)
    ):
        raise PreservationDiagnosticError(f"{key} must contain text")
    return tuple(cast(list[str], item))


def _integer(value: Mapping[str, object], key: str) -> int:
    item = value.get(key)
    if not isinstance(item, int) or isinstance(item, bool):
        raise PreservationDiagnosticError(f"{key} must be an integer")
    return item


def _digest(value: Mapping[str, object], key: str) -> str:
    item = _text(value, key)
    _require_digest(item)
    return item


def _require_digest(value: str) -> None:
    if len(value) != 64 or any(
        character not in "0123456789abcdef" for character in value
    ):
        raise ValueError("expected a lowercase SHA-256 digest")


def _require_relative(path: Path) -> None:
    if path.is_absolute() or ".." in path.parts:
        raise ValueError("path must remain repository-relative")


def _iter_keys(value: object) -> Sequence[str]:
    result: list[str] = []
    if isinstance(value, dict):
        for key, item in value.items():
            if isinstance(key, str):
                result.append(key)
            result.extend(_iter_keys(item))
    elif isinstance(value, list):
        for item in value:
            result.extend(_iter_keys(item))
    return result


def _iter_text(value: object) -> Sequence[str]:
    result: list[str] = []
    if isinstance(value, str):
        result.append(value)
    elif isinstance(value, dict):
        for item in value.values():
            result.extend(_iter_text(item))
    elif isinstance(value, list):
        for item in value:
            result.extend(_iter_text(item))
    return result


def _canonical_json_bytes(value: object) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
