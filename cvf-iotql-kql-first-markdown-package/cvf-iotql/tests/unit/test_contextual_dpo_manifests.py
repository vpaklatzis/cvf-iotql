"""Machine-readable contextual training-manifest invariants."""

import json
from dataclasses import replace
from pathlib import Path

import pytest

from cvf_iotql.training import (
    FailureRecord,
    RunStatus,
    build_contextual_preference_dataset,
    load_contextual_dpo_training_config,
    resolved_contextual_dpo_run_sha256,
    verify_manifest_bytes,
)
from cvf_iotql.training.contextual_dpo import _contextual_manifest
from cvf_iotql.training.manifests import (
    RepositoryIdentity,
    utc_now_text,
    write_manifest,
)
from cvf_iotql.training.runtime import CudaMemory

REPOSITORY = RepositoryIdentity(
    git_commit="a" * 40,
    git_branch="unit",
    git_dirty=False,
    git_tree="b" * 40,
    source_tree_sha256="c" * 64,
)


def test_failed_contextual_manifest_preserves_complete_data_and_method_identity(
    tmp_path: Path,
) -> None:
    config = load_contextual_dpo_training_config()
    dataset = build_contextual_preference_dataset(config)
    manifest = _contextual_manifest(
        config=config,
        run_id="contextual-manifest-unit",
        created=utc_now_text(),
        status=RunStatus.FAILED,
        run_config_hash=resolved_contextual_dpo_run_sha256(config, max_steps=1),
        code_hash=config.expected_code_sha256,
        dataset=dataset,
        rendered_dataset=None,
        environment=None,
        inspection=None,
        memory=CudaMemory(None, None),
        effective_steps=1,
        optimizer_steps=0,
        final_loss=None,
        reference_before=None,
        reference_after=None,
        fixed_reference_unchanged=False,
        reference_logps=None,
        reference_logps_reloaded=False,
        truncation_record=None,
        truncation_passed=False,
        diagnostics_record=None,
        adapter_path=None,
        adapter_hash=None,
        failure=FailureRecord(
            stage="optimization",
            error_type="RuntimeError",
            message="synthetic unit failure",
        ),
        repository=REPOSITORY,
    )

    written = write_manifest(tmp_path / "manifest.json", manifest)
    payload = json.loads(written.path.read_bytes())

    assert (
        verify_manifest_bytes(written.path.read_bytes()) == payload["manifest_sha256"]
    )
    assert payload["method"] == "contextual_preservation_dpo_qlora"
    assert payload["code_sha256"] == config.expected_code_sha256
    assert payload["ordinary_profile_config_sha256"] == (
        config.ordinary_dpo_config.config_sha256
    )
    assert payload["ordinary_baseline_preference_dataset_sha256"] == (
        config.expected_ordinary_dataset_sha256
    )
    assert payload["preference_dataset_sha256"] == (
        config.expected_contextual_dataset_sha256
    )
    assert payload["selected_preference_count"] == 3
    assert payload["selected_preservation_count"] == 3
    assert payload["selected_transfer_count"] == 3
    assert payload["near_twin_leakage_audit_passed"] is True
    assert payload["final_test_records_used"] is False
    assert payload["hidden_labels_available_to_model"] is False
    assert payload["performance_benchmark"] is False


def test_completed_contextual_manifest_rejects_missing_runtime_artifacts() -> None:
    config = load_contextual_dpo_training_config()
    dataset = build_contextual_preference_dataset(config)
    failed = _contextual_manifest(
        config=config,
        run_id="contextual-incomplete-unit",
        created=utc_now_text(),
        status=RunStatus.FAILED,
        run_config_hash=resolved_contextual_dpo_run_sha256(config, max_steps=1),
        code_hash=config.expected_code_sha256,
        dataset=dataset,
        rendered_dataset=None,
        environment=None,
        inspection=None,
        memory=CudaMemory(None, None),
        effective_steps=1,
        optimizer_steps=0,
        final_loss=None,
        reference_before=None,
        reference_after=None,
        fixed_reference_unchanged=False,
        reference_logps=None,
        reference_logps_reloaded=False,
        truncation_record=None,
        truncation_passed=False,
        diagnostics_record=None,
        adapter_path=None,
        adapter_hash=None,
        failure=FailureRecord(
            stage="optimization",
            error_type="RuntimeError",
            message="synthetic unit failure",
        ),
        repository=REPOSITORY,
    )

    with pytest.raises(ValueError, match="lacks required measured outputs"):
        replace(failed, status=RunStatus.COMPLETED, failure=None)
