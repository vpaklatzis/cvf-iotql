"""Train-only Gemma preflight for the Issue 016 terminal-valid selector."""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import re
import shutil
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path, PurePosixPath
from typing import Any, cast

from cvf_iotql.backends.base import DatasetArtifact, IngestionResult
from cvf_iotql.backends.kql.config import KustoSettings
from cvf_iotql.backends.kql.docker import DockerComposeController
from cvf_iotql.backends.kql.execution import KustoBackend
from cvf_iotql.backends.kql.smoke import wait_until_healthy
from cvf_iotql.baselines import (
    AttemptStatus,
    BaselineAttempt,
    BaselineManifestReference,
    BaselineMethod,
    BaselineRunRecord,
    CandidateExecutionResult,
    CandidateExecutor,
    LocalBaselineManifestRecorder,
    LocalRawOutputRecorder,
    LocalTerminalSelectionRecorder,
    NativeCandidateEvaluator,
    RawGenerationArtifact,
    RawOutputReference,
    TerminalCandidateSelectionRecord,
    TerminalSelectionReference,
    load_baseline_run_manifest,
    load_raw_generation_artifact,
    load_terminal_generation_config,
    load_terminal_reranking_policy,
    load_terminal_selection,
    rerank_terminal_baseline_run,
    terminal_selection_json_bytes,
)
from cvf_iotql.compiler import DatasetSplit
from cvf_iotql.generation import (
    ScenarioFamily,
    generate_pilot,
    load_generator_config,
    serialize_telemetry_csv,
)
from cvf_iotql.generation.config import generator_config_sha256
from cvf_iotql.models import (
    ChatMessage,
    ChatRole,
    Gemma4ModelConfig,
    GenerationRequest,
    ModelProvider,
    ModelProviderError,
    StructuredModelOutput,
    StructuredOutputError,
    chat_template_sha256,
    load_gemma4_model_config,
    parse_structured_output,
    require_generation_matches_request,
)
from cvf_iotql.retrieval import RetrievalTrace
from cvf_iotql.training.manifests import (
    RepositoryIdentity,
    WrittenRecord,
    collect_repository_identity,
    write_canonical_record,
)

_SAFE_RUN_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}\Z")
_CONTAINER_ROOT = PurePosixPath("/kustodata/generated/issue-016-terminal")
_COUNT_QUERY = "IoTTelemetry | summarize Rows=count()"
_FRAMEWORK_PACKAGES = (
    "accelerate",
    "bitsandbytes",
    "peft",
    "safetensors",
    "torch",
    "transformers",
    "trl",
)


class Issue016PreflightError(RuntimeError):
    """Raised when preflight custody or immutable artifacts are incomplete."""


@dataclass(frozen=True, slots=True)
class Issue016PreflightConfig:
    """Exact prompt, model, budget, fixture, and custody bindings."""

    preflight_id: str
    preflight_version: int
    model_config_path: Path
    model_config_file_sha256: str
    model_config_resolved_sha256: str
    generation_config_path: Path
    generation_config_file_sha256: str
    generation_config_resolved_sha256: str
    reranking_config_path: Path
    reranking_config_file_sha256: str
    reranking_config_resolved_sha256: str
    prompt_packet_path: Path
    prompt_packet_file_sha256: str
    prompt_record_id: str
    prompt_row_type: str
    prompt_messages_sha256: str
    approved_rendered_prompt_sha256: str
    prompt_selection_policy: str
    train_artifact_path: Path
    train_artifact_file_sha256: str
    train_artifact_records_sha256: str
    fixture_scenario_family: ScenarioFamily
    generator_config_path: Path
    generator_config_file_sha256: str
    generator_config_resolved_sha256: str
    output_root: Path
    config_sha256: str

    def __post_init__(self) -> None:
        if (
            self.preflight_id != "issue-016-gemma-terminal-best-of-four-preflight-v1"
            or self.preflight_version != 1
            or self.prompt_row_type != "feedback_conditioned"
            or self.prompt_selection_policy
            != "lexicographically-first-approved-feedback-conditioned-train-row-v1"
            or self.fixture_scenario_family
            is not ScenarioFamily.DEVICE_RATE_FLEET_AGGREGATION
        ):
            raise ValueError("Issue 016 preflight identity differs")
        for path in (
            self.model_config_path,
            self.generation_config_path,
            self.reranking_config_path,
            self.prompt_packet_path,
            self.train_artifact_path,
            self.generator_config_path,
            self.output_root,
        ):
            _require_relative(path)
        for digest in (
            self.model_config_file_sha256,
            self.model_config_resolved_sha256,
            self.generation_config_file_sha256,
            self.generation_config_resolved_sha256,
            self.reranking_config_file_sha256,
            self.reranking_config_resolved_sha256,
            self.prompt_packet_file_sha256,
            self.prompt_messages_sha256,
            self.approved_rendered_prompt_sha256,
            self.train_artifact_file_sha256,
            self.train_artifact_records_sha256,
            self.generator_config_file_sha256,
            self.generator_config_resolved_sha256,
            self.config_sha256,
        ):
            _require_digest(digest)


