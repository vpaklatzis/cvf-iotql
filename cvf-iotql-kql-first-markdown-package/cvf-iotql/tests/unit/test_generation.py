"""Behavioral tests for the deterministic three-family scenario oracle."""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import replace
from itertools import pairwise
from pathlib import Path
from typing import cast

import pytest

from cvf_iotql.domain import TelemetryEvent
from cvf_iotql.generation import (
    GeneratedPilot,
    GeneratedScenario,
    ScenarioFamily,
    audit_pilot,
    build_artifact_hashes,
    generate_pilot,
    load_generator_config,
)
from cvf_iotql.generation.operating_states import state_at, validate_state_schedule


@pytest.fixture
def pilot() -> GeneratedPilot:
    return generate_pilot(load_generator_config(Path("configs/scenarios/pilot.toml")))


def _scenario(pilot: GeneratedPilot, family: ScenarioFamily) -> GeneratedScenario:
    return next(scenario for scenario in pilot.scenarios if scenario.family is family)


def _value(event: TelemetryEvent) -> float:
    return cast(float, event.value)


def test_same_seed_and_configuration_produce_identical_content_hashes(
    pilot: GeneratedPilot,
) -> None:
    regenerated = generate_pilot(pilot.config)

    assert regenerated == pilot
    assert build_artifact_hashes(regenerated) == build_artifact_hashes(pilot)


def test_changing_seed_changes_telemetry_and_label_hashes(
    pilot: GeneratedPilot,
) -> None:
    changed = generate_pilot(replace(pilot.config, seed=pilot.config.seed + 1))
    baseline_hashes = build_artifact_hashes(pilot)
    changed_hashes = build_artifact_hashes(changed)

    assert changed_hashes.telemetry != baseline_hashes.telemetry
    assert changed_hashes.hidden_labels != baseline_hashes.hidden_labels


def test_visible_identifiers_are_opaque_and_do_not_encode_anomaly_types(
    pilot: GeneratedPilot,
) -> None:
    forbidden = {
        label.anomaly_type.value
        for scenario in pilot.scenarios
        for label in scenario.hidden_labels
    }
    for scenario in pilot.scenarios:
        assert re.fullmatch(r"scenario-[0-9a-f]{16}", scenario.scenario_id)
        for device in scenario.devices:
            assert re.fullmatch(r"device-[0-9a-f]{16}", device.device_id)
            assert re.fullmatch(r"site-[0-9a-f]{16}", device.site_id)
            assert re.fullmatch(r"line-[0-9a-f]{16}", device.production_line)
        visible_ids = " ".join(
            [scenario.scenario_id] + [device.device_id for device in scenario.devices]
        )
        assert all(token not in visible_ids for token in forbidden)


def test_event_and_ingestion_time_are_separate_utc_values(
    pilot: GeneratedPilot,
) -> None:
    for event in pilot.telemetry:
        event_offset = event.event_time.utcoffset()
        ingestion_offset = event.ingestion_time.utcoffset()
        assert event_offset is not None
        assert event_offset.total_seconds() == 0
        assert ingestion_offset is not None
        assert ingestion_offset.total_seconds() == 0
        assert event.ingestion_time > event.event_time


def test_metrics_have_explicit_controlled_units(pilot: GeneratedPilot) -> None:
    units = defaultdict(set)
    for event in pilot.telemetry:
        units[event.metric].add(event.unit)

    assert dict(units) == {
        "temperature_c": {"degC"},
        "messages_per_minute": {"messages/min"},
        "flow_lpm": {"L/min"},
    }


