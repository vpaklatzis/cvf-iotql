"""Atomic immutable recording of raw model responses before evaluation."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path, PurePosixPath
from typing import Protocol

from cvf_iotql.baselines.models import RawGenerationArtifact, RawOutputReference
from cvf_iotql.baselines.serialization import (
    load_raw_artifact_json,
    raw_artifact_json_bytes,
)


class BaselineArtifactError(ValueError):
    """Raised when raw-output persistence cannot prove an immutable record."""


class RawOutputRecorder(Protocol):
    """Persistence boundary that must complete before parsing or execution."""

    def record(self, artifact: RawGenerationArtifact) -> RawOutputReference:
        """Durably record one exact raw provider response."""


class LocalRawOutputRecorder:
    """Filesystem recorder that refuses inconsistent or private-root writes."""

    def __init__(self, output_root: Path) -> None:
        _require_safe_output_root(output_root)
        self._output_root = output_root

    def record(self, artifact: RawGenerationArtifact) -> RawOutputReference:
        """Atomically write, reload, hash, and reference one raw response."""
        for label, value in (
            ("run_id", artifact.run_id),
            ("case_id", artifact.case_id),
        ):
            if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", value) is None:
                raise BaselineArtifactError(f"{label} is not path-safe")
        relative_path = PurePosixPath(
            artifact.run_id,
            artifact.method.value,
            artifact.case_id,
            (
                f"candidate-{artifact.request.candidate_number:03d}-"
                f"retry-{artifact.request.retry_number:03d}.raw.json"
            ),
        )
        path = self._output_root.joinpath(*relative_path.parts)
        data = raw_artifact_json_bytes(artifact)
        _write_exact(path, data)
        reloaded = load_raw_generation_artifact(path)
        if reloaded != artifact:
            raise BaselineArtifactError("raw output did not round-trip exactly")
        artifact_hash = hashlib.sha256(data).hexdigest()
        return RawOutputReference(
            artifact_id=(
                f"raw-{artifact.run_id}-{artifact.method.value}-{artifact.case_id}-"
                f"c{artifact.request.candidate_number}-r{artifact.request.retry_number}"
            ),
            relative_path=relative_path,
            artifact_sha256=artifact_hash,
            raw_response_sha256=artifact.raw_response_sha256,
        )


def load_raw_generation_artifact(path: Path) -> RawGenerationArtifact:
    """Load and validate one exact newline-terminated raw output artifact."""
    try:
        data = path.read_bytes()
    except FileNotFoundError as error:
        raise BaselineArtifactError(f"raw output does not exist: {path}") from error
    except OSError as error:
        raise BaselineArtifactError(
            f"cannot read raw output {path}: {error}"
        ) from error
    try:
        artifact = load_raw_artifact_json(data)
    except ValueError as error:
        raise BaselineArtifactError(f"invalid raw output {path}: {error}") from error
    observed_hash = hashlib.sha256(
        artifact.result.raw_response_text.encode("utf-8")
    ).hexdigest()
    if observed_hash != artifact.raw_response_sha256:
        raise BaselineArtifactError("raw response SHA-256 is inconsistent")
    return artifact


def _write_exact(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        try:
            existing = path.read_bytes()
        except OSError as error:
            raise BaselineArtifactError(
                f"cannot read existing {path}: {error}"
            ) from error
        if existing == data:
            return
        raise BaselineArtifactError(
            f"refusing to overwrite inconsistent raw output: {path}"
        )
    temporary = path.with_name(f".{path.name}.tmp")
    try:
        temporary.write_bytes(data)
        temporary.replace(path)
    except OSError as error:
        temporary.unlink(missing_ok=True)
        raise BaselineArtifactError(
            f"cannot write raw output {path}: {error}"
        ) from error


def _require_safe_output_root(output_root: Path) -> None:
    if not output_root.name:
        raise BaselineArtifactError("raw output root must be a named directory")
    resolved = output_root.resolve()
    private_root = Path("data/labels").resolve()
    if resolved == private_root or private_root in resolved.parents:
        raise BaselineArtifactError(
            "raw model outputs cannot be written inside the private label tree"
        )