@dataclass(frozen=True, slots=True)
class PromptBinding:
    """One approved train-scoped prompt and evaluator-only source custody."""

    record_id: str
    messages: tuple[ChatMessage, ...]
    messages_sha256: str
    approved_rendered_prompt_sha256: str
    source_feedback_episode_id: str
    source_feedback_episode_sha256: str
    source_projection_record_id: str
    source_projection_record_sha256: str
    source_scenario_family: str
    mutation_code: str
    protected_group_ids: tuple[str, ...]
    train_artifact_id: str
    train_artifact_version: int
    train_records_sha256: str


@dataclass(frozen=True, slots=True)
class ProviderStackEvidence:
    """Immutable hashes for the actual local Gemma provider stack."""

    model_binding_sha256: str
    tokenizer_binding_sha256: str
    chat_template_sha256: str
    rendered_prompt_sha256: str
    quantization_sha256: str
    framework_versions: tuple[tuple[str, str], ...]
    framework_sha256: str

    def __post_init__(self) -> None:
        for digest in (
            self.model_binding_sha256,
            self.tokenizer_binding_sha256,
            self.chat_template_sha256,
            self.rendered_prompt_sha256,
            self.quantization_sha256,
            self.framework_sha256,
        ):
            _require_digest(digest)
        if tuple(name for name, _ in self.framework_versions) != _FRAMEWORK_PACKAGES:
            raise ValueError("framework package order differs")


@dataclass(frozen=True, slots=True)
class TrainRateNativeFixture:
    """A query-visible rate-family artifact with no serialized label companion."""

    dataset_id: str
    generator_config_sha256: str
    visible_directory: Path
    dataset: DatasetArtifact
    analysis_start: datetime
    analysis_end: datetime


@dataclass(frozen=True, slots=True)
class TrainRateNativeSession:
    """Disposable Kusto database holding only the train-family telemetry."""

    backend: KustoBackend
    database: str
    fixture: TrainRateNativeFixture
    ingestion: IngestionResult
    observed_rows: int
    container_started_by_session: bool

    def evidence(self) -> dict[str, object]:
        return {
            "fixture_policy_id": "issue-016-query-visible-train-rate-v1",
            "dataset_id": self.fixture.dataset_id,
            "scenario_family": ScenarioFamily.DEVICE_RATE_FLEET_AGGREGATION.value,
            "generator_config_sha256": self.fixture.generator_config_sha256,
            "telemetry_path": self.fixture.dataset.host_path.as_posix(),
            "telemetry_container_path": (
                self.fixture.dataset.container_path.as_posix()
            ),
            "telemetry_sha256": self.fixture.dataset.sha256,
            "expected_rows": self.fixture.dataset.expected_rows,
            "analysis_start_utc": _utc_text(self.fixture.analysis_start),
            "analysis_end_utc": _utc_text(self.fixture.analysis_end),
            "database": self.database,
            "table": self.fixture.dataset.table,
            "ingestion_request_id": self.ingestion.request_id,
            "rows_ingested": self.ingestion.rows_ingested,
            "observed_rows": self.observed_rows,
            "exact_row_count_verified": (
                self.observed_rows == self.fixture.dataset.expected_rows
            ),
            "query_visible_artifact_count": 1,
            "hidden_label_artifact_created": False,
            "hidden_label_artifact_loaded": False,
            "validation_artifact_loaded": False,
            "final_test_artifact_loaded": False,
            "native_result_rows_available_to_model": False,
            "native_result_rows_available_to_selector": False,
            "performance_benchmark": False,
            "container_started_by_session": self.container_started_by_session,
        }


@dataclass(frozen=True, slots=True)
class Issue016PreflightOutcome:
    """Stored run, selection, and custody records for one actual preflight."""

    run: BaselineRunRecord
    run_manifest: BaselineManifestReference
    selection: TerminalCandidateSelectionRecord
    selection_reference: TerminalSelectionReference
    custody_record: WrittenRecord
    raw_references: tuple[RawOutputReference, ...]


