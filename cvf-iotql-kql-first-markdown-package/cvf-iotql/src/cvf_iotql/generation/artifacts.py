"""Canonical public/private artifact serialization for generated pilots."""

from __future__ import annotations

import csv
import io
import subprocess
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path, PurePosixPath
from typing import Final

from cvf_iotql.backends.base import DatasetArtifact
from cvf_iotql.domain import DeviceProfile, HiddenAnomalyInterval, TelemetryEvent
from cvf_iotql.generation.audit import (
    audit_artifact_roots,
    audit_pilot,
    audit_public_payloads,
)
from cvf_iotql.generation.config import resolved_generator_config
from cvf_iotql.generation.determinism import canonical_json_bytes, sha256_bytes
from cvf_iotql.generation.models import (
    ArtifactHashes,
    GeneratedPilot,
    GenerationProvenance,
    WrittenPilotArtifacts,
)

TELEMETRY_COLUMNS: Final = (
    "EventTime",
    "IngestionTime",
    "DeviceId",
    "AssetType",
    "AssetRole",
    "SiteId",
    "ProductionLine",
    "Metric",
    "Value",
    "Unit",
    "OperatingMode",
    "ControlSetpoint",
    "MaintenanceWindowActive",
    "FirmwareVersion",
    "NetworkZone",
    "DataQuality",
    "SequenceNumber",
    "ScenarioId",
)
DEFAULT_GENERATED_ROOT: Final = Path("data/generated")
DEFAULT_HIDDEN_LABEL_ROOT: Final = Path("data/labels")
DEFAULT_CONTAINER_ROOT: Final = PurePosixPath("/kustodata/generated")


@dataclass(frozen=True, slots=True)
class _ContentPayloads:
    telemetry: bytes
    device_context: bytes
    operating_states: bytes
    hidden_labels: bytes
    resolved_config: bytes


def build_artifact_hashes(pilot: GeneratedPilot) -> ArtifactHashes:
    """Compute hashes over exact deterministic public/private content bytes."""
    payloads = _content_payloads(pilot)
    return _hashes(payloads)


def serialize_telemetry_csv(events: tuple[TelemetryEvent, ...]) -> bytes:
    """Serialize headerless rows in the committed Kusto ordinal mapping order."""
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    for event in events:
        writer.writerow(
            (
                _datetime_text(event.event_time),
                _datetime_text(event.ingestion_time),
                event.device_id,
                event.asset_type,
                event.asset_role,
                event.site_id,
                event.production_line or "",
                event.metric,
                _real_text(event.value),
                event.unit,
                event.operating_mode or "",
                _real_text(event.control_setpoint),
                "true" if event.maintenance_window_active else "false",
                event.firmware_version,
                event.network_zone,
                event.data_quality,
                str(event.sequence_number),
                event.scenario_id,
            )
        )
    return stream.getvalue().encode("utf-8")


