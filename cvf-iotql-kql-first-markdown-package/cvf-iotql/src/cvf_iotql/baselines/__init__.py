"""Frozen, current-feedback prompt-only, and train-feedback RAG baselines."""

from cvf_iotql.baselines.artifacts import (
    BaselineArtifactError,
    BaselineManifestRecorder,
    LocalBaselineManifestRecorder,
    LocalRawOutputRecorder,
    RawOutputRecorder,
    load_baseline_run_manifest,
    load_raw_generation_artifact,
)
from cvf_iotql.baselines.cases import (
    BaselineCaseError,
    build_baseline_cases,
)
from cvf_iotql.baselines.config import (
    DEFAULT_BASELINE_CONFIG,
    BaselineConfigurationError,
    BaselineGenerationConfig,
    baseline_config_sha256,
    load_baseline_config,
    parse_baseline_config,
)
from cvf_iotql.baselines.evaluator import (
    NativeCandidateEvaluator,
    NativeQueryExecutor,
)
from cvf_iotql.baselines.models import (
    AttemptStatus,
    BaselineAttempt,
    BaselineCase,
    BaselineManifestReference,
    BaselineMethod,
    BaselineRunRecord,
    BaselineSuiteOutput,
    CandidateExecutionError,
    CandidateExecutionResult,
    CandidateExecutor,
    NativeEvaluationContext,
    RawGenerationArtifact,
    RawOutputReference,
)
from cvf_iotql.baselines.prompts import (
    build_generation_request,
    render_operational_rag_prompt_payload,
    render_prompt_payload,
)
from cvf_iotql.baselines.retrieval import (
    build_case_retrieval_query,
    retrieve_for_case,
)
from cvf_iotql.baselines.runner import (
    BaselineRunError,
    run_baseline_case,
    run_baseline_suite,
    run_paired_baselines,
)
from cvf_iotql.baselines.serialization import (
    BaselineSerializationError,
    baseline_run_from_payload,
    baseline_run_json_bytes,
    baseline_run_to_payload,
    raw_artifact_from_payload,
    raw_artifact_json_bytes,
    raw_artifact_to_payload,
)

__all__ = [
    "DEFAULT_BASELINE_CONFIG",
    "AttemptStatus",
    "BaselineArtifactError",
    "BaselineAttempt",
    "BaselineCase",
    "BaselineCaseError",
    "BaselineConfigurationError",
    "BaselineGenerationConfig",
    "BaselineManifestRecorder",
    "BaselineManifestReference",
    "BaselineMethod",
    "BaselineRunError",
    "BaselineRunRecord",
    "BaselineSerializationError",
    "BaselineSuiteOutput",
    "CandidateExecutionError",
    "CandidateExecutionResult",
    "CandidateExecutor",
    "LocalBaselineManifestRecorder",
    "LocalRawOutputRecorder",
    "NativeCandidateEvaluator",
    "NativeEvaluationContext",
    "NativeQueryExecutor",
    "RawGenerationArtifact",
    "RawOutputRecorder",
    "RawOutputReference",
    "baseline_config_sha256",
    "baseline_run_from_payload",
    "baseline_run_json_bytes",
    "baseline_run_to_payload",
    "build_baseline_cases",
    "build_case_retrieval_query",
    "build_generation_request",
    "load_baseline_config",
    "load_baseline_run_manifest",
    "load_raw_generation_artifact",
    "parse_baseline_config",
    "raw_artifact_from_payload",
    "raw_artifact_json_bytes",
    "raw_artifact_to_payload",
    "render_operational_rag_prompt_payload",
    "render_prompt_payload",
    "retrieve_for_case",
    "run_baseline_case",
    "run_baseline_suite",
    "run_paired_baselines",
]