def load_issue016_preflight_config(path: Path) -> Issue016PreflightConfig:
    """Load and verify the narrow engineering preflight configuration."""
    _, raw = _load_json(path, label="Issue 016 preflight config")
    expected = {
        "schema_version",
        "preflight_id",
        "preflight_version",
        "model_config_path",
        "model_config_file_sha256",
        "model_config_resolved_sha256",
        "generation_config_path",
        "generation_config_file_sha256",
        "generation_config_resolved_sha256",
        "reranking_config_path",
        "reranking_config_file_sha256",
        "reranking_config_resolved_sha256",
        "prompt_packet_path",
        "prompt_packet_file_sha256",
        "prompt_record_id",
        "prompt_row_type",
        "prompt_messages_sha256",
        "approved_rendered_prompt_sha256",
        "prompt_selection_policy",
        "train_artifact_path",
        "train_artifact_file_sha256",
        "train_artifact_records_sha256",
        "fixture_scenario_family",
        "generator_config_path",
        "generator_config_file_sha256",
        "generator_config_resolved_sha256",
        "output_root",
        "classification",
        "data_custody",
    }
    _require_keys(raw, expected, label="Issue 016 preflight config")
    if raw["schema_version"] != 1:
        raise Issue016PreflightError("preflight schema version differs")
    _require_exact_mapping(
        raw["classification"],
        {
            "engineering_only": True,
            "scientific_comparison_eligible": False,
            "warm_start_eligible": False,
            "research_result": False,
            "performance_benchmark": False,
        },
        label="classification",
    )
    _require_exact_mapping(
        raw["data_custody"],
        {
            "allowed_split": "train",
            "validation_loaded": False,
            "final_test_loaded": False,
            "hidden_labels_serialized": False,
            "hidden_labels_available_to_model": False,
            "behavioral_scoring_used": False,
        },
        label="data_custody",
    )
    try:
        config = Issue016PreflightConfig(
            preflight_id=_text(raw, "preflight_id"),
            preflight_version=_integer(raw, "preflight_version"),
            model_config_path=Path(_text(raw, "model_config_path")),
            model_config_file_sha256=_digest(raw, "model_config_file_sha256"),
            model_config_resolved_sha256=_digest(raw, "model_config_resolved_sha256"),
            generation_config_path=Path(_text(raw, "generation_config_path")),
            generation_config_file_sha256=_digest(raw, "generation_config_file_sha256"),
            generation_config_resolved_sha256=_digest(
                raw, "generation_config_resolved_sha256"
            ),
            reranking_config_path=Path(_text(raw, "reranking_config_path")),
            reranking_config_file_sha256=_digest(raw, "reranking_config_file_sha256"),
            reranking_config_resolved_sha256=_digest(
                raw, "reranking_config_resolved_sha256"
            ),
            prompt_packet_path=Path(_text(raw, "prompt_packet_path")),
            prompt_packet_file_sha256=_digest(raw, "prompt_packet_file_sha256"),
            prompt_record_id=_text(raw, "prompt_record_id"),
            prompt_row_type=_text(raw, "prompt_row_type"),
            prompt_messages_sha256=_digest(raw, "prompt_messages_sha256"),
            approved_rendered_prompt_sha256=_digest(
                raw, "approved_rendered_prompt_sha256"
            ),
            prompt_selection_policy=_text(raw, "prompt_selection_policy"),
            train_artifact_path=Path(_text(raw, "train_artifact_path")),
            train_artifact_file_sha256=_digest(raw, "train_artifact_file_sha256"),
            train_artifact_records_sha256=_digest(raw, "train_artifact_records_sha256"),
            fixture_scenario_family=ScenarioFamily(
                _text(raw, "fixture_scenario_family")
            ),
            generator_config_path=Path(_text(raw, "generator_config_path")),
            generator_config_file_sha256=_digest(raw, "generator_config_file_sha256"),
            generator_config_resolved_sha256=_digest(
                raw, "generator_config_resolved_sha256"
            ),
            output_root=Path(_text(raw, "output_root")),
            config_sha256=hashlib.sha256(_canonical_json_bytes(raw)).hexdigest(),
        )
    except ValueError as error:
        raise Issue016PreflightError(f"invalid preflight config: {error}") from error
    _verify_bound_file(config.model_config_path, config.model_config_file_sha256)
    _verify_bound_file(
        config.generation_config_path, config.generation_config_file_sha256
    )
    _verify_bound_file(
        config.reranking_config_path, config.reranking_config_file_sha256
    )
    _verify_bound_file(config.prompt_packet_path, config.prompt_packet_file_sha256)
    _verify_bound_file(config.train_artifact_path, config.train_artifact_file_sha256)
    _verify_bound_file(
        config.generator_config_path, config.generator_config_file_sha256
    )
    if (
        load_gemma4_model_config(config.model_config_path).config_sha256
        != config.model_config_resolved_sha256
        or load_terminal_generation_config(config.generation_config_path).config_sha256
        != config.generation_config_resolved_sha256
        or load_terminal_reranking_policy(config.reranking_config_path).config_sha256
        != config.reranking_config_resolved_sha256
        or generator_config_sha256(load_generator_config(config.generator_config_path))
        != config.generator_config_resolved_sha256
    ):
        raise Issue016PreflightError("resolved preflight binding differs")
    return config


