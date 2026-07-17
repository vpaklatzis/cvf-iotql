"""Strict offline bindings for the primary 12B SFT development gate."""

from __future__ import annotations

import hashlib
import json
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Final, cast

from cvf_iotql.baselines import BaselineGenerationConfig, load_baseline_config
from cvf_iotql.domain._validation import require_half_open_interval, require_non_empty
from cvf_iotql.evaluation import EvaluationPolicy, load_evaluation_policy
from cvf_iotql.generation import (
    GeneratedPilot,
    GeneratorConfig,
    ScenarioFamily,
    generate_pilot,
    generator_config_sha256,
    load_generator_config,
)
from cvf_iotql.models import (
    GEMMA4_12B_ID,
    GEMMA4_12B_REVISION,
    MODEL_OUTPUT_CONFORMANCE_POLICY_ID,
    model_system_message_sha256,
)
from cvf_iotql.query_fixtures import (
    CANONICAL_QUERY_BY_ID,
    CanonicalQueryFixture,
    Issue006Expectations,
    load_issue006_expectations,
    validate_expectations_against_pilot,
)
from cvf_iotql.training.config import SFTTrainingConfig, load_sft_training_config
from cvf_iotql.training.datasets import build_sft_dataset
from cvf_iotql.training.models import SFTConversation, SFTDataset

DEFAULT_SFT_GATE_CONFIG: Final = Path("configs/evaluation/gemma4_12b_sft_gate.toml")


class SFTGateConfigurationError(ValueError):
    """Raised when a development gate binding is incomplete or stale."""


@dataclass(frozen=True, slots=True)
class SFTDevelopmentGateConfig:
    """Hash-bound identities and no-leakage controls for one gate run."""

    schema_version: int
    gate_id: str
    gate_version: int
    training_config_path: Path
    expected_training_config_sha256: str
    expected_model_id: str
    expected_model_revision: str
    expected_model_config_sha256: str
    expected_training_seed: int
    expected_source_records_sha256: str
    expected_training_dataset_sha256: str
    source_record_id: str
    source_feedback_episode_id: str
    source_scenario_family: ScenarioFamily
    mutation_code: str
    output_conformance_policy_id: str
    system_message_sha256: str
    baseline_policy_path: Path
    expected_baseline_policy_sha256: str
    candidate_count: int
    provider_retry_count: int
    syntax_repair_attempts: int
    selection_policy_id: str
    generator_config_path: Path
    expected_generator_config_sha256: str
    expected_dataset_id: str
    expectations_path: Path
    expected_expectations_file_sha256: str
    evaluation_policy_path: Path
    expected_evaluation_policy_sha256: str
    canonical_reference_fixture_id: str
    canonical_reference_query_sha256: str
    analysis_start: datetime
    analysis_end: datetime
    behavior_case_ids: tuple[str, ...]
    final_test_records_allowed: bool
    hidden_labels_available_to_model: bool
    config_sha256: str

    def __post_init__(self) -> None:
        if self.schema_version != 1 or self.gate_version != 1:
            raise ValueError("SFT development gate schema and version must be 1")
        if self.gate_id != "gemma4-12b-sft-development-gate-v1":
            raise ValueError("unsupported SFT development gate identity")
        for field_name in (
            "expected_training_config_sha256",
            "expected_model_config_sha256",
            "expected_source_records_sha256",
            "expected_training_dataset_sha256",
            "system_message_sha256",
            "expected_baseline_policy_sha256",
            "expected_generator_config_sha256",
            "expected_expectations_file_sha256",
            "expected_evaluation_policy_sha256",
            "canonical_reference_query_sha256",
            "config_sha256",
        ):
            _require_digest(getattr(self, field_name), field_name=field_name)
        for field_name in (
            "source_record_id",
            "source_feedback_episode_id",
            "mutation_code",
            "output_conformance_policy_id",
            "selection_policy_id",
            "expected_dataset_id",
            "canonical_reference_fixture_id",
        ):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        for field_name in (
            "training_config_path",
            "baseline_policy_path",
            "generator_config_path",
            "expectations_path",
            "evaluation_policy_path",
        ):
            _require_repository_relative(
                getattr(self, field_name), field_name=field_name
            )
        if (self.expected_model_id, self.expected_model_revision) != (
            GEMMA4_12B_ID,
            GEMMA4_12B_REVISION,
        ):
            raise ValueError("gate must bind the pinned primary Gemma 4 12B target")
        if self.expected_training_seed < 0:
            raise ValueError("expected_training_seed must be non-negative")
        if (
            self.source_scenario_family
            is not ScenarioFamily.DEVICE_RATE_FLEET_AGGREGATION
        ):
            raise ValueError("gate must remain on the D-022 train scenario family")
        if self.mutation_code != "QD-02":
            raise ValueError("gate must remain bound to the QD-02 source episode")
        if self.output_conformance_policy_id != MODEL_OUTPUT_CONFORMANCE_POLICY_ID:
            raise ValueError("output-conformance policy differs from shared code")
        if self.system_message_sha256 != model_system_message_sha256():
            raise ValueError("system message hash differs from shared code")
        if (
            self.candidate_count,
            self.provider_retry_count,
            self.syntax_repair_attempts,
            self.selection_policy_id,
        ) != (1, 0, 0, "single-candidate-no-rerank-v1"):
            raise ValueError("gate must retain the frozen sole-candidate policy")
        require_half_open_interval(
            self.analysis_start,
            self.analysis_end,
            start_name="analysis_start",
            end_name="analysis_end",
        )
        required_cases = (
            "case-rate-intended-v1",
            "case-rate-normal-device-v1",
            "case-rate-preservation-device-v1",
        )
        if self.behavior_case_ids != required_cases:
            raise ValueError("gate must retain all three ordered rate behavior cases")
        if self.final_test_records_allowed or self.hidden_labels_available_to_model:
            raise ValueError("gate cannot expose final-test records or hidden labels")


