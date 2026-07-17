"""Atomic local artifact writing and strict compiled-dataset reloading."""

from __future__ import annotations

import hashlib
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from cvf_iotql.compiler.audit import require_audit_clean
from cvf_iotql.compiler.models import (
    CompiledDataset,
    CompiledRecord,
    CoverageDisposition,
    DatasetManifest,
)
from cvf_iotql.compiler.serialization import (
    load_manifest_json,
    load_records_jsonl,
    manifest_json_bytes,
    records_jsonl_bytes,
)


class CompilerArtifactError(ValueError):
    """Raised when compiled artifacts are unsafe, stale, or inconsistent."""


@dataclass(frozen=True, slots=True)
class CompiledArtifactPaths:
    """Paths and identities for one local compiled dataset."""

    directory: Path
    records_path: Path
    manifest_path: Path
    records_sha256: str
    record_count: int


def write_compiled_artifacts(
    dataset: CompiledDataset, *, output_root: Path
) -> CompiledArtifactPaths:
    """Write deterministic JSONL and manifest files without partial replacement."""
    _require_safe_output_root(output_root)
    if dataset.manifest.records_filename != "records.jsonl":
        raise CompilerArtifactError("manifest records_filename is not allowlisted")
    _validate_manifest_links(dataset.records, dataset.manifest)
    _validate_counts(dataset.records, dataset.manifest)
    require_audit_clean(
        dataset.records,
        similarity_threshold=dataset.manifest.cross_split_similarity_threshold,
    )
    directory = output_root / dataset.manifest.dataset_id
    directory.mkdir(parents=True, exist_ok=True)
    records_path = directory / dataset.manifest.records_filename
    manifest_path = directory / "manifest.json"
    records_data = records_jsonl_bytes(dataset.records)
    manifest_data = manifest_json_bytes(dataset.manifest)
    observed_hash = hashlib.sha256(records_data).hexdigest()
    if observed_hash != dataset.manifest.records_sha256:
        raise CompilerArtifactError("in-memory records do not match manifest SHA-256")
    _write_exact(records_path, records_data)
    _write_exact(manifest_path, manifest_data)
    reloaded = load_compiled_artifacts(directory)
    if reloaded != dataset:
        raise CompilerArtifactError("compiled artifacts did not round-trip exactly")
    return CompiledArtifactPaths(
        directory=directory,
        records_path=records_path,
        manifest_path=manifest_path,
        records_sha256=observed_hash,
        record_count=len(dataset.records),
    )


def load_compiled_artifacts(directory: Path) -> CompiledDataset:
    """Reload and fully verify one compiled dataset directory."""
    manifest_path = directory / "manifest.json"
    try:
        manifest_data = manifest_path.read_bytes()
    except FileNotFoundError as error:
        raise CompilerArtifactError(
            f"compiled manifest does not exist: {manifest_path}"
        ) from error
    except OSError as error:
        raise CompilerArtifactError(f"cannot read {manifest_path}: {error}") from error
    manifest = load_manifest_json(manifest_data)
    if manifest.records_filename != "records.jsonl":
        raise CompilerArtifactError("manifest records_filename is not allowlisted")
    records_path = directory / manifest.records_filename
    try:
        records_data = records_path.read_bytes()
    except FileNotFoundError as error:
        raise CompilerArtifactError(
            f"compiled records do not exist: {records_path}"
        ) from error
    except OSError as error:
        raise CompilerArtifactError(f"cannot read {records_path}: {error}") from error
    observed_hash = hashlib.sha256(records_data).hexdigest()
    if observed_hash != manifest.records_sha256:
        raise CompilerArtifactError(
            "compiled records SHA-256 differs from the manifest"
        )
    records = load_records_jsonl(records_data)
    if any(
        record.dataset_id != manifest.dataset_id
        or record.dataset_version != manifest.dataset_version
        for record in records
    ):
        raise CompilerArtifactError("record dataset identity differs from manifest")
    _validate_manifest_links(records, manifest)
    _validate_counts(records, manifest)
    require_audit_clean(
        records,
        similarity_threshold=manifest.cross_split_similarity_threshold,
    )
    return CompiledDataset(records=records, manifest=manifest)