def load_preflight_prompt(config: Issue016PreflightConfig) -> PromptBinding:
    """Load exactly one precommitted train row without opening protected splits."""
    _, packet = _load_json(config.prompt_packet_path, label="prompt review packet")
    rendered = _mapping(packet.get("rendered_train_prompts"), label="rendered prompts")
    records = _objects(rendered.get("records"), label="rendered prompts records")
    feedback_ids = _texts(
        rendered.get("feedback_conditioned_record_ids"),
        label="feedback conditioned record IDs",
    )
    if next(iter(sorted(feedback_ids)), None) != config.prompt_record_id:
        raise Issue016PreflightError("prompt selection policy no longer resolves")
    matches = [
        item for item in records if item.get("record_id") == config.prompt_record_id
    ]
    if len(matches) != 1:
        raise Issue016PreflightError("selected prompt record is not unique")
    selected = matches[0]
    metadata = _mapping(selected.get("reviewer_metadata"), label="reviewer metadata")
    if metadata.get("row_type") != config.prompt_row_type:
        raise Issue016PreflightError("selected prompt row type differs")
    model_prompt = _mapping(
        selected.get("model_visible_prompt"), label="model-visible prompt"
    )
    message_values = _objects(model_prompt.get("messages"), label="prompt messages")
    messages = tuple(
        ChatMessage(
            role=ChatRole(_text(item, "role")),
            content=_text(item, "content"),
        )
        for item in message_values
    )
    messages_hash = hashlib.sha256(
        _canonical_json_bytes(
            [
                {"content": message.content, "role": message.role.value}
                for message in messages
            ]
        )
    ).hexdigest()
    if messages_hash != config.prompt_messages_sha256:
        raise Issue016PreflightError("selected prompt message hash differs")
    if (
        model_prompt.get("rendered_prompt_sha256")
        != config.approved_rendered_prompt_sha256
    ):
        raise Issue016PreflightError("approved rendered-prompt hash differs")

    _, train = _load_json(config.train_artifact_path, label="train artifact")
    if (
        train.get("split") != DatasetSplit.TRAIN.value
        or train.get("records_sha256") != config.train_artifact_records_sha256
    ):
        raise Issue016PreflightError("train artifact custody differs")
    train_records = _objects(train.get("records"), label="train records")
    train_matches = [
        item
        for item in train_records
        if item.get("record_id") == config.prompt_record_id
    ]
    if len(train_matches) != 1 or train_matches[0].get("split") != "train":
        raise Issue016PreflightError(
            "selected source record is not uniquely train-scoped"
        )
    source = train_matches[0]
    if source.get("prompt_contract") != "feedback_conditioned":
        raise Issue016PreflightError("source prompt contract differs")
    return PromptBinding(
        record_id=config.prompt_record_id,
        messages=messages,
        messages_sha256=messages_hash,
        approved_rendered_prompt_sha256=config.approved_rendered_prompt_sha256,
        source_feedback_episode_id=_text(source, "source_feedback_episode_id"),
        source_feedback_episode_sha256=_digest(
            source, "source_feedback_episode_sha256"
        ),
        source_projection_record_id=_text(source, "projection_record_id"),
        source_projection_record_sha256=_digest(source, "projection_record_sha256"),
        source_scenario_family=_text(source, "source_scenario_family"),
        mutation_code=_text(source, "mutation_code"),
        protected_group_ids=_texts(
            source.get("protected_group_ids"), label="protected group IDs"
        ),
        train_artifact_id=_text(train, "artifact_id"),
        train_artifact_version=_integer(train, "artifact_version"),
        train_records_sha256=_digest(train, "records_sha256"),
    )


def measure_provider_stack(
    config: Gemma4ModelConfig,
    processor: Any,
    messages: Sequence[ChatMessage],
) -> ProviderStackEvidence:
    """Hash the actual processor template, rendering, quantization, and packages."""
    message_payload = [
        {"role": message.role.value, "content": message.content} for message in messages
    ]
    rendered = processor.apply_chat_template(
        message_payload,
        tokenize=False,
        add_generation_prompt=True,
        enable_thinking=False,
    )
    if not isinstance(rendered, str) or not rendered:
        raise Issue016PreflightError("processor returned an empty rendered prompt")
    framework_versions = tuple(
        (name, importlib.metadata.version(name)) for name in _FRAMEWORK_PACKAGES
    )
    model_binding = {
        "model_id": config.model_id,
        "model_revision": config.model_revision,
        "model_config_sha256": config.config_sha256,
    }
    tokenizer_binding = {
        "tokenizer_id": config.processor_id,
        "tokenizer_revision": config.processor_revision,
        "model_config_sha256": config.config_sha256,
    }
    quantization = {
        "load_in_4bit": config.quantization.load_in_4bit,
        "quant_type": config.quantization.quant_type,
        "use_double_quant": config.quantization.use_double_quant,
        "compute_dtype_policy": config.quantization.compute_dtype_policy,
        "quant_storage_policy": config.quantization.quant_storage_policy,
    }
    return ProviderStackEvidence(
        model_binding_sha256=_sha256_json(model_binding),
        tokenizer_binding_sha256=_sha256_json(tokenizer_binding),
        chat_template_sha256=chat_template_sha256(processor),
        rendered_prompt_sha256=hashlib.sha256(rendered.encode("utf-8")).hexdigest(),
        quantization_sha256=_sha256_json(quantization),
        framework_versions=framework_versions,
        framework_sha256=_sha256_json(dict(framework_versions)),
    )


