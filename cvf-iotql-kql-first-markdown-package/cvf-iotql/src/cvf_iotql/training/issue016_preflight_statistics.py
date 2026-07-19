"""Deterministic successor statistics for the immutable Issue 016 preflight."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import cast

from cvf_iotql.baselines.artifacts import (
    load_baseline_run_manifest,
    load_raw_generation_artifact,
)
from cvf_iotql.baselines.candidate_diagnostics import (
    CandidateDiagnostics,
    candidate_diagnostics_from_payload,
    candidate_diagnostics_payload_sha256,
    candidate_diagnostics_to_payload,
    derive_candidate_diagnostics,
)
from cvf_iotql.baselines.models import (
    BaselineManifestReference,
    RawGenerationArtifact,
)
from cvf_iotql.baselines.serialization import (
    baseline_run_json_bytes,
    raw_artifact_json_bytes,
)
from cvf_iotql.baselines.terminal_reranking import (
    load_terminal_reranking_policy,
    load_terminal_selection,
    rerank_terminal_baseline_run,
    terminal_selection_json_bytes,
)

SOURCE_ATTESTATION_PATH = Path(
    "experiments/attestations/issue-016-terminal-gemma-preflight-v1.json"
)
STATISTICS_ATTESTATION_PATH = Path(
    "experiments/attestations/issue-016-terminal-gemma-preflight-statistics-v2.json"
)
SOURCE_ATTESTATION_FILE_SHA256 = (
    "8f1f9861844351866e6da3db0a93e7a76148a9722a97371853cdf1bedd7b7e03"
)
SOURCE_ATTESTATION_PAYLOAD_SHA256 = (
    "4a015171425666e4ff57d1502e011949c2feecac2014ea3df9f8a94d4021059e"
)
SOURCE_CUSTODY_FILE_SHA256 = (
    "37528b279ae554c9e4a348fb1cbd929e8d9a36b3456d2c825031fff4f49e07fc"
)
SOURCE_RUN_FILE_SHA256 = (
    "e17606a7eca18eb111757751992913a053f2e79dd57f72f4d8199f0576e3348a"
)
SOURCE_SELECTION_FILE_SHA256 = (
    "3e317ca2235b93c192bb080f5dbbfcb89b8fb812a596c309ad579ce27452f795"
)
SOURCE_COMMIT = "06be01996db3eb369fd7832b4b8ac14a232666b1"
DERIVATION_SOURCE_PATHS = (
    Path("src/cvf_iotql/baselines/candidate_diagnostics.py"),
    Path("src/cvf_iotql/training/issue016_preflight_statistics.py"),
    Path("scripts/build_issue_016_preflight_statistics.py"),
)


class PreflightStatisticsError(ValueError):
    """Raised when preserved preflight custody or derived statistics differ."""


@dataclass(frozen=True, slots=True)
class PreflightStatisticsArtifacts:
    """Deterministic successor attestation bytes and digests."""

    attestation: dict[str, object]
    attestation_bytes: bytes
    file_sha256: str
    payload_sha256: str
    diagnostics: CandidateDiagnostics


@dataclass(frozen=True, slots=True)
class PreflightStatisticsValidation:
    """Validation result that records no model or protected-data access."""

    attestation_id: str
    file_sha256: str
    payload_sha256: str
    configured_candidate_count: int
    protected_artifact_opens: tuple[str, ...]
    real_model_replay_performed: bool
    final_test_opened: bool


def build_preflight_statistics_artifacts() -> PreflightStatisticsArtifacts:
    """Derive exact statistics from preserved artifacts without provider access."""
    source_data = _read_exact(
        SOURCE_ATTESTATION_PATH,
        expected_sha256=SOURCE_ATTESTATION_FILE_SHA256,
        label="source preflight attestation",
    )
    source = _object(json.loads(source_data), label="source preflight attestation")
    if _payload_sha256(source) != SOURCE_ATTESTATION_PAYLOAD_SHA256:
        raise PreflightStatisticsError("source attestation payload hash differs")
    outputs = _object(source.get("immutable_outputs"), label="immutable outputs")
    run_binding = _object(outputs.get("run_manifest"), label="run manifest binding")
    selection_binding = _object(
        outputs.get("terminal_selection"), label="selection binding"
    )
    custody_binding = _object(outputs.get("custody"), label="custody binding")
    run_path = Path(_text(run_binding, "path"))
    selection_path = Path(_text(selection_binding, "path"))
    custody_path = Path(_text(custody_binding, "path"))
    run_data = _read_exact(
        run_path,
        expected_sha256=SOURCE_RUN_FILE_SHA256,
        label="source run manifest",
    )
    selection_data = _read_exact(
        selection_path,
        expected_sha256=SOURCE_SELECTION_FILE_SHA256,
        label="source terminal selection",
    )
    custody_data = _read_exact(
        custody_path,
        expected_sha256=SOURCE_CUSTODY_FILE_SHA256,
        label="source preflight custody",
    )
    if (
        _text(run_binding, "file_sha256") != SOURCE_RUN_FILE_SHA256
        or _text(selection_binding, "file_sha256") != SOURCE_SELECTION_FILE_SHA256
        or _text(custody_binding, "file_sha256") != SOURCE_CUSTODY_FILE_SHA256
    ):
        raise PreflightStatisticsError("source artifact binding hash differs")
    run = load_baseline_run_manifest(run_path)
    selection = load_terminal_selection(selection_path)
    if baseline_run_json_bytes(run) != run_data:
        raise PreflightStatisticsError("run manifest byte-exact reload failed")
    if terminal_selection_json_bytes(selection) != selection_data:
        raise PreflightStatisticsError("selection byte-exact reload failed")
    raw_artifacts, raw_bindings = _load_raw_artifacts(
        source,
        run_path=run_path,
    )
    environment = _environment_identity(source)
    diagnostics = derive_candidate_diagnostics(
        run,
        selection,
        requests=tuple(raw.request for raw in raw_artifacts),
        raw_artifacts=raw_artifacts,
        environment_identity_sha256=_text(environment, "identity_sha256"),
    )
    if (
        candidate_diagnostics_from_payload(
            candidate_diagnostics_to_payload(diagnostics)
        )
        != diagnostics
    ):
        raise PreflightStatisticsError("candidate diagnostics round-trip failed")
    manifest_reference = BaselineManifestReference(
        manifest_id=selection.source_run_manifest_id,
        relative_path=PurePosixPath(run_path.as_posix()),
        manifest_sha256=SOURCE_RUN_FILE_SHA256,
    )
    recomputed = rerank_terminal_baseline_run(
        run,
        source_run_manifest=manifest_reference,
        policy=load_terminal_reranking_policy(),
        created_at=datetime.fromisoformat(
            selection.created_at_utc.replace("Z", "+00:00")
        ),
    )
    if recomputed != selection:
        raise PreflightStatisticsError("stored selection recomputation differs")
    custody = _object(json.loads(custody_data), label="preflight custody")
    source_repository = _object(custody.get("repository"), label="custody repository")
    if (
        source_repository.get("git_commit") != SOURCE_COMMIT
        or source_repository.get("git_dirty") is not False
    ):
        raise PreflightStatisticsError("source launch repository identity differs")
    body: dict[str, object] = {
        "schema_version": 2,
        "attestation_id": "issue-016-terminal-gemma-preflight-statistics-v2",
        "attestation_version": 2,
        "run_id": source["run_id"],
        "classification": {
            "engineering_only": True,
            "scientific_comparison_eligible": False,
            "warm_start_eligible": False,
            "research_result": False,
            "performance_benchmark": False,
        },
        "source_attestation": {
            "path": SOURCE_ATTESTATION_PATH.as_posix(),
            "file_sha256": SOURCE_ATTESTATION_FILE_SHA256,
            "payload_sha256": SOURCE_ATTESTATION_PAYLOAD_SHA256,
        },
        "derivation": {
            "policy_id": "stored-candidate-custody-statistics-v1",
            "source_file_sha256": {
                path.as_posix(): _sha256(path.read_bytes())
                for path in DERIVATION_SOURCE_PATHS
            },
            "model_provider_invoked": False,
            "protected_artifact_opens": [],
        },
        "preserved_artifacts": {
            "custody": {
                "path": custody_path.as_posix(),
                "file_sha256": SOURCE_CUSTODY_FILE_SHA256,
            },
            "run_manifest": {
                "path": run_path.as_posix(),
                "file_sha256": SOURCE_RUN_FILE_SHA256,
            },
            "terminal_selection": {
                "path": selection_path.as_posix(),
                "file_sha256": SOURCE_SELECTION_FILE_SHA256,
            },
            "raw_candidates": raw_bindings,
            "historical_artifacts_modified": False,
        },
        "environment_identity": environment,
        "candidate_diagnostics": candidate_diagnostics_to_payload(diagnostics),
        "candidate_diagnostics_payload_sha256": (
            candidate_diagnostics_payload_sha256(diagnostics)
        ),
        "provider_requests": [
            {
                "candidate_number": raw.request.candidate_number,
                "generation_seed_argument": raw.request.seed,
                "request_id": raw.request.request_id,
                "provider_request_id": raw.result.provider_request_id,
                "raw_response_sha256": raw.raw_response_sha256,
                "sampling_enabled": raw.request.decoding.do_sample,
                "environment_identity_sha256": environment["identity_sha256"],
            }
            for raw in raw_artifacts
        ],
        "reproducibility_scope": {
            "artifact_reproducibility": {
                "byte_exact_raw_artifact_reload_required": True,
                "byte_exact_raw_artifact_reload_observed": True,
                "byte_exact_run_manifest_reload_required": True,
                "byte_exact_run_manifest_reload_observed": True,
                "byte_exact_selection_reload_required": True,
                "byte_exact_selection_reload_observed": True,
                "exact_selection_recomputation_required": True,
                "exact_selection_recomputation_observed": True,
                "provider_seed_arguments_recorded": True,
                "candidate_numbers_recorded": True,
                "request_ids_recorded": True,
                "environment_identity_recorded": True,
                "original_provider_outputs_immutable": True,
                "scientific_evaluation_uses_original_immutable_outputs": True,
            },
            "model_regeneration": {
                "real_model_replay_performed": False,
                "byte_identical_regeneration_required": False,
                "gpu_or_model_regeneration_may_be_nondeterministic": True,
                "regenerated_outputs_may_replace_original_outputs": False,
                "optional_same_seed_real_model_diagnostic_allowed": True,
                "raw_hash_equality_is_approval_criterion": False,
            },
            "deterministic_provider_double_seed_forwarding_tests_required": True,
        },
        "custody": {
            "diagnostics_are_descriptive_only": True,
            "diagnostics_enter_model_prompts": False,
            "diagnostics_modify_primary_selector": False,
            "hidden_labels_used": False,
            "native_result_rows_used": False,
            "behavioral_scores_used": False,
            "validation_artifact_opened": False,
            "final_test_artifact_opened": False,
            "protected_artifact_opens": [],
            "model_provider_invoked": False,
            "model_training_performed": False,
        },
    }
    body["attestation_payload_sha256"] = _payload_sha256(body)
    data = _pretty_json_bytes(body)
    return PreflightStatisticsArtifacts(
        attestation=body,
        attestation_bytes=data,
        file_sha256=_sha256(data),
        payload_sha256=cast(str, body["attestation_payload_sha256"]),
        diagnostics=diagnostics,
    )


def validate_preflight_statistics_attestation(
    path: Path = STATISTICS_ATTESTATION_PATH,
) -> PreflightStatisticsValidation:
    """Validate exact successor bytes without protected reads or model access."""
    expected = build_preflight_statistics_artifacts()
    try:
        observed = path.read_bytes()
    except OSError as error:
        raise PreflightStatisticsError(
            f"cannot read statistics attestation: {error}"
        ) from error
    if observed != expected.attestation_bytes:
        raise PreflightStatisticsError(
            "statistics attestation differs from deterministic derivation"
        )
    payload = _object(json.loads(observed), label="statistics attestation")
    custody = _object(payload.get("custody"), label="attestation custody")
    regeneration = _object(
        _object(
            payload.get("reproducibility_scope"), label="reproducibility scope"
        ).get("model_regeneration"),
        label="model regeneration",
    )
    if (
        custody.get("protected_artifact_opens") != []
        or custody.get("final_test_artifact_opened") is not False
        or custody.get("model_provider_invoked") is not False
        or regeneration.get("real_model_replay_performed") is not False
    ):
        raise PreflightStatisticsError("statistics attestation custody differs")
    return PreflightStatisticsValidation(
        attestation_id=_text(payload, "attestation_id"),
        file_sha256=_sha256(observed),
        payload_sha256=_text(payload, "attestation_payload_sha256"),
        configured_candidate_count=expected.diagnostics.configured_candidate_count,
        protected_artifact_opens=(),
        real_model_replay_performed=False,
        final_test_opened=False,
    )


def _load_raw_artifacts(
    source: Mapping[str, object],
    *,
    run_path: Path,
) -> tuple[tuple[RawGenerationArtifact, ...], list[dict[str, object]]]:
    outputs = _object(source.get("immutable_outputs"), label="immutable outputs")
    raw_items = _array(outputs, "raw_candidates")
    artifacts: list[RawGenerationArtifact] = []
    bindings: list[dict[str, object]] = []
    for value in sorted(
        raw_items,
        key=lambda item: _integer(
            _object(item, label="raw binding"), "candidate_number"
        ),
    ):
        binding = _object(value, label="raw binding")
        number = _integer(binding, "candidate_number")
        path = run_path.parent / f"candidate-{number:03d}-retry-000.raw.json"
        data = _read_exact(
            path,
            expected_sha256=_text(binding, "file_sha256"),
            label=f"raw candidate {number}",
        )
        raw = load_raw_generation_artifact(path)
        if raw_artifact_json_bytes(raw) != data:
            raise PreflightStatisticsError("raw artifact byte-exact reload failed")
        if raw.raw_response_sha256 != _text(binding, "raw_response_sha256"):
            raise PreflightStatisticsError("raw response hash binding differs")
        artifacts.append(raw)
        bindings.append(
            {
                "candidate_number": number,
                "path": path.as_posix(),
                "file_sha256": _sha256(data),
                "raw_response_sha256": raw.raw_response_sha256,
            }
        )
    return tuple(artifacts), bindings


def _environment_identity(source: Mapping[str, object]) -> dict[str, object]:
    model_stack = _object(source.get("model_stack"), label="model stack")
    source_identity = _object(source.get("source"), label="source identity")
    identity_payload: dict[str, object] = {
        "model_stack": model_stack,
        "source": source_identity,
    }
    identity_sha256 = _sha256(_canonical_json_bytes(identity_payload))
    return {
        "identity_id": "issue-016-terminal-gemma-preflight-environment-v1",
        "identity_sha256": identity_sha256,
        "model_stack": model_stack,
        "source": source_identity,
    }


def _read_exact(path: Path, *, expected_sha256: str, label: str) -> bytes:
    try:
        data = path.read_bytes()
    except OSError as error:
        raise PreflightStatisticsError(f"cannot read {label}: {error}") from error
    if _sha256(data) != expected_sha256:
        raise PreflightStatisticsError(f"{label} file SHA-256 differs")
    return data


def _payload_sha256(value: Mapping[str, object]) -> str:
    body = dict(value)
    for key in (
        "attestation_payload_sha256",
        "protocol_payload_sha256",
        "request_payload_sha256",
    ):
        body.pop(key, None)
    return _sha256(_canonical_json_bytes(body))


def _pretty_json_bytes(value: Mapping[str, object]) -> bytes:
    return (
        json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False).encode("utf-8")
        + b"\n"
    )


def _canonical_json_bytes(value: Mapping[str, object]) -> bytes:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")


def _sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _object(value: object, *, label: str) -> dict[str, object]:
    if not isinstance(value, dict) or any(not isinstance(key, str) for key in value):
        raise PreflightStatisticsError(f"{label} must be an object")
    return cast(dict[str, object], value)


def _array(payload: Mapping[str, object], key: str) -> list[object]:
    value = payload.get(key)
    if not isinstance(value, list):
        raise PreflightStatisticsError(f"{key} must be an array")
    return cast(list[object], value)


def _text(payload: Mapping[str, object], key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value:
        raise PreflightStatisticsError(f"{key} must be non-empty text")
    return value


def _integer(payload: Mapping[str, object], key: str) -> int:
    value = payload.get(key)
    if isinstance(value, bool) or not isinstance(value, int):
        raise PreflightStatisticsError(f"{key} must be an integer")
    return value