def write_pilot_artifacts(
    pilot: GeneratedPilot,
    *,
    provenance: GenerationProvenance,
    generated_root: Path = DEFAULT_GENERATED_ROOT,
    hidden_label_root: Path = DEFAULT_HIDDEN_LABEL_ROOT,
    container_root: PurePosixPath = DEFAULT_CONTAINER_ROOT,
) -> WrittenPilotArtifacts:
    """Write deterministic content and separate public/private manifests."""
    audit_pilot(pilot)
    audit_artifact_roots(generated_root, hidden_label_root)
    if not container_root.is_absolute() or ".." in container_root.parts:
        raise ValueError("container_root must be absolute and cannot traverse parents")

    payloads = _content_payloads(pilot)
    hashes = _hashes(payloads)
    visible_directory = generated_root / pilot.dataset_id
    private_directory = hidden_label_root / pilot.dataset_id
    visible_directory.mkdir(parents=True, exist_ok=True)
    private_directory.mkdir(parents=True, exist_ok=True)

    telemetry_path = visible_directory / "iot_telemetry.csv"
    context_path = visible_directory / "device_context.jsonl"
    states_path = visible_directory / "operating_states.jsonl"
    hidden_labels_path = private_directory / "hidden_labels.jsonl"
    resolved_config_path = private_directory / "resolved_config.json"

    telemetry_path.write_bytes(payloads.telemetry)
    context_path.write_bytes(payloads.device_context)
    states_path.write_bytes(payloads.operating_states)
    hidden_labels_path.write_bytes(payloads.hidden_labels)
    resolved_config_path.write_bytes(payloads.resolved_config)

    devices = {
        device.device_id for scenario in pilot.scenarios for device in scenario.devices
    }
    public_manifest = _public_manifest(
        pilot,
        provenance=provenance,
        hashes=hashes,
        device_count=len(devices),
    )
    kusto_manifest = _kusto_manifest(
        pilot,
        telemetry_path=telemetry_path,
        container_path=container_root / pilot.dataset_id / telemetry_path.name,
        hashes=hashes,
        device_count=len(devices),
    )
    public_payloads = {
        "iot_telemetry.csv": payloads.telemetry,
        "device_context.jsonl": payloads.device_context,
        "operating_states.jsonl": payloads.operating_states,
        "manifest.json": canonical_json_bytes(public_manifest),
        "kusto_manifest.json": canonical_json_bytes(kusto_manifest),
    }
    audit_public_payloads(public_payloads, pilot.hidden_labels)

    public_manifest_path = visible_directory / "manifest.json"
    kusto_manifest_path = visible_directory / "kusto_manifest.json"
    public_manifest_path.write_bytes(public_payloads["manifest.json"])
    kusto_manifest_path.write_bytes(public_payloads["kusto_manifest.json"])

    private_manifest = _private_manifest(
        pilot,
        provenance=provenance,
        hashes=hashes,
    )
    private_manifest_path = private_directory / "manifest.json"
    private_manifest_path.write_bytes(canonical_json_bytes(private_manifest))

    dataset_artifact = DatasetArtifact(
        host_path=telemetry_path,
        container_path=container_root / pilot.dataset_id / telemetry_path.name,
        table="IoTTelemetry",
        format="csv",
        mapping_reference="IoTTelemetryCsvMapping",
        expected_rows=len(pilot.telemetry),
        sha256=hashes.telemetry,
    )
    return WrittenPilotArtifacts(
        dataset_id=pilot.dataset_id,
        query_visible_directory=visible_directory,
        hidden_label_directory=private_directory,
        telemetry_path=telemetry_path,
        hidden_labels_path=hidden_labels_path,
        public_manifest_path=public_manifest_path,
        private_manifest_path=private_manifest_path,
        kusto_manifest_path=kusto_manifest_path,
        dataset_artifact=dataset_artifact,
        hashes=hashes,
        telemetry_rows=len(pilot.telemetry),
        device_count=len(devices),
        hidden_label_count=len(pilot.hidden_labels),
    )


def collect_repository_provenance(
    *,
    repository_root: Path | None = None,
    generated_at_utc: datetime | None = None,
) -> GenerationProvenance:
    """Collect local Git identity without making generation depend on Git."""
    active_root = repository_root or Path.cwd()
    commit = "unavailable"
    dirty: bool | None = None
    try:
        commit_result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=active_root,
            check=True,
            capture_output=True,
            text=True,
        )
        status_result = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=active_root,
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError):
        pass
    else:
        commit = commit_result.stdout.strip() or "unavailable"
        dirty = bool(status_result.stdout.strip())
    return GenerationProvenance(
        generated_at_utc=generated_at_utc or datetime.now(UTC),
        generator_git_commit=commit,
        git_dirty=dirty,
    )


def _content_payloads(pilot: GeneratedPilot) -> _ContentPayloads:
    return _ContentPayloads(
        telemetry=serialize_telemetry_csv(pilot.telemetry),
        device_context=_serialize_device_context(pilot),
        operating_states=_serialize_operating_states(pilot),
        hidden_labels=_serialize_hidden_labels(pilot.hidden_labels),
        resolved_config=canonical_json_bytes(resolved_generator_config(pilot.config)),
    )


def _hashes(payloads: _ContentPayloads) -> ArtifactHashes:
    return ArtifactHashes(
        telemetry=sha256_bytes(payloads.telemetry),
        device_context=sha256_bytes(payloads.device_context),
        operating_states=sha256_bytes(payloads.operating_states),
        hidden_labels=sha256_bytes(payloads.hidden_labels),
        resolved_config=sha256_bytes(payloads.resolved_config),
    )