def run_issue016_gemma_preflight(
    config: Issue016PreflightConfig,
    *,
    run_id: str,
    provider: ModelProvider,
    stack: ProviderStackEvidence,
    evaluator: CandidateExecutor,
    native_fixture_evidence: Mapping[str, object],
    repository: RepositoryIdentity | None = None,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    output_root: Path | None = None,
) -> Issue016PreflightOutcome:
    """Generate four raw-first candidates, execute queries, select, and reload."""
    if _SAFE_RUN_ID.fullmatch(run_id) is None:
        raise Issue016PreflightError("run_id is not path-safe")
    identity = repository or collect_repository_identity(require_clean=True)
    if identity.git_dirty is not False:
        raise Issue016PreflightError("preflight requires a clean source commit")
    prompt = load_preflight_prompt(config)
    generation = load_terminal_generation_config(config.generation_config_path)
    policy = load_terminal_reranking_policy(config.reranking_config_path)
    model = provider.describe()
    model_config = load_gemma4_model_config(config.model_config_path)
    if model != model_config.descriptor or model.thinking_enabled:
        raise Issue016PreflightError("provider descriptor differs from pinned Gemma")
    if stack.rendered_prompt_sha256 != prompt.approved_rendered_prompt_sha256:
        raise Issue016PreflightError("actual processor rendering differs from approval")
    processor_identity = getattr(provider, "processor_identity", None)
    if callable(processor_identity):
        observed = processor_identity()
        if observed.chat_template_sha256 != stack.chat_template_sha256:
            raise Issue016PreflightError("provider chat-template hash differs")

    active_output_root = config.output_root if output_root is None else output_root
    raw_recorder = LocalRawOutputRecorder(active_output_root)
    manifest_recorder = LocalBaselineManifestRecorder(active_output_root)
    selection_recorder = LocalTerminalSelectionRecorder(active_output_root)
    attempts: list[BaselineAttempt] = []
    raw_references: list[RawOutputReference] = []
    raw_candidate_references: list[tuple[int, RawOutputReference]] = []
    raw_recorded_before_parse = True
    raw_recorded_before_execution = True
    native_context = evaluator.describe()
    for candidate_number in range(generation.candidate_count):
        request = GenerationRequest(
            request_id=(
                f"{run_id}-{BaselineMethod.FROZEN.value}-{prompt.record_id}-"
                f"c{candidate_number}-r0"
            ),
            messages=prompt.messages,
            response_schema_id=generation.response_schema_id,
            seed=generation.generation_seed + candidate_number,
            candidate_number=candidate_number,
            retry_number=0,
            decoding=generation.decoding,
        )
        counted_tokens: int | None = None
        try:
            counted_tokens = provider.count_tokens(request).input_tokens
            if (
                counted_tokens > generation.max_input_tokens
                or counted_tokens + generation.max_output_tokens
                > model.context_window_tokens
            ):
                raise Issue016PreflightError("input or context token budget exceeded")
            result = provider.generate(request)
        except ModelProviderError as error:
            attempts.append(
                BaselineAttempt(
                    candidate_number=candidate_number,
                    retry_number=0,
                    generation_seed=request.seed,
                    status=AttemptStatus.PROVIDER_ERROR,
                    input_token_count=counted_tokens,
                    raw_output=None,
                    parsed_output=None,
                    parse_error_code=None,
                    parse_error_message=None,
                    provider_error_code=error.code.value,
                    provider_error_message=str(error),
                    execution=None,
                )
            )
            continue
        require_generation_matches_request(result, request)
        if (
            result.input_token_count != counted_tokens
            or result.output_token_count > generation.max_output_tokens
            or result.thinking_text is not None
        ):
            raise Issue016PreflightError("provider result violates frozen budget")
        recorded_at = clock()
        if recorded_at.tzinfo is None or recorded_at.utcoffset() != timedelta(0):
            raise Issue016PreflightError("preflight clock must return UTC")
        raw_artifact = RawGenerationArtifact(
            schema_version=2,
            artifact_kind="raw_model_output",
            recorded_at_utc=_utc_text(recorded_at),
            run_id=run_id,
            method=BaselineMethod.FROZEN,
            case_id=prompt.record_id,
            source_record_id=prompt.record_id,
            source_feedback_episode_id=prompt.source_feedback_episode_id,
            split=DatasetSplit.TRAIN,
            protected_group_ids=prompt.protected_group_ids,
            generation_policy_id=generation.policy_id,
            generation_policy_version=generation.policy_version,
            generation_config_sha256=generation.config_sha256,
            model=model,
            request=request,
            result=result,
            raw_response_sha256=hashlib.sha256(
                result.raw_response_text.encode("utf-8")
            ).hexdigest(),
            retrieval=RetrievalTrace.disabled(),
            native_evaluation=native_context,
            dataset_id=prompt.train_artifact_id,
            dataset_version=prompt.train_artifact_version,
            dataset_records_sha256=prompt.train_records_sha256,
        )
        raw_reference = raw_recorder.record(raw_artifact)
        raw_references.append(raw_reference)
        raw_candidate_references.append((candidate_number, raw_reference))
        raw_path = active_output_root.joinpath(*raw_reference.relative_path.parts)
        if load_raw_generation_artifact(raw_path) != raw_artifact:
            raise Issue016PreflightError("raw artifact failed immediate reload")
        try:
            parsed = parse_structured_output(result.final_answer_text)
        except StructuredOutputError as error:
            attempts.append(
                BaselineAttempt(
                    candidate_number=candidate_number,
                    retry_number=0,
                    generation_seed=request.seed,
                    status=AttemptStatus.PARSE_ERROR,
                    input_token_count=counted_tokens,
                    raw_output=raw_reference,
                    parsed_output=None,
                    parse_error_code=error.code.value,
                    parse_error_message=str(error),
                    provider_error_code=None,
                    provider_error_message=None,
                    execution=None,
                )
            )
            continue
        if parsed.abstain:
            attempts.append(
                _attempt(
                    request,
                    counted_tokens,
                    raw_reference,
                    parsed,
                    status=AttemptStatus.ABSTAINED,
                    execution=None,
                )
            )
            continue
        query = parsed.revised_query
        query_hash = parsed.revised_query_sha256
        if query is None or query_hash is None:
            raise AssertionError("strict non-abstention output lacks a query")
        execution = evaluator.execute(
            query,
            timeout_seconds=generation.execution_timeout_seconds,
        )
        if execution.query_sha256 != query_hash:
            raise Issue016PreflightError("native evaluator query hash differs")
        attempts.append(
            _attempt(
                request,
                counted_tokens,
                raw_reference,
                parsed,
                status=(
                    AttemptStatus.EXECUTED
                    if execution.executed
                    else AttemptStatus.EXECUTION_ERROR
                ),
                execution=execution,
            )
        )

    run = BaselineRunRecord(
        schema_version=2,
        run_id=run_id,
        method=BaselineMethod.FROZEN,
        case_id=prompt.record_id,
        source_record_id=prompt.record_id,
        source_feedback_episode_id=prompt.source_feedback_episode_id,
        dataset_id=prompt.train_artifact_id,
        dataset_version=prompt.train_artifact_version,
        split=DatasetSplit.TRAIN,
        source_scenario_family=prompt.source_scenario_family,
        mutation_code=prompt.mutation_code,
        protected_group_ids=prompt.protected_group_ids,
        generation_policy_id=generation.policy_id,
        generation_policy_version=generation.policy_version,
        generation_config_sha256=generation.config_sha256,
        response_schema_id=generation.response_schema_id,
        generation_seed=generation.generation_seed,
        candidate_count=generation.candidate_count,
        provider_retry_count=generation.provider_retry_count,
        syntax_repair_attempts=generation.syntax_repair_attempts,
        temperature=generation.temperature,
        top_p=generation.top_p,
        do_sample=generation.do_sample,
        max_input_tokens=generation.max_input_tokens,
        max_output_tokens=generation.max_output_tokens,
        thinking_enabled=generation.thinking_enabled,
        execution_timeout_seconds=generation.execution_timeout_seconds,
        selection_policy_id=generation.selection_policy_id,
        selection_order=generation.selection_order,
        model=model,
        attempts=tuple(attempts),
        retrieval=RetrievalTrace.disabled(),
        native_evaluation=native_context,
        dataset_records_sha256=prompt.train_records_sha256,
    )
    run_manifest = manifest_recorder.record(run)
    run_path = active_output_root.joinpath(*run_manifest.relative_path.parts)
    reloaded_run = load_baseline_run_manifest(run_path)
    selection = rerank_terminal_baseline_run(
        reloaded_run,
        source_run_manifest=run_manifest,
        policy=policy,
        created_at=clock(),
    )
    selection_reference = selection_recorder.record(selection)
    selection_path = active_output_root.joinpath(
        *selection_reference.relative_path.parts
    )
    reloaded_selection = load_terminal_selection(selection_path)
    recomputed = rerank_terminal_baseline_run(
        reloaded_run,
        source_run_manifest=run_manifest,
        policy=policy,
        created_at=datetime.fromisoformat(
            selection.created_at_utc.replace("Z", "+00:00")
        ),
    )
    if (
        reloaded_run != run
        or reloaded_selection != selection
        or terminal_selection_json_bytes(recomputed)
        != terminal_selection_json_bytes(selection)
    ):
        raise Issue016PreflightError("saved preflight did not reproduce after reload")

    custody_payload: dict[str, object] = {
        "schema_version": 1,
        "artifact_kind": "issue_016_terminal_gemma_preflight_custody",
        "run_id": run_id,
        "preflight_id": config.preflight_id,
        "preflight_config_sha256": config.config_sha256,
        "repository": _repository_payload(identity),
        "model_stack": _stack_payload(model_config, stack),
        "prompt": {
            "record_id": prompt.record_id,
            "row_type": "feedback_conditioned",
            "selection_policy": config.prompt_selection_policy,
            "messages_sha256": prompt.messages_sha256,
            "approved_rendered_prompt_sha256": (prompt.approved_rendered_prompt_sha256),
            "actual_rendered_prompt_sha256": stack.rendered_prompt_sha256,
            "source_feedback_episode_id": prompt.source_feedback_episode_id,
            "source_feedback_episode_sha256": (prompt.source_feedback_episode_sha256),
            "source_projection_record_id": prompt.source_projection_record_id,
            "source_projection_record_sha256": (prompt.source_projection_record_sha256),
            "source_split": "train",
        },
        "generation_budget": {
            "candidate_count": generation.candidate_count,
            "candidate_seeds": [
                generation.generation_seed + number
                for number in range(generation.candidate_count)
            ],
            "provider_retry_count": generation.provider_retry_count,
            "syntax_repair_attempts": generation.syntax_repair_attempts,
            "max_output_tokens_per_candidate": generation.max_output_tokens,
            "temperature": generation.temperature,
            "top_p": generation.top_p,
            "thinking_enabled": generation.thinking_enabled,
        },
        "native_fixture": dict(native_fixture_evidence),
        "candidate_artifacts": [
            {
                "candidate_number": reference_index,
                "path": reference.relative_path.as_posix(),
                "file_sha256": reference.artifact_sha256,
                "raw_response_sha256": reference.raw_response_sha256,
            }
            for reference_index, reference in raw_candidate_references
        ],
        "run_manifest": {
            "path": run_manifest.relative_path.as_posix(),
            "file_sha256": run_manifest.manifest_sha256,
        },
        "selection": {
            "path": selection_reference.relative_path.as_posix(),
            "file_sha256": selection_reference.file_sha256,
            "run_disposition": selection.run_disposition.value,
            "selected_candidate_id": selection.selected_candidate_id,
            "selected_query_sha256": selection.selected_query_sha256,
            "behavioral_credit_eligible": selection.behavioral_credit_eligible,
            "behavioral_scoring_used": False,
            "sensitivity_references": [
                {
                    "strategy": item.strategy,
                    "candidate_id": item.candidate_id,
                    "query_sha256": item.query_sha256,
                    "terminal_kind": (
                        None if item.terminal_kind is None else item.terminal_kind.value
                    ),
                }
                for item in selection.sensitivity_references
            ],
        },
        "verification": {
            "raw_recorded_before_parse": raw_recorded_before_parse,
            "raw_recorded_before_execution": raw_recorded_before_execution,
            "all_raw_artifacts_reloaded": len(raw_references)
            == sum(item.raw_output is not None for item in attempts),
            "run_reloaded": True,
            "selection_reloaded": True,
            "selection_recomputed_identically": True,
            "parsed_final_answer_only_after_raw_persistence": True,
            "hidden_labels_available_to_model": False,
            "native_result_rows_available_to_selector": False,
            "behavioral_scoring_used": False,
            "validation_artifact_loaded": False,
            "final_test_artifact_loaded": False,
        },
        "classification": {
            "engineering_only": True,
            "scientific_comparison_eligible": False,
            "warm_start_eligible": False,
            "research_result": False,
            "performance_benchmark": False,
        },
    }
    custody_path = active_output_root / run_id / "preflight-custody.json"
    custody_record = write_canonical_record(custody_path, custody_payload)
    return Issue016PreflightOutcome(
        run=run,
        run_manifest=run_manifest,
        selection=selection,
        selection_reference=selection_reference,
        custody_record=custody_record,
        raw_references=tuple(raw_references),
    )


