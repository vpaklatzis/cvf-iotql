"""Deterministic scenario oracle for the three pilot telemetry families."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta

from cvf_iotql.domain import (
    AnomalyType,
    DeviceProfile,
    HiddenAnomalyInterval,
    TelemetryEvent,
)
from cvf_iotql.generation.config import generator_config_sha256
from cvf_iotql.generation.determinism import DeterministicSampler
from cvf_iotql.generation.models import (
    GeneratedPilot,
    GeneratedScenario,
    GenerationError,
    GeneratorConfig,
    RateScenarioConfig,
    ScenarioFamily,
    TemperatureScenarioConfig,
)
from cvf_iotql.generation.operating_states import build_state_schedule, state_at


def generate_pilot(config: GeneratorConfig) -> GeneratedPilot:
    """Generate all three pilot families from one typed configuration and seed."""
    config_hash = generator_config_sha256(config)
    sampler = DeterministicSampler(config.seed)
    scenarios = (
        _generate_temperature(config, sampler, config_hash),
        _generate_rate(config, sampler, config_hash),
        _generate_missingness(config, sampler, config_hash),
    )
    return GeneratedPilot(
        config=config,
        config_sha256=config_hash,
        dataset_id=f"dataset-{config_hash[:16]}",
        scenarios=scenarios,
    )


def _generate_temperature(
    config: GeneratorConfig,
    sampler: DeterministicSampler,
    config_hash: str,
) -> GeneratedScenario:
    family = ScenarioFamily.STATE_DEPENDENT_TEMPERATURE
    family_config = config.temperature
    scenario_id = _scenario_id(sampler, config_hash, family)
    profiles = tuple(
        _device_profile(
            config,
            sampler,
            family,
            index,
            asset_type="sterilizer",
            asset_role="thermal_process_unit",
        )
        for index in range(family_config.device_count)
    )
    segments = (
        ("idle", family_config.first_idle_minutes),
        ("heating", family_config.heating_minutes),
        ("sterilizing", family_config.sterilizing_minutes),
        ("cooling", family_config.cooling_minutes),
        ("idle", family_config.final_idle_minutes),
    )
    schedules = {
        profile.device_id: build_state_schedule(
            device_id=profile.device_id,
            start=config.start_time,
            segments=segments,
        )
        for profile in profiles
    }
    states = tuple(
        interval for profile in profiles for interval in schedules[profile.device_id]
    )
    anomaly_start = config.start_time + timedelta(
        minutes=family_config.anomaly_start_offset_minutes
    )
    anomaly_end = anomaly_start + timedelta(
        minutes=family_config.anomaly_duration_minutes
    )

    events: list[TelemetryEvent] = []
    slot_count = _slot_count(
        family_config.duration_minutes, config.timing.sample_interval_seconds
    )
    for device_index, profile in enumerate(profiles):
        schedule = schedules[profile.device_id]
        for slot_index in range(slot_count):
            nominal_time = _nominal_time(config, slot_index)
            operating_mode = state_at(schedule, nominal_time)
            value, setpoint = _temperature_baseline(
                family_config,
                offset_seconds=slot_index * config.timing.sample_interval_seconds,
                sample_interval_seconds=config.timing.sample_interval_seconds,
            )
            if (
                device_index == family_config.anomalous_device_index
                and anomaly_start <= nominal_time < anomaly_end
            ):
                value = family_config.anomaly_temperature_c
            value += sampler.symmetric_noise(
                family_config.noise_amplitude_c,
                family,
                "temperature-noise",
                device_index,
                slot_index,
            )
            event_time, ingestion_time = _timestamps(
                config,
                sampler,
                family,
                device_index,
                slot_index,
                nominal_time,
            )
            events.append(
                _telemetry_event(
                    profile=profile,
                    scenario_id=scenario_id,
                    event_time=event_time,
                    ingestion_time=ingestion_time,
                    metric="temperature_c",
                    value=value,
                    unit="degC",
                    operating_mode=operating_mode,
                    control_setpoint=setpoint,
                    sequence_number=slot_index + 1,
                )
            )

    affected_device = profiles[family_config.anomalous_device_index]
    label = HiddenAnomalyInterval(
        label_id=sampler.opaque_identifier(
            "label", config_hash, family, affected_device.device_id
        ),
        scenario_id=scenario_id,
        device_id=affected_device.device_id,
        anomaly_start=anomaly_start,
        anomaly_end=anomaly_end,
        anomaly_type=AnomalyType.HEATER_STUCK_ON_DURING_COOLING,
        severity="high",
        root_cause="injected_control_path_manipulation",
        expected_detection=True,
        tolerance_before_seconds=0,
        tolerance_after_seconds=config.timing.sample_interval_seconds,
        generator_version=config.generator_version,
        seed=config.seed,
    )
    return GeneratedScenario(
        family=family,
        scenario_id=scenario_id,
        devices=profiles,
        states=states,
        telemetry=tuple(events),
        hidden_labels=(label,),
    )


def _temperature_baseline(
    config: TemperatureScenarioConfig,
    *,
    offset_seconds: int,
    sample_interval_seconds: int,
) -> tuple[float, float]:
    first_idle_end = config.first_idle_minutes * 60
    heating_end = first_idle_end + config.heating_minutes * 60
    sterilizing_end = heating_end + config.sterilizing_minutes * 60
    cooling_end = sterilizing_end + config.cooling_minutes * 60

    if offset_seconds < first_idle_end:
        return config.idle_temperature_c, config.idle_temperature_c
    if offset_seconds < heating_end:
        progress = min(
            1.0,
            (offset_seconds - first_idle_end + sample_interval_seconds)
            / (config.heating_minutes * 60),
        )
        value = config.idle_temperature_c + progress * (
            config.sterilizing_temperature_c - config.idle_temperature_c
        )
        return value, config.sterilizing_temperature_c
    if offset_seconds < sterilizing_end:
        return config.sterilizing_temperature_c, config.sterilizing_temperature_c
    if offset_seconds < cooling_end:
        progress = min(
            1.0,
            (offset_seconds - sterilizing_end + sample_interval_seconds)
            / (config.cooling_minutes * 60),
        )
        value = config.sterilizing_temperature_c - progress * (
            config.sterilizing_temperature_c - config.cooling_target_temperature_c
        )
        return value, config.cooling_target_temperature_c
    return config.idle_temperature_c, config.idle_temperature_c


def _generate_rate(
    config: GeneratorConfig,
    sampler: DeterministicSampler,
    config_hash: str,
) -> GeneratedScenario:
    family = ScenarioFamily.DEVICE_RATE_FLEET_AGGREGATION
    family_config = config.rate
    scenario_id = _scenario_id(sampler, config_hash, family)
    profiles = tuple(
        _device_profile(
            config,
            sampler,
            family,
            index,
            asset_type="edge_gateway",
            asset_role="telemetry_publisher",
        )
        for index in range(family_config.device_count)
    )
    schedules = {
        profile.device_id: build_state_schedule(
            device_id=profile.device_id,
            start=config.start_time,
            segments=(("online", family_config.duration_minutes),),
        )
        for profile in profiles
    }
    states = tuple(
        interval for profile in profiles for interval in schedules[profile.device_id]
    )
    anomaly_start = config.start_time + timedelta(
        minutes=family_config.anomaly_start_offset_minutes
    )
    anomaly_end = anomaly_start + timedelta(
        minutes=family_config.anomaly_duration_minutes
    )
    slot_count = _slot_count(
        family_config.duration_minutes, config.timing.sample_interval_seconds
    )
    events: list[TelemetryEvent] = []
    for device_index, profile in enumerate(profiles):
        device_offset = sampler.symmetric_noise(
            family_config.device_offset_amplitude,
            family,
            "device-offset",
            device_index,
        )
        baseline = family_config.baseline_messages_per_minute + device_offset
        for slot_index in range(slot_count):
            nominal_time = _nominal_time(config, slot_index)
            value = baseline
            if (
                device_index == family_config.anomalous_device_index
                and anomaly_start <= nominal_time < anomaly_end
            ):
                value *= family_config.anomaly_multiplier
            value += sampler.symmetric_noise(
                family_config.noise_amplitude,
                family,
                "rate-noise",
                device_index,
                slot_index,
            )
            event_time, ingestion_time = _timestamps(
                config,
                sampler,
                family,
                device_index,
                slot_index,
                nominal_time,
            )
            events.append(
                _telemetry_event(
                    profile=profile,
                    scenario_id=scenario_id,
                    event_time=event_time,
                    ingestion_time=ingestion_time,
                    metric="messages_per_minute",
                    value=value,
                    unit="messages/min",
                    operating_mode="online",
                    control_setpoint=family_config.baseline_messages_per_minute,
                    sequence_number=slot_index + 1,
                )
            )

    _require_fleet_dilution(events, family_config)
    affected_device = profiles[family_config.anomalous_device_index]
    label = HiddenAnomalyInterval(
        label_id=sampler.opaque_identifier(
            "label", config_hash, family, affected_device.device_id
        ),
        scenario_id=scenario_id,
        device_id=affected_device.device_id,
        anomaly_start=anomaly_start,
        anomaly_end=anomaly_end,
        anomaly_type=AnomalyType.DEVICE_PUBLISH_RATE_INCREASE,
        severity="medium",
        root_cause="injected_compromised_publisher",
        expected_detection=True,
        tolerance_before_seconds=0,
        tolerance_after_seconds=config.timing.sample_interval_seconds,
        generator_version=config.generator_version,
        seed=config.seed,
    )
    return GeneratedScenario(
        family=family,
        scenario_id=scenario_id,
        devices=profiles,
        states=states,
        telemetry=tuple(events),
        hidden_labels=(label,),
    )


def _require_fleet_dilution(
    events: list[TelemetryEvent], config: RateScenarioConfig
) -> None:
    anomaly_sequences = range(
        config.anomaly_start_offset_minutes + 1,
        config.anomaly_start_offset_minutes + config.anomaly_duration_minutes + 1,
    )
    values_by_sequence: dict[int, list[float]] = defaultdict(list)
    for event in events:
        if event.sequence_number in anomaly_sequences and event.value is not None:
            values_by_sequence[event.sequence_number].append(event.value)
    for sequence_number, values in values_by_sequence.items():
        if len(values) != config.device_count:
            raise GenerationError(
                f"rate sequence {sequence_number} is missing a fleet observation"
            )
        fleet_mean = sum(values) / len(values)
        if fleet_mean >= config.fleet_mean_visibility_ceiling:
            raise GenerationError(
                "generated rate anomaly is not hidden by fleet aggregation"
            )


def _generate_missingness(
    config: GeneratorConfig,
    sampler: DeterministicSampler,
    config_hash: str,
) -> GeneratedScenario:
    family = ScenarioFamily.MISSING_TELEMETRY_VS_ZERO
    family_config = config.missingness
    scenario_id = _scenario_id(sampler, config_hash, family)
    profile = _device_profile(
        config,
        sampler,
        family,
        0,
        asset_type="flow_sensor",
        asset_role="process_flow_monitor",
    )
    shutdown_end_offset = (
        family_config.shutdown_start_offset_minutes
        + family_config.shutdown_duration_minutes
    )
    schedule = build_state_schedule(
        device_id=profile.device_id,
        start=config.start_time,
        segments=(
            ("running", family_config.shutdown_start_offset_minutes),
            ("shutdown", family_config.shutdown_duration_minutes),
            (
                "running",
                family_config.duration_minutes - shutdown_end_offset,
            ),
        ),
    )
    anomaly_start = config.start_time + timedelta(
        minutes=family_config.outage_start_offset_minutes
    )
    anomaly_end = anomaly_start + timedelta(
        minutes=family_config.outage_duration_minutes
    )
    slot_count = _slot_count(
        family_config.duration_minutes, config.timing.sample_interval_seconds
    )
    events: list[TelemetryEvent] = []
    for slot_index in range(slot_count):
        nominal_time = _nominal_time(config, slot_index)
        if anomaly_start <= nominal_time < anomaly_end:
            continue
        operating_mode = state_at(schedule, nominal_time)
        if operating_mode == "shutdown":
            value = 0.0
            setpoint = 0.0
        else:
            value = family_config.normal_flow_lpm + sampler.symmetric_noise(
                family_config.noise_amplitude_lpm,
                family,
                "flow-noise",
                slot_index,
            )
            setpoint = family_config.normal_flow_lpm
        event_time, ingestion_time = _timestamps(
            config,
            sampler,
            family,
            0,
            slot_index,
            nominal_time,
        )
        events.append(
            _telemetry_event(
                profile=profile,
                scenario_id=scenario_id,
                event_time=event_time,
                ingestion_time=ingestion_time,
                metric="flow_lpm",
                value=value,
                unit="L/min",
                operating_mode=operating_mode,
                control_setpoint=setpoint,
                sequence_number=slot_index + 1,
            )
        )

    label = HiddenAnomalyInterval(
        label_id=sampler.opaque_identifier(
            "label", config_hash, family, profile.device_id
        ),
        scenario_id=scenario_id,
        device_id=profile.device_id,
        anomaly_start=anomaly_start,
        anomaly_end=anomaly_end,
        anomaly_type=AnomalyType.TELEMETRY_OUTAGE,
        severity="high",
        root_cause="injected_telemetry_channel_disruption",
        expected_detection=True,
        tolerance_before_seconds=0,
        tolerance_after_seconds=config.timing.sample_interval_seconds,
        generator_version=config.generator_version,
        seed=config.seed,
    )
    return GeneratedScenario(
        family=family,
        scenario_id=scenario_id,
        devices=(profile,),
        states=schedule,
        telemetry=tuple(events),
        hidden_labels=(label,),
    )


def _device_profile(
    config: GeneratorConfig,
    sampler: DeterministicSampler,
    family: ScenarioFamily,
    index: int,
    *,
    asset_type: str,
    asset_role: str,
) -> DeviceProfile:
    return DeviceProfile(
        device_id=sampler.opaque_identifier("device", family, index),
        asset_type=asset_type,
        asset_role=asset_role,
        site_id=sampler.opaque_identifier("site", family),
        production_line=sampler.opaque_identifier("line", family),
        expected_sample_interval_seconds=config.timing.sample_interval_seconds,
        timezone_name="UTC",
        criticality="synthetic-pilot",
        approved_maintenance_policy_id="policy-none",
        context_version=config.telemetry_schema_version,
        firmware_version="fw-synthetic-1.0",
        network_zone="zone-synthetic-01",
    )


def _telemetry_event(
    *,
    profile: DeviceProfile,
    scenario_id: str,
    event_time: datetime,
    ingestion_time: datetime,
    metric: str,
    value: float,
    unit: str,
    operating_mode: str,
    control_setpoint: float,
    sequence_number: int,
) -> TelemetryEvent:
    return TelemetryEvent(
        event_time=event_time,
        ingestion_time=ingestion_time,
        device_id=profile.device_id,
        asset_type=profile.asset_type,
        asset_role=profile.asset_role,
        site_id=profile.site_id,
        production_line=profile.production_line,
        metric=metric,
        value=round(value, 6),
        unit=unit,
        operating_mode=operating_mode,
        control_setpoint=control_setpoint,
        maintenance_window_active=False,
        firmware_version=profile.firmware_version,
        network_zone=profile.network_zone,
        data_quality="good",
        sequence_number=sequence_number,
        scenario_id=scenario_id,
    )


def _timestamps(
    config: GeneratorConfig,
    sampler: DeterministicSampler,
    family: ScenarioFamily,
    device_index: int,
    slot_index: int,
    nominal_time: datetime,
) -> tuple[datetime, datetime]:
    event_jitter = sampler.bounded_integer(
        config.timing.event_jitter_seconds,
        family,
        "event-jitter",
        device_index,
        slot_index,
    )
    event_time = nominal_time + timedelta(seconds=event_jitter)
    ingestion_jitter = sampler.bounded_integer(
        config.timing.ingestion_jitter_seconds,
        family,
        "ingestion-jitter",
        device_index,
        slot_index,
    )
    ingestion_time = event_time + timedelta(
        seconds=config.timing.ingestion_delay_seconds + ingestion_jitter
    )
    return event_time, ingestion_time


def _scenario_id(
    sampler: DeterministicSampler,
    config_hash: str,
    family: ScenarioFamily,
) -> str:
    return sampler.opaque_identifier("scenario", config_hash, family)


def _slot_count(duration_minutes: int, sample_interval_seconds: int) -> int:
    return duration_minutes * 60 // sample_interval_seconds


def _nominal_time(config: GeneratorConfig, slot_index: int) -> datetime:
    return config.start_time + timedelta(
        seconds=slot_index * config.timing.sample_interval_seconds
    )