def test_temperature_normal_cycle_and_anomaly_boundaries(
    pilot: GeneratedPilot,
) -> None:
    scenario = _scenario(pilot, ScenarioFamily.STATE_DEPENDENT_TEMPERATURE)
    label = scenario.hidden_labels[0]
    normal_device = next(
        device for device in scenario.devices if device.device_id != label.device_id
    )
    normal_events = [
        event
        for event in scenario.telemetry
        if event.device_id == normal_device.device_id
    ]
    sterilizing = [
        _value(event)
        for event in normal_events
        if event.operating_mode == "sterilizing"
    ]
    cooling = sorted(
        (event for event in normal_events if event.operating_mode == "cooling"),
        key=lambda event: event.sequence_number,
    )

    assert min(sterilizing) > 120.0
    assert all(_value(left) > _value(right) for left, right in pairwise(cooling))
    assert _value(cooling[-1]) < 31.0

    affected = sorted(
        (event for event in scenario.telemetry if event.device_id == label.device_id),
        key=lambda event: event.sequence_number,
    )
    inside = [
        event
        for event in affected
        if label.anomaly_start <= event.event_time < label.anomaly_end
    ]
    before = max(
        (event for event in affected if event.event_time < label.anomaly_start),
        key=lambda event: event.event_time,
    )
    after = min(
        (event for event in affected if event.event_time >= label.anomaly_end),
        key=lambda event: event.event_time,
    )

    assert inside
    assert all(event.operating_mode == "cooling" for event in inside)
    assert all(111.7 <= _value(event) < 112.3 for event in inside)
    assert _value(before) < min(_value(event) for event in inside)
    assert _value(after) < min(_value(event) for event in inside)


def test_rate_anomaly_is_device_visible_but_fleet_diluted(
    pilot: GeneratedPilot,
) -> None:
    scenario = _scenario(pilot, ScenarioFamily.DEVICE_RATE_FLEET_AGGREGATION)
    label = scenario.hidden_labels[0]
    affected = [
        event for event in scenario.telemetry if event.device_id == label.device_id
    ]
    inside = [
        event
        for event in affected
        if label.anomaly_start <= event.event_time < label.anomaly_end
    ]
    outside = [
        event
        for event in affected
        if event.event_time < label.anomaly_start
        or event.event_time >= label.anomaly_end
    ]
    assert min(_value(event) for event in inside) > 28.0
    assert max(_value(event) for event in outside) < 11.0

    values_by_sequence: dict[int, list[float]] = defaultdict(list)
    anomalous_sequences = {event.sequence_number for event in inside}
    for event in scenario.telemetry:
        if event.sequence_number in anomalous_sequences:
            values_by_sequence[event.sequence_number].append(_value(event))
    assert values_by_sequence
    assert all(
        sum(values) / len(values) < pilot.config.rate.fleet_mean_visibility_ceiling
        for values in values_by_sequence.values()
    )


def test_missing_rows_are_distinct_from_explicit_true_zero(
    pilot: GeneratedPilot,
) -> None:
    scenario = _scenario(pilot, ScenarioFamily.MISSING_TELEMETRY_VS_ZERO)
    label = scenario.hidden_labels[0]
    events = scenario.telemetry

    assert not any(
        label.anomaly_start <= event.event_time < label.anomaly_end for event in events
    )
    zero_events = [
        event
        for event in events
        if event.operating_mode == "shutdown" and _value(event) == 0.0
    ]
    assert len(zero_events) == pilot.config.missingness.shutdown_duration_minutes
    assert all(event.unit == "L/min" for event in zero_events)
    assert all(
        _value(event) > 0 for event in events if event.operating_mode == "running"
    )
    expected_gap = set(
        range(
            pilot.config.missingness.outage_start_offset_minutes + 1,
            pilot.config.missingness.outage_start_offset_minutes
            + pilot.config.missingness.outage_duration_minutes
            + 1,
        )
    )
    assert expected_gap.isdisjoint({event.sequence_number for event in events})
    assert state_at(scenario.states, label.anomaly_start) == "running"


def test_state_schedules_are_contiguous_and_cover_each_device(
    pilot: GeneratedPilot,
) -> None:
    for scenario in pilot.scenarios:
        for device in scenario.devices:
            states = tuple(
                state
                for state in scenario.states
                if state.device_id == device.device_id
            )
            validate_state_schedule(states)
            assert states[0].start == pilot.config.start_time
            assert states[-1].end > states[0].start


def test_full_pilot_passes_research_integrity_audit(pilot: GeneratedPilot) -> None:
    audit_pilot(pilot)