def materialize_train_rate_fixture(
    config: Issue016PreflightConfig,
    *,
    run_id: str,
) -> TrainRateNativeFixture:
    """Serialize only query-visible train-family telemetry for native execution."""
    if _SAFE_RUN_ID.fullmatch(run_id) is None:
        raise Issue016PreflightError("run_id is unsafe for fixture materialization")
    generator = load_generator_config(config.generator_config_path)
    pilot = generate_pilot(generator)
    scenario = next(
        item
        for item in pilot.scenarios
        if item.family is ScenarioFamily.DEVICE_RATE_FLEET_AGGREGATION
    )
    telemetry = tuple(
        sorted(
            scenario.telemetry,
            key=lambda event: (
                event.event_time,
                event.device_id,
                event.metric,
                event.sequence_number,
            ),
        )
    )
    payload = serialize_telemetry_csv(telemetry)
    visible_directory = Path("data/generated/issue-016-terminal") / run_id
    if visible_directory.exists():
        raise Issue016PreflightError(
            f"preflight fixture already exists: {visible_directory}"
        )
    visible_directory.mkdir(parents=True)
    path = visible_directory / "iot_telemetry.csv"
    path.write_bytes(payload)
    return TrainRateNativeFixture(
        dataset_id=f"{pilot.dataset_id}-train-rate",
        generator_config_sha256=pilot.config_sha256,
        visible_directory=visible_directory,
        dataset=DatasetArtifact(
            host_path=path,
            container_path=_CONTAINER_ROOT / run_id / path.name,
            table="IoTTelemetry",
            format="csv",
            mapping_reference="IoTTelemetryCsvMapping",
            expected_rows=len(telemetry),
            sha256=hashlib.sha256(payload).hexdigest(),
        ),
        analysis_start=generator.start_time,
        analysis_end=generator.start_time
        + timedelta(minutes=generator.rate.duration_minutes),
    )