@dataclass(frozen=True, slots=True)
class SFTGateResources:
    """Resolved offline resources proven to match one gate configuration."""

    config: SFTDevelopmentGateConfig
    training: SFTTrainingConfig
    dataset: SFTDataset
    source: SFTConversation
    baseline: BaselineGenerationConfig
    generator: GeneratorConfig
    pilot: GeneratedPilot
    expectations: Issue006Expectations
    evaluation_policy: EvaluationPolicy
    reference_fixture: CanonicalQueryFixture


_EXPECTED_KEYS = {
    "schema_version",
    "gate_id",
    "gate_version",
    "training_config_path",
    "expected_training_config_sha256",
    "expected_model_id",
    "expected_model_revision",
    "expected_model_config_sha256",
    "expected_training_seed",
    "expected_source_records_sha256",
    "expected_training_dataset_sha256",
    "source_record_id",
    "source_feedback_episode_id",
    "source_scenario_family",
    "mutation_code",
    "output_conformance_policy_id",
    "system_message_sha256",
    "baseline_policy_path",
    "expected_baseline_policy_sha256",
    "candidate_count",
    "provider_retry_count",
    "syntax_repair_attempts",
    "selection_policy_id",
    "generator_config_path",
    "expected_generator_config_sha256",
    "expected_dataset_id",
    "expectations_path",
    "expected_expectations_file_sha256",
    "evaluation_policy_path",
    "expected_evaluation_policy_sha256",
    "canonical_reference_fixture_id",
    "canonical_reference_query_sha256",
    "analysis_start",
    "analysis_end",
    "behavior_case_ids",
    "final_test_records_allowed",
    "hidden_labels_available_to_model",
}


def load_sft_gate_config(
    path: Path = DEFAULT_SFT_GATE_CONFIG,
) -> SFTDevelopmentGateConfig:
    """Load one strict gate configuration without model or Kusto contact."""
    try:
        data = path.read_bytes()
    except FileNotFoundError as error:
        raise SFTGateConfigurationError(
            f"SFT gate config does not exist: {path}"
        ) from error
    except OSError as error:
        raise SFTGateConfigurationError(
            f"cannot read SFT gate config: {error}"
        ) from error
    return parse_sft_gate_config(data)