def _serialize_device_context(pilot: GeneratedPilot) -> bytes:
    records: list[Mapping[str, object]] = []
    for scenario in sorted(pilot.scenarios, key=lambda item: item.scenario_id):
        for device in sorted(scenario.devices, key=lambda item: item.device_id):
            device_states = [
                state
                for state in scenario.states
                if state.device_id == device.device_id
            ]
            records.append(
                _device_context_record(
                    device,
                    effective_from=min(state.start for state in device_states),
                    effective_to=max(state.end for state in device_states),
                )
            )
    return b"".join(canonical_json_bytes(record) for record in records)


def _device_context_record(
    device: DeviceProfile,
    *,
    effective_from: datetime,
    effective_to: datetime,
) -> Mapping[str, object]:
    return {
        "ApprovedMaintenancePolicyId": device.approved_maintenance_policy_id,
        "AssetRole": device.asset_role,
        "AssetType": device.asset_type,
        "ContextVersion": device.context_version,
        "Criticality": device.criticality,
        "DeviceId": device.device_id,
        "EffectiveFrom": _datetime_text(effective_from),
        "EffectiveTo": _datetime_text(effective_to),
        "ExpectedSampleIntervalSeconds": device.expected_sample_interval_seconds,
        "ProductionLine": device.production_line,
        "SiteId": device.site_id,
        "TimezoneName": device.timezone_name,
    }


def _serialize_operating_states(pilot: GeneratedPilot) -> bytes:
    records: list[Mapping[str, object]] = []
    for scenario in sorted(pilot.scenarios, key=lambda item: item.scenario_id):
        for state in sorted(
            scenario.states,
            key=lambda item: (item.device_id, item.start, item.end, item.state),
        ):
            records.append(
                {
                    "DeviceId": state.device_id,
                    "End": _datetime_text(state.end),
                    "ScenarioId": scenario.scenario_id,
                    "Source": state.source,
                    "Start": _datetime_text(state.start),
                    "State": state.state,
                    "VisibleToQuery": state.visible_to_query,
                }
            )
    return b"".join(canonical_json_bytes(record) for record in records)


def _serialize_hidden_labels(
    labels: tuple[HiddenAnomalyInterval, ...],
) -> bytes:
    records = (
        {
            "anomaly_end": _datetime_text(label.anomaly_end),
            "anomaly_start": _datetime_text(label.anomaly_start),
            "anomaly_type": label.anomaly_type.value,
            "device_id": label.device_id,
            "expected_detection": label.expected_detection,
            "generator_version": label.generator_version,
            "label_id": label.label_id,
            "root_cause": label.root_cause,
            "scenario_id": label.scenario_id,
            "seed": label.seed,
            "severity": label.severity,
            "tolerance_after_seconds": label.tolerance_after_seconds,
            "tolerance_before_seconds": label.tolerance_before_seconds,
        }
        for label in labels
    )
    return b"".join(canonical_json_bytes(record) for record in records)


def _public_manifest(
    pilot: GeneratedPilot,
    *,
    provenance: GenerationProvenance,
    hashes: ArtifactHashes,
    device_count: int,
) -> Mapping[str, object]:
    return {
        "artifacts": {
            "device_context": "device_context.jsonl",
            "operating_states": "operating_states.jsonl",
            "telemetry": "iot_telemetry.csv",
        },
        "config_sha256": pilot.config_sha256,
        "content_hashes": {
            "device_context.jsonl": hashes.device_context,
            "iot_telemetry.csv": hashes.telemetry,
            "operating_states.jsonl": hashes.operating_states,
        },
        "dataset_id": pilot.dataset_id,
        "dataset_version": pilot.config.dataset_version,
        "generated_at_utc": _datetime_text(provenance.generated_at_utc),
        "generator_git_commit": provenance.generator_git_commit,
        "generator_version": pilot.config.generator_version,
        "git_dirty": provenance.git_dirty,
        "row_counts": {
            "DeviceContext": device_count,
            "IoTTelemetry": len(pilot.telemetry),
            "OperatingStateIntervals": sum(
                len(scenario.states) for scenario in pilot.scenarios
            ),
        },
        "scenario_ids": sorted(scenario.scenario_id for scenario in pilot.scenarios),
        "schema_version": 1,
        "seed": pilot.config.seed,
        "source": "synthetic",
        "split_version": pilot.config.split_version,
        "synthetic_data_only": True,
        "telemetry_schema_version": pilot.config.telemetry_schema_version,
    }


