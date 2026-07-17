"""Immutable model-engineering manifest and adapter hashing tests."""

import json
from pathlib import Path

import pytest

from cvf_iotql.models import load_gemma4_model_config
from cvf_iotql.training import (
    ManifestError,
    ModelInspection,
    PreflightManifest,
    RunStatus,
    hash_directory,
    verify_manifest_bytes,
)
from cvf_iotql.training.manifests import (
    RepositoryIdentity,
    write_manifest,
)
from cvf_iotql.training.runtime import (
    CudaMemory,
    ParameterInspection,
    RuntimeEnvironment,
    TrainableParameterError,
    inspect_trainable_parameters,
)


class _Parameter:
    def __init__(self, count: int, *, trainable: bool) -> None:
        self._count = count
        self.requires_grad = trainable

    def numel(self) -> int:
        return self._count


class _QuantizedModel:
    def named_parameters(self) -> tuple[tuple[str, _Parameter], ...]:
        return (
            (
                "base.language_model.layer.q_proj.lora_A.default.weight",
                _Parameter(16, trainable=True),
            ),
            (
                "base.language_model.layer.q_proj.base.weight",
                _Parameter(40, trainable=False),
            ),
        )

    def get_nb_trainable_parameters(self) -> tuple[int, int]:
        return (16, 1000)


def _manifest() -> PreflightManifest:
    model = load_gemma4_model_config()
    return PreflightManifest(
        schema_version=1,
        artifact_kind="gemma4_preflight",
        run_id="preflight-unit-v1",
        created_at_utc="2026-07-17T10:00:00Z",
        completed_at_utc="2026-07-17T10:00:01Z",
        status=RunStatus.COMPLETED,
        smoke_only=True,
        research_result=False,
        final_test_records_used=False,
        model=model.descriptor,
        model_config_sha256=model.config_sha256,
        repository=RepositoryIdentity("a" * 40, "master", True),
        environment=RuntimeEnvironment(
            python_version="3.13.12",
            platform="linux",
            architecture="x86_64",
            dependency_versions=(("torch", "test"),),
            cuda_runtime="13.0",
            cuda_driver="test",
            gpu_name="test-gpu",
            gpu_total_memory_bytes=1024,
        ),
        inspection=ModelInspection(
            chat_template_sha256="b" * 64,
            vocabulary_size_before=262144,
            vocabulary_size_after=262144,
            compute_dtype="bfloat16",
            parameters=ParameterInspection(
                target_module_policy="peft-gemma4-default-v1",
                resolved_target_modules=(r".*language_model\..*\.(q_proj|v_proj)",),
                trainable_parameter_names=(
                    "base.language_model.layer.lora_A.default.weight",
                ),
                trainable_parameter_count=16,
                total_parameter_count=1000,
            ),
        ),
        memory=CudaMemory(512, 768),
        failure=None,
    )


def test_manifest_round_trips_and_refuses_overwrite(tmp_path: Path) -> None:
    path = tmp_path / "manifest.json"
    written = write_manifest(path, _manifest())

    assert written.path == path
    assert (
        verify_manifest_bytes(path.read_bytes())
        == json.loads(path.read_text(encoding="utf-8"))["manifest_sha256"]
    )
    with pytest.raises(ManifestError, match="refusing to overwrite"):
        write_manifest(path, _manifest())


def test_manifest_verifier_rejects_tampering(tmp_path: Path) -> None:
    path = tmp_path / "manifest.json"
    write_manifest(path, _manifest())
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["status"] = "failed"
    tampered = (
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode() + b"\n"
    )

    with pytest.raises(ManifestError, match="does not match"):
        verify_manifest_bytes(tampered)


def test_adapter_tree_hash_binds_paths_and_bytes(tmp_path: Path) -> None:
    adapter = tmp_path / "adapter"
    adapter.mkdir()
    (adapter / "adapter_config.json").write_text("{}\n", encoding="utf-8")
    (adapter / "adapter_model.safetensors").write_bytes(b"adapter")

    first = hash_directory(adapter)
    second = hash_directory(adapter)
    (adapter / "adapter_model.safetensors").write_bytes(b"changed")

    assert first == second
    assert hash_directory(adapter) != first


def test_parameter_inspection_uses_peft_quantization_aware_total() -> None:
    inspection = inspect_trainable_parameters(
        _QuantizedModel(),
        target_module_policy="peft-gemma4-default-v1",
        resolved_target_modules=(r".*language_model\..*\.(q_proj|v_proj)",),
    )

    assert inspection.trainable_parameter_count == 16
    assert inspection.total_parameter_count == 1000


def test_parameter_inspection_rejects_peft_count_disagreement() -> None:
    model = _QuantizedModel()
    model.get_nb_trainable_parameters = lambda: (15, 1000)  # type: ignore[method-assign]

    with pytest.raises(TrainableParameterError, match="counts differ"):
        inspect_trainable_parameters(
            model,
            target_module_policy="peft-gemma4-default-v1",
            resolved_target_modules=(r".*language_model\..*\.(q_proj|v_proj)",),
        )
