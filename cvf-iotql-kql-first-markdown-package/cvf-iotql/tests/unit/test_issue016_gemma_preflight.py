"""Train-only, raw-first tests for the Issue 016 Gemma preflight."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import pytest

from cvf_iotql.baselines import CandidateExecutionResult, NativeEvaluationContext
from cvf_iotql.models import (
    GenerationRequest,
    GenerationResult,
    ModelDescriptor,
    TokenCount,
    load_gemma4_model_config,
)
from cvf_iotql.training.issue016_preflight import (
    Issue016PreflightError,
    ProviderStackEvidence,
    load_issue016_preflight_config,
    load_preflight_prompt,
    measure_provider_stack,
    run_issue016_gemma_preflight,
)
from cvf_iotql.training.manifests import RepositoryIdentity

CONFIG_PATH = Path("configs/evaluation/issue_016_gemma_terminal_preflight_v1.json")
FIXED_NOW = datetime(2026, 7, 19, 10, 0, tzinfo=UTC)
SHORT_QUERY = "IoTTelemetry | take 1"
LONG_QUERY = (
    "IoTTelemetry\n"
    "| where EventTime >= analysis_start and EventTime < analysis_end\n"
    "| project DeviceId, EventTime, Value"
)


def _query_output(query: str) -> str:
    return json.dumps(
        {
            "abstain": False,
            "abstain_reason": None,
            "applicability_rationale": "The operational task is sufficiently specified.",
            "change_summary": ["Returned a candidate query"],
            "revised_query": query,
        },
        sort_keys=True,
        separators=(",", ":"),
    )


ABSTENTION = json.dumps(
    {
        "abstain": True,
        "abstain_reason": "Required operational state is unavailable.",
        "applicability_rationale": "A safe query cannot be produced yet.",
        "change_summary": ["Abstained without KQL"],
        "revised_query": None,
    },
    sort_keys=True,
    separators=(",", ":"),
)


@dataclass
class ExactGemmaMock:
    outputs: list[str]
    requests: list[GenerationRequest] = field(default_factory=list)

    def describe(self) -> ModelDescriptor:
        return load_gemma4_model_config(
            Path("configs/models/gemma4_12b_primary.toml")
        ).descriptor

    def count_tokens(self, request: GenerationRequest) -> TokenCount:
        self.requests.append(request)
        return TokenCount(input_tokens=512)

    def generate(self, request: GenerationRequest) -> GenerationResult:
        final = self.outputs.pop(0)
        return GenerationResult(
            request_id=request.request_id,
            provider_request_id=None,
            raw_response_text=f"<raw>{final}</raw>",
            final_answer_text=final,
            thinking_text=None,
            input_token_count=512,
            output_token_count=100,
            stop_reason="eos_token",
            seed=request.seed,
            candidate_number=request.candidate_number,
            retry_number=request.retry_number,
            decoding=request.decoding,
        )


@dataclass
class RawAwareExecutor:
    output_root: Path
    observed_raw_counts: list[int] = field(default_factory=list)
    queries: list[str] = field(default_factory=list)

    def describe(self) -> NativeEvaluationContext:
        return NativeEvaluationContext(
            evaluator_id="issue-016-preflight-unit-native",
            evaluator_version=1,
            backend_id="synthetic-kusto-unit",
            database="TrainRateUnit",
            analysis_start_utc="2026-01-01T00:00:00Z",
            analysis_end_utc="2026-01-01T00:30:00Z",
            causal_time_policy_id="event-time-half-open-ingestion-cutoff-v1",
            performance_benchmark=False,
            hidden_labels_available_to_model=False,
        )

    def execute(
        self,
        query: str,
        *,
        timeout_seconds: float,
    ) -> CandidateExecutionResult:
        assert timeout_seconds == 30.0
        self.observed_raw_counts.append(
            len(tuple(self.output_root.rglob("*.raw.json")))
        )
        self.queries.append(query)
        return CandidateExecutionResult(
            query_sha256=hashlib.sha256(query.encode()).hexdigest(),
            static_valid=True,
            executed=True,
            backend_request_id=f"unit-request-{len(self.queries)}",
            error_code=None,
            error_message=None,
        )


class FixedProcessor:
    def __init__(self, rendered: str) -> None:
        self.chat_template = "fixed-official-chat-template"
        self._rendered = rendered

    def apply_chat_template(self, *_: object, **__: object) -> str:
        return self._rendered


def _stack() -> ProviderStackEvidence:
    config = load_issue016_preflight_config(CONFIG_PATH)
    prompt = load_preflight_prompt(config)
    packet = json.loads(config.prompt_packet_path.read_bytes())
    record = packet["rendered_train_prompts"]["records"][0]
    rendered = record["model_visible_prompt"]["rendered_prompt"]
    return measure_provider_stack(
        load_gemma4_model_config(config.model_config_path),
        FixedProcessor(rendered),
        prompt.messages,
    )


def _repository() -> RepositoryIdentity:
    return RepositoryIdentity(
        git_commit="1" * 40,
        git_branch="unit-test",
        git_dirty=False,
        git_tree="2" * 40,
        source_tree_sha256="3" * 64,
    )


def test_config_binds_exact_budget_prompt_and_train_artifact() -> None:
    config = load_issue016_preflight_config(CONFIG_PATH)
    prompt = load_preflight_prompt(config)

    assert prompt.record_id == "compiled-preference-43a3f8523d679864f165"
    assert prompt.messages_sha256 == config.prompt_messages_sha256
    assert prompt.train_records_sha256 == config.train_artifact_records_sha256
    assert prompt.source_scenario_family == "device_rate_fleet_aggregation"


def test_prompt_loader_opens_no_validation_or_test_artifact(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = load_issue016_preflight_config(CONFIG_PATH)
    opened: list[str] = []
    original = Path.read_bytes

    def tracked(path: Path) -> bytes:
        opened.append(path.as_posix())
        return original(path)

    monkeypatch.setattr(Path, "read_bytes", tracked)
    load_preflight_prompt(config)

    assert opened == [
        config.prompt_packet_path.as_posix(),
        config.train_artifact_path.as_posix(),
    ]
    assert all("/validation/" not in item and "/test/" not in item for item in opened)


def test_actual_prompt_rendering_hash_matches_approved_packet() -> None:
    config = load_issue016_preflight_config(CONFIG_PATH)
    stack = _stack()

    assert stack.rendered_prompt_sha256 == config.approved_rendered_prompt_sha256
    assert dict(stack.framework_versions)["transformers"]


def test_preflight_records_raw_before_execution_and_recomputes_selection(
    tmp_path: Path,
) -> None:
    config = load_issue016_preflight_config(CONFIG_PATH)
    output_root = tmp_path / "preflight"
    provider = ExactGemmaMock(
        [ABSTENTION, _query_output(LONG_QUERY), _query_output(SHORT_QUERY), "not-json"]
    )
    executor = RawAwareExecutor(output_root)

    outcome = run_issue016_gemma_preflight(
        config,
        run_id="issue-016-terminal-unit-preflight",
        provider=provider,
        stack=_stack(),
        evaluator=executor,
        native_fixture_evidence={
            "hidden_label_artifact_loaded": False,
            "final_test_artifact_loaded": False,
            "performance_benchmark": False,
        },
        repository=_repository(),
        clock=lambda: FIXED_NOW,
        output_root=output_root,
    )

    assert len(outcome.raw_references) == 4
    assert executor.queries == [LONG_QUERY, SHORT_QUERY]
    assert executor.observed_raw_counts == [2, 3]
    assert outcome.selection.selected_candidate_number == 0
    assert outcome.selection.selected_query_sha256 is None
    assert outcome.selection.behavior_evidence_used is False
    custody = json.loads(outcome.custody_record.path.read_bytes())
    assert custody["verification"]["selection_recomputed_identically"] is True
    assert custody["verification"]["final_test_artifact_loaded"] is False
    assert custody["classification"]["scientific_comparison_eligible"] is False
    assert custody["generation_budget"]["candidate_seeds"] == [
        16001,
        16002,
        16003,
        16004,
    ]
    assert [request.seed for request in provider.requests] == [
        16001,
        16002,
        16003,
        16004,
    ]
    assert [request.candidate_number for request in provider.requests] == [0, 1, 2, 3]
    assert len({request.request_id for request in provider.requests}) == 4


def test_preflight_rejects_unapproved_rendering(tmp_path: Path) -> None:
    config = load_issue016_preflight_config(CONFIG_PATH)
    stack = _stack()
    changed = ProviderStackEvidence(
        model_binding_sha256=stack.model_binding_sha256,
        tokenizer_binding_sha256=stack.tokenizer_binding_sha256,
        chat_template_sha256=stack.chat_template_sha256,
        rendered_prompt_sha256="0" * 64,
        quantization_sha256=stack.quantization_sha256,
        framework_versions=stack.framework_versions,
        framework_sha256=stack.framework_sha256,
    )

    with pytest.raises(Issue016PreflightError, match="rendering differs"):
        run_issue016_gemma_preflight(
            config,
            run_id="issue-016-rejected-rendering",
            provider=ExactGemmaMock([ABSTENTION] * 4),
            stack=changed,
            evaluator=RawAwareExecutor(tmp_path),
            native_fixture_evidence={},
            repository=_repository(),
            output_root=tmp_path,
        )
