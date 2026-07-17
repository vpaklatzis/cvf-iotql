"""Local compiled artifact writing and verification tests."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from cvf_iotql.compiler import (
    CompiledDataset,
    CompilerArtifactError,
    compile_feedback_dataset,
    load_compiled_artifacts,
    load_compiler_config,
    write_compiled_artifacts,
)


def test_compiled_artifacts_write_and_reload_exactly(tmp_path: Path) -> None:
    dataset = compile_feedback_dataset(load_compiler_config())

    paths = write_compiled_artifacts(dataset, output_root=tmp_path)
    reloaded = load_compiled_artifacts(paths.directory)

    assert reloaded == dataset
    assert paths.record_count == 27
    assert paths.records_sha256 == dataset.manifest.records_sha256
    assert paths.records_path.read_bytes().endswith(b"\n")


def test_tampered_records_fail_manifest_hash_check(tmp_path: Path) -> None:
    dataset = compile_feedback_dataset(load_compiler_config())
    paths = write_compiled_artifacts(dataset, output_root=tmp_path)
    paths.records_path.write_bytes(paths.records_path.read_bytes() + b"\n")

    with pytest.raises(CompilerArtifactError, match="SHA-256 differs"):
        load_compiled_artifacts(paths.directory)


def test_manifest_identity_must_match_record_provenance(tmp_path: Path) -> None:
    dataset = compile_feedback_dataset(load_compiler_config())
    tampered = CompiledDataset(
        records=dataset.records,
        manifest=replace(
            dataset.manifest,
            feedback_catalog_id="tampered-feedback-catalog",
        ),
    )

    with pytest.raises(CompilerArtifactError, match="catalog_id differs"):
        write_compiled_artifacts(tampered, output_root=tmp_path)