@contextmanager
def managed_train_rate_native_fixture(
    settings: KustoSettings,
    config: Issue016PreflightConfig,
    *,
    run_id: str,
) -> Iterator[TrainRateNativeSession]:
    """Create, verify, and remove one train-family-only native database."""
    fixture = materialize_train_rate_fixture(config, run_id=run_id)
    controller = DockerComposeController(settings)
    backend = KustoBackend(settings)
    database = f"{settings.database[:42]}_i16_{hashlib.sha256(run_id.encode()).hexdigest()[:12]}"
    started = False
    initialized = False
    active_error: BaseException | None = None
    cleanup_errors: list[str] = []
    try:
        controller.ensure_prerequisites(require_eula=True)
        if not backend.healthcheck().healthy:
            controller.up()
            started = True
            wait_until_healthy(
                backend,
                timeout_seconds=settings.startup_timeout_seconds,
                poll_seconds=settings.health_poll_seconds,
                monotonic=time.monotonic,
                sleep=time.sleep,
            )
        backend.initialize(database=database)
        initialized = True
        ingestion = backend.ingest(fixture.dataset, database=database)
        result = backend.execute(_COUNT_QUERY, database=database)
        if len(result.rows) != 1 or set(result.rows[0]) != {"Rows"}:
            raise Issue016PreflightError("native count query shape differs")
        observed = result.rows[0]["Rows"]
        if isinstance(observed, bool) or not isinstance(observed, int):
            raise Issue016PreflightError("native count query is not integral")
        if observed != fixture.dataset.expected_rows:
            raise Issue016PreflightError("native fixture row count differs")
        yield TrainRateNativeSession(
            backend=backend,
            database=database,
            fixture=fixture,
            ingestion=ingestion,
            observed_rows=observed,
            container_started_by_session=started,
        )
    except BaseException as error:
        active_error = error
        raise
    finally:
        if initialized:
            try:
                backend.detach_database(database)
            except Exception as error:
                cleanup_errors.append(
                    f"database detach: {type(error).__name__}: {error}"
                )
        if started:
            try:
                controller.down(remove_volumes=False)
            except Exception as error:
                cleanup_errors.append(
                    f"container shutdown: {type(error).__name__}: {error}"
                )
        try:
            shutil.rmtree(fixture.visible_directory)
        except FileNotFoundError:
            pass
        except OSError as error:
            cleanup_errors.append(f"fixture removal: {type(error).__name__}: {error}")
        if cleanup_errors and active_error is None:
            raise Issue016PreflightError("; ".join(cleanup_errors))