def parse_sft_gate_config(data: bytes) -> SFTDevelopmentGateConfig:
    """Parse and canonically hash one strict gate TOML document."""
    try:
        decoded = tomllib.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise SFTGateConfigurationError(f"invalid SFT gate TOML: {error}") from error
    raw = _mapping(decoded, location="root")
    if set(raw) != _EXPECTED_KEYS:
        missing = sorted(_EXPECTED_KEYS - set(raw))
        extra = sorted(set(raw) - _EXPECTED_KEYS)
        raise SFTGateConfigurationError(
            f"SFT gate keys differ: missing={missing}, extra={extra}"
        )
    resolved = {key: raw[key] for key in sorted(_EXPECTED_KEYS)}
    config_hash = hashlib.sha256(_canonical_json_bytes(resolved)).hexdigest()
    try:
        return SFTDevelopmentGateConfig(
            schema_version=_integer(raw, "schema_version"),
            gate_id=_string(raw, "gate_id"),
            gate_version=_integer(raw, "gate_version"),
            training_config_path=Path(_string(raw, "training_config_path")),
            expected_training_config_sha256=_string(
                raw, "expected_training_config_sha256"
            ),
            expected_model_id=_string(raw, "expected_model_id"),
            expected_model_revision=_string(raw, "expected_model_revision"),
            expected_model_config_sha256=_string(raw, "expected_model_config_sha256"),
            expected_training_seed=_integer(raw, "expected_training_seed"),
            expected_source_records_sha256=_string(
                raw, "expected_source_records_sha256"
            ),
            expected_training_dataset_sha256=_string(
                raw, "expected_training_dataset_sha256"
            ),
            source_record_id=_string(raw, "source_record_id"),
            source_feedback_episode_id=_string(raw, "source_feedback_episode_id"),
            source_scenario_family=ScenarioFamily(
                _string(raw, "source_scenario_family")
            ),
            mutation_code=_string(raw, "mutation_code"),
            output_conformance_policy_id=_string(raw, "output_conformance_policy_id"),
            system_message_sha256=_string(raw, "system_message_sha256"),
            baseline_policy_path=Path(_string(raw, "baseline_policy_path")),
            expected_baseline_policy_sha256=_string(
                raw, "expected_baseline_policy_sha256"
            ),
            candidate_count=_integer(raw, "candidate_count"),
            provider_retry_count=_integer(raw, "provider_retry_count"),
            syntax_repair_attempts=_integer(raw, "syntax_repair_attempts"),
            selection_policy_id=_string(raw, "selection_policy_id"),
            generator_config_path=Path(_string(raw, "generator_config_path")),
            expected_generator_config_sha256=_string(
                raw, "expected_generator_config_sha256"
            ),
            expected_dataset_id=_string(raw, "expected_dataset_id"),
            expectations_path=Path(_string(raw, "expectations_path")),
            expected_expectations_file_sha256=_string(
                raw, "expected_expectations_file_sha256"
            ),
            evaluation_policy_path=Path(_string(raw, "evaluation_policy_path")),
            expected_evaluation_policy_sha256=_string(
                raw, "expected_evaluation_policy_sha256"
            ),
            canonical_reference_fixture_id=_string(
                raw, "canonical_reference_fixture_id"
            ),
            canonical_reference_query_sha256=_string(
                raw, "canonical_reference_query_sha256"
            ),
            analysis_start=_utc_datetime(_string(raw, "analysis_start")),
            analysis_end=_utc_datetime(_string(raw, "analysis_end")),
            behavior_case_ids=_strings(raw, "behavior_case_ids"),
            final_test_records_allowed=_boolean(raw, "final_test_records_allowed"),
            hidden_labels_available_to_model=_boolean(
                raw, "hidden_labels_available_to_model"
            ),
            config_sha256=config_hash,
        )
    except ValueError as error:
        raise SFTGateConfigurationError(f"invalid SFT gate config: {error}") from error


