"""Research-integrity audit tests, including intentional contamination."""

from __future__ import annotations

from dataclasses import replace

import pytest

from cvf_iotql.compiler import (
    AuditCode,
    CompilerAuditError,
    DatasetSplit,
    audit_compiled_records,
    compile_feedback_dataset,
    load_compiler_config,
    require_audit_clean,
)


def test_clean_compiled_records_have_no_audit_findings() -> None:
    records = compile_feedback_dataset(load_compiler_config()).records
    assert audit_compiled_records(records, similarity_threshold=0.98) == ()


def test_private_model_visible_content_fails_leakage_audit() -> None:
    records = compile_feedback_dataset(load_compiler_config()).records
    first = records[0]
    contaminated = replace(
        first,
        prompt=replace(first.prompt, context_title="Use HiddenAnomaly label-private"),
    )
    findings = audit_compiled_records(
        (contaminated, *records[1:]), similarity_threshold=0.98
    )

    assert AuditCode.PRIVATE_CONTENT in {finding.code for finding in findings}
    with pytest.raises(CompilerAuditError):
        require_audit_clean((contaminated, *records[1:]), similarity_threshold=0.98)


def test_intentional_duplicate_payload_fails_duplicate_audit() -> None:
    records = compile_feedback_dataset(load_compiler_config()).records
    duplicate = replace(records[0], record_id="compiled-sft-intentional-duplicate")
    findings = audit_compiled_records((*records, duplicate), similarity_threshold=0.98)

    assert AuditCode.DUPLICATE_PAYLOAD in {finding.code for finding in findings}


def test_seed_derivative_crossing_split_fails_leakage_audit() -> None:
    records = compile_feedback_dataset(load_compiler_config()).records
    first = records[0]
    assert first.split is DatasetSplit.TRAIN
    crossed = replace(
        first,
        record_id="compiled-sft-intentional-cross-split",
        split=DatasetSplit.TEST,
    )
    findings = audit_compiled_records((*records, crossed), similarity_threshold=0.98)

    codes = {finding.code for finding in findings}
    assert AuditCode.PROTECTED_SPLIT_CROSSING in codes
    assert AuditCode.CROSS_SPLIT_DUPLICATE in codes


def test_intentional_cross_split_near_duplicate_fails_similarity_audit() -> None:
    records = compile_feedback_dataset(load_compiler_config()).records
    first = records[0]
    near_duplicate = replace(
        first,
        record_id="compiled-sft-intentional-near-duplicate",
        split=DatasetSplit.TEST,
        prompt=replace(
            first.prompt,
            observable_conditions=(
                *first.prompt.observable_conditions,
                "one additional observable qualifier",
            ),
        ),
    )
    findings = audit_compiled_records(
        (*records, near_duplicate), similarity_threshold=0.90
    )

    assert AuditCode.CROSS_SPLIT_NEAR_DUPLICATE in {
        finding.code for finding in findings
    }