def _validate_manifest_links(
    records: tuple[CompiledRecord, ...], manifest: DatasetManifest
) -> None:
    if len(records) != manifest.record_count:
        raise CompilerArtifactError("manifest record_count differs from records")
    for record in records:
        provenance = record.provenance
        expected = (
            ("compiler_id", provenance.compiler_id, manifest.compiler_id),
            (
                "compiler_version",
                provenance.compiler_version,
                manifest.compiler_version,
            ),
            (
                "compiler_config_sha256",
                provenance.compiler_config_sha256,
                manifest.compiler_config_sha256,
            ),
            (
                "feedback_catalog_id",
                provenance.feedback_catalog_id,
                manifest.feedback_catalog_id,
            ),
            (
                "feedback_catalog_sha256",
                provenance.feedback_catalog_sha256,
                manifest.feedback_catalog_sha256,
            ),
            (
                "feedback_policy_id",
                provenance.feedback_policy_id,
                manifest.feedback_policy_id,
            ),
            (
                "feedback_policy_sha256",
                provenance.feedback_policy_sha256,
                manifest.feedback_policy_sha256,
            ),
            (
                "native_evidence_report_id",
                provenance.native_evidence_report_id,
                manifest.native_evidence_report_id,
            ),
            (
                "native_evidence_report_sha256",
                provenance.native_evidence_report_sha256,
                manifest.native_evidence_report_sha256,
            ),
        )
        for label, observed, manifest_value in expected:
            if observed != manifest_value:
                raise CompilerArtifactError(f"record {label} differs from manifest")
    resolutions = {item.mutation_code: item for item in manifest.requested_mutations}
    if any(record.mutation_code not in resolutions for record in records):
        raise CompilerArtifactError("record mutation is absent from requested scope")
    for code, resolution in resolutions.items():
        observed_episode_ids = tuple(
            dict.fromkeys(
                record.source_feedback_episode_id
                for record in records
                if record.mutation_code == code
            )
        )
        if resolution.disposition is CoverageDisposition.APPROVED_EPISODE:
            if observed_episode_ids != resolution.approved_episode_ids:
                raise CompilerArtifactError(
                    f"approved episode coverage differs for {code}"
                )
        elif observed_episode_ids:
            raise CompilerArtifactError(f"deferred mutation {code} has records")


def _validate_counts(
    records: tuple[CompiledRecord, ...], manifest: DatasetManifest
) -> None:
    dimensions = (
        (
            manifest.counts_by_record_type,
            Counter(record.record_type.value for record in records),
            "record type",
        ),
        (
            manifest.counts_by_scenario,
            Counter(record.source_scenario_family for record in records),
            "scenario",
        ),
        (
            manifest.counts_by_mutation,
            Counter(record.mutation_code for record in records),
            "mutation",
        ),
        (
            manifest.counts_by_split,
            Counter(record.split.value for record in records),
            "split",
        ),
    )
    for observed, expected, label in dimensions:
        observed_map = {entry.key: entry.count for entry in observed}
        if observed_map != dict(expected):
            raise CompilerArtifactError(f"manifest {label} counts differ from records")


def _write_exact(path: Path, data: bytes) -> None:
    if path.exists():
        try:
            existing = path.read_bytes()
        except OSError as error:
            raise CompilerArtifactError(
                f"cannot read existing {path}: {error}"
            ) from error
        if existing == data:
            return
        raise CompilerArtifactError(
            f"refusing to overwrite inconsistent compiled artifact: {path}"
        )
    temporary = path.with_name(f".{path.name}.tmp")
    try:
        temporary.write_bytes(data)
        temporary.replace(path)
    except OSError as error:
        temporary.unlink(missing_ok=True)
        raise CompilerArtifactError(f"cannot write {path}: {error}") from error


def _require_safe_output_root(output_root: Path) -> None:
    if not output_root.name:
        raise CompilerArtifactError("output root must be a named directory")
    resolved = output_root.resolve()
    private_root = Path("data/labels").resolve()
    if resolved == private_root or private_root in resolved.parents:
        raise CompilerArtifactError(
            "compiled records cannot be written inside the private label tree"
        )