def load_sft_gate_resources(
    path: Path = DEFAULT_SFT_GATE_CONFIG,
) -> SFTGateResources:
    """Resolve and cross-check every frozen resource without external contact."""
    config = load_sft_gate_config(path)
    training = load_sft_training_config(config.training_config_path)
    if training.config_sha256 != config.expected_training_config_sha256:
        raise SFTGateConfigurationError("training configuration hash differs from gate")
    if (
        training.model.model_id,
        training.model.model_revision,
        training.model.config_sha256,
        training.seed,
    ) != (
        config.expected_model_id,
        config.expected_model_revision,
        config.expected_model_config_sha256,
        config.expected_training_seed,
    ):
        raise SFTGateConfigurationError("model or training seed differs from gate")
    dataset = build_sft_dataset(training)
    if (
        dataset.source_records_sha256,
        dataset.training_dataset_sha256,
    ) != (
        config.expected_source_records_sha256,
        config.expected_training_dataset_sha256,
    ):
        raise SFTGateConfigurationError(
            "compiled or projected dataset differs from gate"
        )
    sources = tuple(
        item
        for item in dataset.conversations
        if item.record_id == config.source_record_id
    )
    if len(sources) != 1:
        raise SFTGateConfigurationError(
            "gate source record is not uniquely train-visible"
        )
    source = sources[0]
    if (
        source.source_feedback_episode_id,
        source.source_scenario_family,
        source.mutation_code,
    ) != (
        config.source_feedback_episode_id,
        config.source_scenario_family.value,
        config.mutation_code,
    ):
        raise SFTGateConfigurationError("gate source provenance differs from SFT data")

    baseline = load_baseline_config(config.baseline_policy_path)
    if baseline.config_sha256 != config.expected_baseline_policy_sha256:
        raise SFTGateConfigurationError("baseline generation policy differs from gate")
    if (
        baseline.candidate_count,
        baseline.provider_retry_count,
        baseline.syntax_repair_attempts,
        baseline.selection_policy_id,
    ) != (
        config.candidate_count,
        config.provider_retry_count,
        config.syntax_repair_attempts,
        config.selection_policy_id,
    ):
        raise SFTGateConfigurationError("generation attempt policy differs from gate")

    generator = load_generator_config(config.generator_config_path)
    if generator_config_sha256(generator) != config.expected_generator_config_sha256:
        raise SFTGateConfigurationError("generator configuration differs from gate")
    pilot = generate_pilot(generator)
    if pilot.dataset_id != config.expected_dataset_id:
        raise SFTGateConfigurationError("generated dataset identity differs from gate")

    if (
        _file_sha256(config.expectations_path)
        != config.expected_expectations_file_sha256
    ):
        raise SFTGateConfigurationError("expectations file hash differs from gate")
    expectations = load_issue006_expectations(config.expectations_path)
    validate_expectations_against_pilot(expectations, pilot)
    if (
        expectations.dataset_id,
        expectations.generator_config_sha256,
        expectations.analysis_start,
        expectations.analysis_end,
    ) != (
        config.expected_dataset_id,
        config.expected_generator_config_sha256,
        config.analysis_start,
        config.analysis_end,
    ):
        raise SFTGateConfigurationError("native expectations differ from gate")
    cases = expectations.cases_by_id
    if any(case_id not in cases for case_id in config.behavior_case_ids):
        raise SFTGateConfigurationError("gate references an unknown behavior case")
    if any(
        cases[case_id].scenario_family is not config.source_scenario_family
        for case_id in config.behavior_case_ids
    ):
        raise SFTGateConfigurationError("gate behavior case belongs to another split")

    evaluation_policy = load_evaluation_policy(config.evaluation_policy_path)
    if evaluation_policy.config_sha256 != config.expected_evaluation_policy_sha256:
        raise SFTGateConfigurationError("evaluation policy differs from gate")
    try:
        reference = CANONICAL_QUERY_BY_ID[config.canonical_reference_fixture_id]
    except KeyError as error:
        raise SFTGateConfigurationError(
            "canonical reference fixture is unknown"
        ) from error
    if (
        reference.scenario_family is not config.source_scenario_family
        or reference.normalized_source_sha256 != config.canonical_reference_query_sha256
    ):
        raise SFTGateConfigurationError("canonical reference fixture differs from gate")
    return SFTGateResources(
        config=config,
        training=training,
        dataset=dataset,
        source=source,
        baseline=baseline,
        generator=generator,
        pilot=pilot,
        expectations=expectations,
        evaluation_policy=evaluation_policy,
        reference_fixture=reference,
    )


def _canonical_json_bytes(value: object) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


def _mapping(value: object, *, location: str) -> Mapping[str, object]:
    if not isinstance(value, dict) or any(not isinstance(key, str) for key in value):
        raise SFTGateConfigurationError(f"{location} must be a TOML table")
    return cast(Mapping[str, object], value)


def _string(raw: Mapping[str, object], key: str) -> str:
    value = raw[key]
    if not isinstance(value, str) or not value.strip():
        raise SFTGateConfigurationError(f"{key} must be non-empty text")
    return value


def _strings(raw: Mapping[str, object], key: str) -> tuple[str, ...]:
    value = raw[key]
    if not isinstance(value, list) or not value:
        raise SFTGateConfigurationError(f"{key} must be a non-empty list")
    if any(not isinstance(item, str) or not item.strip() for item in value):
        raise SFTGateConfigurationError(f"{key} must contain non-empty text")
    result = tuple(cast(list[str], value))
    if len(set(result)) != len(result):
        raise SFTGateConfigurationError(f"{key} must contain unique values")
    return result


def _integer(raw: Mapping[str, object], key: str) -> int:
    value = raw[key]
    if isinstance(value, bool) or not isinstance(value, int):
        raise SFTGateConfigurationError(f"{key} must be an integer")
    return value


def _boolean(raw: Mapping[str, object], key: str) -> bool:
    value = raw[key]
    if not isinstance(value, bool):
        raise SFTGateConfigurationError(f"{key} must be a boolean")
    return value


def _utc_datetime(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise SFTGateConfigurationError(f"invalid UTC datetime: {error}") from error
    if parsed.utcoffset() != UTC.utcoffset(parsed):
        raise SFTGateConfigurationError("gate datetimes must use UTC")
    return parsed


def _file_sha256(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError as error:
        raise SFTGateConfigurationError(
            f"cannot hash gate resource {path}: {error}"
        ) from error


def _require_repository_relative(path: Path, *, field_name: str) -> None:
    if path.is_absolute() or ".." in path.parts or not path.parts:
        raise ValueError(f"{field_name} must be a repository-relative path")


def _require_digest(value: str, *, field_name: str) -> None:
    if len(value) != 64 or any(
        character not in "0123456789abcdef" for character in value
    ):
        raise ValueError(f"{field_name} must be a lowercase SHA-256 digest")
