"""Research-integrity audits for generated pilot records and artifacts."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import fields
from pathlib import Path

from cvf_iotql.domain import HiddenAnomalyInterval, TelemetryEvent
from cvf_iotql.generation.models import GeneratedPilot, ScenarioFamily

_DEVICE_ID = re.compile(r"device-[0-9a-f]{16}\Z")
_SCENARIO_ID = re.compile(r"scenario-[0-9a-f]{16}\Z")
_CONTEXT_ID = re.compile(r"(?:site|line)-[0-9a-f]{16}\Z")
_EXPECTED_UNITS = {
    "temperature_c": "degC",
    "messages_per_minute": "messages/min",
    "flow_lpm": "L/min",
}
HIDDEN_LABEL_FIELDS = frozenset(
    {
        "label_id",
        "anomaly_start",
        "anomaly_end",
        "anomaly_type",
        "severity",
        "root_cause",
        "expected_detection",
        "tolerance_before_seconds",
        "tolerance_after_seconds",
    }
)


class GenerationAuditError(ValueError):
    """Raised when generated content violates a research-integrity invariant."""


def audit_pilot(pilot: GeneratedPilot) -> None:
    """Audit typed records before any artifact is written or ingested."""
    telemetry_fields = {field.name for field in fields(TelemetryEvent)}
    hidden_fields = {field.name for field in fields(HiddenAnomalyInterval)}
    leaked_fields = telemetry_fields & hidden_fields & HIDDEN_LABEL_FIELDS
    if leaked_fields:
        raise GenerationAuditError(
            f"telemetry model exposes hidden label fields: {sorted(leaked_fields)}"
        )

    for scenario in pilot.scenarios:
        if _SCENARIO_ID.fullmatch(scenario.scenario_id) is None:
            raise GenerationAuditError(
                f"query-visible ScenarioId is not opaque: {scenario.scenario_id}"
            )
        if len(scenario.hidden_labels) != 1:
            raise GenerationAuditError(
                "each pilot scenario must have exactly one hidden anomaly label"
            )
        label = scenario.hidden_labels[0]
        if label.seed != pilot.config.seed:
            raise GenerationAuditError("hidden label seed does not match generator")
        if label.generator_version != pilot.config.generator_version:
            raise GenerationAuditError(
                "hidden label generator version does not match configuration"
            )
        for device in scenario.devices:
            if _DEVICE_ID.fullmatch(device.device_id) is None:
                raise GenerationAuditError(
                    f"query-visible DeviceId is not opaque: {device.device_id}"
                )
            for context_id in (device.site_id, device.production_line):
                if _CONTEXT_ID.fullmatch(context_id) is None:
                    raise GenerationAuditError(
                        f"query-visible context identifier is not opaque: {context_id}"
                    )
        for event in scenario.telemetry:
            expected_unit = _EXPECTED_UNITS.get(event.metric)
            if expected_unit is None:
                raise GenerationAuditError(
                    f"generated metric has no controlled unit: {event.metric}"
                )
            if event.unit != expected_unit:
                raise GenerationAuditError(
                    f"metric {event.metric} must use unit {expected_unit}"
                )
            if event.value is None:
                raise GenerationAuditError(
                    "pilot missingness must use absent rows, not null values"
                )
            if event.ingestion_time <= event.event_time:
                raise GenerationAuditError(
                    "generated ingestion time must be later than event time"
                )
        _audit_normal_and_anomaly_intervals(scenario.family, scenario.telemetry, label)


def audit_public_payloads(
    payloads: Mapping[str, bytes], labels: Sequence[HiddenAnomalyInterval]
) -> None:
    """Reject private field names and anomaly vocabulary in public bytes."""
    forbidden_tokens = set(HIDDEN_LABEL_FIELDS)
    forbidden_tokens.update(label.anomaly_type.value for label in labels)
    forbidden_tokens.update(label.root_cause for label in labels)
    for artifact_name, payload in payloads.items():
        lowered = payload.decode("utf-8").lower()
        for token in forbidden_tokens:
            if token.lower() in lowered:
                raise GenerationAuditError(
                    f"public artifact {artifact_name} exposes private token {token!r}"
                )


def audit_artifact_roots(query_visible_root: Path, hidden_label_root: Path) -> None:
    """Require physically disjoint public and private artifact roots."""
    visible = query_visible_root.resolve()
    hidden = hidden_label_root.resolve()
    if (
        visible == hidden
        or visible.is_relative_to(hidden)
        or hidden.is_relative_to(visible)
    ):
        raise GenerationAuditError(
            "query-visible and hidden-label roots must be physically disjoint"
        )


def audit_kusto_schema(paths: Sequence[Path]) -> None:
    """Verify committed query-visible Kusto scripts contain no label columns."""
    combined = "\n".join(path.read_text(encoding="utf-8") for path in paths).lower()
    for field_name in HIDDEN_LABEL_FIELDS:
        if field_name.lower() in combined:
            raise GenerationAuditError(
                f"Kusto query-visible schema exposes hidden field {field_name}"
            )


def _audit_normal_and_anomaly_intervals(
    family: ScenarioFamily,
    telemetry: Sequence[TelemetryEvent],
    label: HiddenAnomalyInterval,
) -> None:
    affected = [event for event in telemetry if event.device_id == label.device_id]
    outside = [
        event
        for event in affected
        if event.event_time < label.anomaly_start
        or event.event_time >= label.anomaly_end
    ]
    if not outside:
        raise GenerationAuditError("scenario has no normal affected-device interval")
    inside = [
        event
        for event in affected
        if label.anomaly_start <= event.event_time < label.anomaly_end
    ]
    if family is ScenarioFamily.MISSING_TELEMETRY_VS_ZERO:
        if inside:
            raise GenerationAuditError("outage interval must contain no telemetry rows")
        shutdown = [
            event
            for event in affected
            if event.operating_mode == "shutdown" and event.value == 0.0
        ]
        if not shutdown:
            raise GenerationAuditError(
                "missingness scenario must retain explicit true-zero shutdown rows"
            )
        running = [
            event
            for event in affected
            if event.operating_mode == "running"
            and event.value is not None
            and event.value > 0
        ]
        if not running:
            raise GenerationAuditError(
                "missingness scenario must retain positive normal running rows"
            )
    elif not inside:
        raise GenerationAuditError("injected interval contains no telemetry rows")