def build_native_evaluator(session: TrainRateNativeSession) -> NativeCandidateEvaluator:
    """Build the fixed-time correctness evaluator for one managed session."""
    return NativeCandidateEvaluator(
        session.backend,
        backend_id="kusto-emulator-v1",
        database=session.database,
        analysis_start=session.fixture.analysis_start,
        analysis_end=session.fixture.analysis_end,
    )


def _attempt(
    request: GenerationRequest,
    input_tokens: int,
    raw_reference: RawOutputReference,
    parsed: StructuredModelOutput,
    *,
    status: AttemptStatus,
    execution: CandidateExecutionResult | None,
) -> BaselineAttempt:
    return BaselineAttempt(
        candidate_number=request.candidate_number,
        retry_number=request.retry_number,
        generation_seed=request.seed,
        status=status,
        input_token_count=input_tokens,
        raw_output=raw_reference,
        parsed_output=parsed,
        parse_error_code=None,
        parse_error_message=None,
        provider_error_code=None,
        provider_error_message=None,
        execution=execution,
    )


def _repository_payload(identity: RepositoryIdentity) -> dict[str, object]:
    return {
        "git_commit": identity.git_commit,
        "git_branch": identity.git_branch,
        "git_dirty": identity.git_dirty,
        "git_tree": identity.git_tree,
        "source_tree_sha256": identity.source_tree_sha256,
    }


def _stack_payload(
    config: Gemma4ModelConfig,
    stack: ProviderStackEvidence,
) -> dict[str, object]:
    return {
        "provider_id": config.provider_id,
        "model_id": config.model_id,
        "model_revision": config.model_revision,
        "model_binding_sha256": stack.model_binding_sha256,
        "tokenizer_id": config.processor_id,
        "tokenizer_revision": config.processor_revision,
        "tokenizer_binding_sha256": stack.tokenizer_binding_sha256,
        "chat_template_sha256": stack.chat_template_sha256,
        "rendered_prompt_sha256": stack.rendered_prompt_sha256,
        "thinking_enabled": config.thinking_enabled,
        "quantization_sha256": stack.quantization_sha256,
        "framework_versions": dict(stack.framework_versions),
        "framework_sha256": stack.framework_sha256,
    }


def _utc_text(value: datetime) -> str:
    return value.isoformat().replace("+00:00", "Z")


def _sha256_json(value: object) -> str:
    return hashlib.sha256(_canonical_json_bytes(value)).hexdigest()


def _canonical_json_bytes(value: object) -> bytes:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")


def _load_json(path: Path, *, label: str) -> tuple[bytes, Mapping[str, object]]:
    try:
        data = path.read_bytes()
        value = json.loads(data)
    except (OSError, json.JSONDecodeError) as error:
        raise Issue016PreflightError(f"cannot load {label}: {error}") from error
    return data, _mapping(value, label=label)


def _mapping(value: object, *, label: str) -> Mapping[str, object]:
    if not isinstance(value, Mapping) or any(not isinstance(key, str) for key in value):
        raise Issue016PreflightError(f"{label} must be an object")
    return cast(Mapping[str, object], value)


def _objects(value: object, *, label: str) -> tuple[Mapping[str, object], ...]:
    if not isinstance(value, list):
        raise Issue016PreflightError(f"{label} must be a list")
    return tuple(_mapping(item, label=f"{label}[]") for item in value)


def _texts(value: object, *, label: str) -> tuple[str, ...]:
    if not isinstance(value, list) or any(
        not isinstance(item, str) or not item for item in value
    ):
        raise Issue016PreflightError(f"{label} must contain text")
    return tuple(cast(list[str], value))


def _text(value: Mapping[str, object], key: str) -> str:
    item = value.get(key)
    if not isinstance(item, str) or not item:
        raise Issue016PreflightError(f"{key} must be non-empty text")
    return item


def _integer(value: Mapping[str, object], key: str) -> int:
    item = value.get(key)
    if isinstance(item, bool) or not isinstance(item, int):
        raise Issue016PreflightError(f"{key} must be an integer")
    return item


def _digest(value: Mapping[str, object], key: str) -> str:
    item = _text(value, key)
    _require_digest(item)
    return item


def _require_digest(value: str) -> None:
    if re.fullmatch(r"[a-f0-9]{64}", value) is None:
        raise ValueError("expected a SHA-256 digest")


def _require_relative(path: Path) -> None:
    if path.is_absolute() or ".." in path.parts or path == Path("."):
        raise ValueError("path must be a repository-relative child")


def _require_keys(
    value: Mapping[str, object],
    expected: set[str],
    *,
    label: str,
) -> None:
    if set(value) != expected:
        raise Issue016PreflightError(f"{label} keys differ")


def _require_exact_mapping(
    value: object,
    expected: Mapping[str, object],
    *,
    label: str,
) -> None:
    if _mapping(value, label=label) != expected:
        raise Issue016PreflightError(f"{label} differs")


def _verify_bound_file(path: Path, expected_sha256: str) -> None:
    try:
        observed = hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError as error:
        raise Issue016PreflightError(
            f"cannot read bound file {path}: {error}"
        ) from error
    if observed != expected_sha256:
        raise Issue016PreflightError(f"bound file hash differs: {path}")
