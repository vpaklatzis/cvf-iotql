"""Typed configuration and output models for deterministic pilot generation."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from pathlib import Path

from cvf_iotql.backends.base import DatasetArtifact
from cvf_iotql.domain import (
    DeviceProfile,
    HiddenAnomalyInterval,
    OperatingStateInterval,
    TelemetryEvent,
)
from cvf_iotql.domain._validation import require_non_empty, require_utc


class GenerationError(ValueError):
    """Raised when a valid-looking configuration cannot satisfy its invariants."""


class ScenarioFamily(StrEnum):
    """Private names for the three frozen pilot scenario families."""

    STATE_DEPENDENT_TEMPERATURE = "state_dependent_temperature"
    DEVICE_RATE_FLEET_AGGREGATION = "device_rate_fleet_aggregation"
    MISSING_TELEMETRY_VS_ZERO = "missing_telemetry_vs_zero"


@dataclass(frozen=True, slots=True)
class TimingConfig:
    """Common deterministic sampling and ingestion-time parameters."""

    sample_interval_seconds: int
    event_jitter_seconds: int
    ingestion_delay_seconds: int
    ingestion_jitter_seconds: int

    def __post_init__(self) -> None:
        if self.sample_interval_seconds <= 0:
            raise ValueError("sample_interval_seconds must be positive")
        if not 0 <= self.event_jitter_seconds < self.sample_interval_seconds:
            raise ValueError(
                "event_jitter_seconds must be non-negative and smaller than "
                "sample_interval_seconds"
            )
        if self.ingestion_delay_seconds <= 0:
            raise ValueError("ingestion_delay_seconds must be positive")
        if self.ingestion_jitter_seconds < 0:
            raise ValueError("ingestion_jitter_seconds must be non-negative")


@dataclass(frozen=True, slots=True)
class TemperatureScenarioConfig:
    """State schedule, baseline, and bounded cooling anomaly parameters."""

    device_count: int
    anomalous_device_index: int
    first_idle_minutes: int
    heating_minutes: int
    sterilizing_minutes: int
    cooling_minutes: int
    final_idle_minutes: int
    idle_temperature_c: float
    sterilizing_temperature_c: float
    cooling_target_temperature_c: float
    anomaly_start_offset_minutes: int
    anomaly_duration_minutes: int
    anomaly_temperature_c: float
    noise_amplitude_c: float

    def __post_init__(self) -> None:
        if self.device_count < 2:
            raise ValueError("temperature.device_count must be at least 2")
        if not 0 <= self.anomalous_device_index < self.device_count:
            raise ValueError("temperature.anomalous_device_index is out of range")
        durations = (
            self.first_idle_minutes,
            self.heating_minutes,
            self.sterilizing_minutes,
            self.cooling_minutes,
            self.final_idle_minutes,
        )
        if any(duration <= 0 for duration in durations):
            raise ValueError("temperature state durations must be positive")
        if self.noise_amplitude_c < 0:
            raise ValueError("temperature.noise_amplitude_c must be non-negative")
        if not (
            self.cooling_target_temperature_c < self.sterilizing_temperature_c
            and self.idle_temperature_c < self.sterilizing_temperature_c
        ):
            raise ValueError(
                "temperature baselines must place sterilizing above idle and cooling"
            )
        cooling_start = (
            self.first_idle_minutes + self.heating_minutes + self.sterilizing_minutes
        )
        cooling_end = cooling_start + self.cooling_minutes
        anomaly_end = self.anomaly_start_offset_minutes + self.anomaly_duration_minutes
        if not (
            cooling_start < self.anomaly_start_offset_minutes
            and anomaly_end < cooling_end
        ):
            raise ValueError(
                "temperature anomaly must leave normal cooling slots before and after"
            )
        if self.anomaly_temperature_c <= self.cooling_target_temperature_c:
            raise ValueError(
                "temperature.anomaly_temperature_c must exceed the cooling target"
            )

    @property
    def duration_minutes(self) -> int:
        """Total state-cycle duration."""
        return (
            self.first_idle_minutes
            + self.heating_minutes
            + self.sterilizing_minutes
            + self.cooling_minutes
            + self.final_idle_minutes
        )


@dataclass(frozen=True, slots=True)
class RateScenarioConfig:
    """Per-device publication baselines and fleet-diluted anomaly parameters."""

    device_count: int
    anomalous_device_index: int
    duration_minutes: int
    baseline_messages_per_minute: float
    device_offset_amplitude: float
    noise_amplitude: float
    anomaly_start_offset_minutes: int
    anomaly_duration_minutes: int
    anomaly_multiplier: float
    fleet_mean_visibility_ceiling: float

    def __post_init__(self) -> None:
        if self.device_count < 3:
            raise ValueError("rate.device_count must be at least 3")
        if not 0 <= self.anomalous_device_index < self.device_count:
            raise ValueError("rate.anomalous_device_index is out of range")
        if self.duration_minutes <= 0:
            raise ValueError("rate.duration_minutes must be positive")
        if self.baseline_messages_per_minute <= 0:
            raise ValueError("rate baseline must be positive")
        if self.device_offset_amplitude < 0 or self.noise_amplitude < 0:
            raise ValueError("rate variation amplitudes must be non-negative")
        anomaly_end = self.anomaly_start_offset_minutes + self.anomaly_duration_minutes
        if not (
            0 < self.anomaly_start_offset_minutes
            and self.anomaly_duration_minutes > 0
            and anomaly_end < self.duration_minutes
        ):
            raise ValueError("rate anomaly must leave normal slots before and after")
        if self.anomaly_multiplier <= 1:
            raise ValueError("rate.anomaly_multiplier must exceed 1")
        normal_upper = (
            self.baseline_messages_per_minute
            + self.device_offset_amplitude
            + self.noise_amplitude
        )
        anomaly_upper = (
            self.baseline_messages_per_minute + self.device_offset_amplitude
        ) * self.anomaly_multiplier + self.noise_amplitude
        fleet_upper = (
            normal_upper * (self.device_count - 1) + anomaly_upper
        ) / self.device_count
        if fleet_upper >= self.fleet_mean_visibility_ceiling:
            raise ValueError(
                "rate fleet ceiling is not above the worst-case diluted mean"
            )


@dataclass(frozen=True, slots=True)
class MissingnessScenarioConfig:
    """Normal flow, explicit shutdown zero, and outage interval parameters."""

    duration_minutes: int
    shutdown_start_offset_minutes: int
    shutdown_duration_minutes: int
    outage_start_offset_minutes: int
    outage_duration_minutes: int
    normal_flow_lpm: float
    noise_amplitude_lpm: float

    def __post_init__(self) -> None:
        if self.duration_minutes <= 0:
            raise ValueError("missingness.duration_minutes must be positive")
        if self.normal_flow_lpm <= 0:
            raise ValueError("missingness.normal_flow_lpm must be positive")
        if not 0 <= self.noise_amplitude_lpm < self.normal_flow_lpm:
            raise ValueError(
                "missingness.noise_amplitude_lpm must be non-negative and below flow"
            )
        shutdown_end = (
            self.shutdown_start_offset_minutes + self.shutdown_duration_minutes
        )
        outage_end = self.outage_start_offset_minutes + self.outage_duration_minutes
        if not (
            0 < self.shutdown_start_offset_minutes
            and self.shutdown_duration_minutes > 0
            and shutdown_end < self.outage_start_offset_minutes
            and self.outage_duration_minutes > 0
            and outage_end < self.duration_minutes
        ):
            raise ValueError(
                "missingness shutdown and outage must be ordered with normal "
                "intervals around them"
            )


@dataclass(frozen=True, slots=True)
class GeneratorConfig:
    """Complete content-affecting configuration for one synthetic pilot."""

    schema_version: int
    seed: int
    dataset_version: str
    generator_version: str
    telemetry_schema_version: str
    scenario_catalog_version: str
    label_version: str
    split_version: str
    start_time: datetime
    timing: TimingConfig
    temperature: TemperatureScenarioConfig
    rate: RateScenarioConfig
    missingness: MissingnessScenarioConfig

    def __post_init__(self) -> None:
        if self.schema_version != 1:
            raise ValueError("generator schema_version must be 1")
        if self.seed < 0:
            raise ValueError("generator seed must be non-negative")
        require_utc(self.start_time, field_name="start_time")
        for field_name in (
            "dataset_version",
            "generator_version",
            "telemetry_schema_version",
            "scenario_catalog_version",
            "label_version",
            "split_version",
        ):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        durations = (
            self.temperature.duration_minutes,
            self.rate.duration_minutes,
            self.missingness.duration_minutes,
        )
        interval = self.timing.sample_interval_seconds
        if any((duration * 60) % interval != 0 for duration in durations):
            raise ValueError(
                "every scenario duration must be divisible by the sample interval"
            )


@dataclass(frozen=True, slots=True)
class GeneratedScenario:
    """One pilot scenario with separate visible records and private labels."""

    family: ScenarioFamily
    scenario_id: str
    devices: tuple[DeviceProfile, ...]
    states: tuple[OperatingStateInterval, ...]
    telemetry: tuple[TelemetryEvent, ...]
    hidden_labels: tuple[HiddenAnomalyInterval, ...]

    def __post_init__(self) -> None:
        require_non_empty(self.scenario_id, field_name="scenario_id")
        if not self.devices or not self.states or not self.telemetry:
            raise ValueError("generated scenario records must be non-empty")
        device_ids = {device.device_id for device in self.devices}
        if len(device_ids) != len(self.devices):
            raise ValueError("generated scenario device IDs must be unique")
        if any(event.scenario_id != self.scenario_id for event in self.telemetry):
            raise ValueError("telemetry scenario IDs must match their scenario")
        if any(event.device_id not in device_ids for event in self.telemetry):
            raise ValueError("telemetry references an unknown generated device")
        if any(state.device_id not in device_ids for state in self.states):
            raise ValueError("state schedule references an unknown generated device")
        if any(
            label.scenario_id != self.scenario_id or label.device_id not in device_ids
            for label in self.hidden_labels
        ):
            raise ValueError("hidden label references an unknown scenario or device")


@dataclass(frozen=True, slots=True)
class GeneratedPilot:
    """In-memory pilot with visible and hidden records kept in separate tuples."""

    config: GeneratorConfig
    config_sha256: str
    dataset_id: str
    scenarios: tuple[GeneratedScenario, ...]

    def __post_init__(self) -> None:
        require_non_empty(self.dataset_id, field_name="dataset_id")
        if len(self.config_sha256) != 64:
            raise ValueError("config_sha256 must contain 64 hexadecimal characters")
        families = {scenario.family for scenario in self.scenarios}
        if families != set(ScenarioFamily):
            raise ValueError("generated pilot must contain each pilot family once")
        scenario_ids = {scenario.scenario_id for scenario in self.scenarios}
        if len(scenario_ids) != len(self.scenarios):
            raise ValueError("generated pilot scenario IDs must be unique")

    @property
    def telemetry(self) -> tuple[TelemetryEvent, ...]:
        """Return all visible telemetry in deterministic storage order."""
        return tuple(
            sorted(
                (event for scenario in self.scenarios for event in scenario.telemetry),
                key=lambda event: (
                    event.event_time,
                    event.scenario_id,
                    event.device_id,
                    event.metric,
                    event.sequence_number,
                ),
            )
        )

    @property
    def hidden_labels(self) -> tuple[HiddenAnomalyInterval, ...]:
        """Return private labels without merging them into visible records."""
        return tuple(
            sorted(
                (
                    label
                    for scenario in self.scenarios
                    for label in scenario.hidden_labels
                ),
                key=lambda label: (
                    label.anomaly_start,
                    label.scenario_id,
                    label.device_id,
                    label.label_id,
                ),
            )
        )


@dataclass(frozen=True, slots=True)
class GenerationProvenance:
    """Runtime provenance excluded from deterministic content hashes."""

    generated_at_utc: datetime
    generator_git_commit: str
    git_dirty: bool | None

    def __post_init__(self) -> None:
        require_utc(self.generated_at_utc, field_name="generated_at_utc")
        require_non_empty(self.generator_git_commit, field_name="generator_git_commit")


@dataclass(frozen=True, slots=True)
class ArtifactHashes:
    """SHA-256 identities for deterministic public and private content."""

    telemetry: str
    device_context: str
    operating_states: str
    hidden_labels: str
    resolved_config: str


@dataclass(frozen=True, slots=True)
class WrittenPilotArtifacts:
    """Local artifact paths and the directly ingestible Kusto dataset record."""

    dataset_id: str
    query_visible_directory: Path
    hidden_label_directory: Path
    telemetry_path: Path
    hidden_labels_path: Path
    public_manifest_path: Path
    private_manifest_path: Path
    kusto_manifest_path: Path
    dataset_artifact: DatasetArtifact
    hashes: ArtifactHashes
    telemetry_rows: int
    device_count: int
    hidden_label_count: int