def _private_manifest(
    pilot: GeneratedPilot,
    *,
    provenance: GenerationProvenance,
    hashes: ArtifactHashes,
) -> Mapping[str, object]:
    return {
        "config_sha256": pilot.config_sha256,
        "content_hashes": {
            "device_context.jsonl": hashes.device_context,
            "hidden_labels.jsonl": hashes.hidden_labels,
            "iot_telemetry.csv": hashes.telemetry,
            "operating_states.jsonl": hashes.operating_states,
            "resolved_config.json": hashes.resolved_config,
        },
        "dataset_id": pilot.dataset_id,
        "dataset_version": pilot.config.dataset_version,
        "generated_at_utc": _datetime_text(provenance.generated_at_utc),
        "generator_git_commit": provenance.generator_git_commit,
        "generator_version": pilot.config.generator_version,
        "git_dirty": provenance.git_dirty,
        "label_version": pilot.config.label_version,
        "row_counts": {
            "HiddenAnomalyIntervals": len(pilot.hidden_labels),
            "IoTTelemetry": len(pilot.telemetry),
        },
        "scenario_catalog_version": pilot.config.scenario_catalog_version,
        "scenario_metadata": [
            {
                "anomaly_types": [
                    label.anomaly_type.value for label in scenario.hidden_labels
                ],
                "family": scenario.family.value,
                "label_ids": [label.label_id for label in scenario.hidden_labels],
                "scenario_id": scenario.scenario_id,
            }
            for scenario in sorted(pilot.scenarios, key=lambda item: item.scenario_id)
        ],
        "schema_version": 1,
        "seed": pilot.config.seed,
        "source": "synthetic",
        "split_version": pilot.config.split_version,
    }


def _kusto_manifest(
    pilot: GeneratedPilot,
    *,
    telemetry_path: Path,
    container_path: PurePosixPath,
    hashes: ArtifactHashes,
    device_count: int,
) -> Mapping[str, object]:
    minimum_duration = min(
        pilot.config.temperature.duration_minutes,
        pilot.config.rate.duration_minutes,
        pilot.config.missingness.duration_minutes,
    )
    analysis_start = pilot.config.start_time
    analysis_end = analysis_start + timedelta(
        seconds=(minimum_duration * 60 // 2) + pilot.config.timing.event_jitter_seconds
    )
    causal_events = [
        event
        for event in pilot.telemetry
        if analysis_start <= event.event_time < analysis_end
        and event.ingestion_time <= analysis_end
    ]
    causal_devices = {event.device_id for event in causal_events}
    return {
        "causal_window": {
            "analysis_end": _datetime_text(analysis_end),
            "analysis_start": _datetime_text(analysis_start),
            "availability_cutoff_field": "IngestionTime <= analysis_end",
            "event_time_interval": "[analysis_start, analysis_end)",
            "expected_devices": len(causal_devices),
            "expected_rows": len(causal_events),
        },
        "container_path": str(container_path),
        "expected_devices": device_count,
        "expected_rows": len(pilot.telemetry),
        "format": "csv",
        "host_path": _host_path_text(telemetry_path),
        "mapping_reference": "IoTTelemetryCsvMapping",
        "schema_version": 2,
        "sha256": hashes.telemetry,
        "source": "synthetic",
        "table": "IoTTelemetry",
    }


def _host_path_text(path: Path) -> str:
    if not path.is_absolute():
        return path.as_posix()
    try:
        return path.relative_to(Path.cwd()).as_posix()
    except ValueError:
        return path.as_posix()


def _datetime_text(value: datetime) -> str:
    return value.isoformat(timespec="microseconds").replace("+00:00", "Z")


def _real_text(value: float | None) -> str:
    if value is None:
        return ""
    text = format(value, ".6f").rstrip("0").rstrip(".")
    return text if text and text != "-0" else "0"
