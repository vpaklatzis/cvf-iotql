"""Strict JSON serialization for compiled feedback records and manifests."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import fields, is_dataclass
from enum import Enum
from typing import cast

from cvf_iotql.compiler.models import (
    CompiledOutput,
    CompiledRecord,
    CompiledRecordType,
    ContextBinding,
    CoverageDisposition,
    DatasetManifest,
    DatasetSplit,
    DimensionCount,
    ModelPrompt,
    MutationCoverageResolution,
    NativeEvidenceBinding,
    PromptFeedback,
    PromptMode,
    PublicEvidenceReference,
    RecordProvenance,
    ReviewApproval,
    SourceFeedback,
)


class CompilerSerializationError(ValueError):
    """Raised when compiled JSON does not match the strict schema."""


def record_to_payload(record: CompiledRecord) -> dict[str, object]:
    """Return a JSON-compatible payload for one typed record."""
    return cast(dict[str, object], _machine_value(record))


def manifest_to_payload(manifest: DatasetManifest) -> dict[str, object]:
    """Return a JSON-compatible payload for one typed manifest."""
    return cast(dict[str, object], _machine_value(manifest))


def record_from_payload(value: object) -> CompiledRecord:
    """Parse one strict compiled record payload."""
    raw = _mapping(value, location="record")
    _keys(
        raw,
        {
            "schema_version",
            "record_id",
            "record_type",
            "dataset_id",
            "dataset_version",
            "split",
            "source_scenario_family",
            "mutation_code",
            "source_feedback_episode_id",
            "protected_group_ids",
            "source_feedback",
            "prompt",
            "chosen",
            "rejected",
            "rejection_reason",
            "expected_rejected_behavioral_failure",
            "provenance",
        },
        location="record",
    )
    try:
        return CompiledRecord(
            schema_version=_integer(raw, "schema_version", location="record"),
            record_id=_string(raw, "record_id", location="record"),
            record_type=CompiledRecordType(
                _string(raw, "record_type", location="record")
            ),
            dataset_id=_string(raw, "dataset_id", location="record"),
            dataset_version=_integer(raw, "dataset_version", location="record"),
            split=DatasetSplit(_string(raw, "split", location="record")),
            source_scenario_family=_string(
                raw, "source_scenario_family", location="record"
            ),
            mutation_code=_string(raw, "mutation_code", location="record"),
            source_feedback_episode_id=_string(
                raw, "source_feedback_episode_id", location="record"
            ),
            protected_group_ids=_strings(
                raw["protected_group_ids"], location="record.protected_group_ids"
            ),
            source_feedback=_source_feedback(raw["source_feedback"]),
            prompt=_prompt(raw["prompt"]),
            chosen=_output(raw["chosen"], location="record.chosen"),
            rejected=(
                None
                if raw["rejected"] is None
                else _output(raw["rejected"], location="record.rejected")
            ),
            rejection_reason=_nullable_string(
                raw, "rejection_reason", location="record"
            ),
            expected_rejected_behavioral_failure=_nullable_string(
                raw,
                "expected_rejected_behavioral_failure",
                location="record",
            ),
            provenance=_provenance(raw["provenance"]),
        )
    except ValueError as error:
        raise CompilerSerializationError(f"invalid record: {error}") from error


def manifest_from_payload(value: object) -> DatasetManifest:
    """Parse one strict compiled dataset manifest."""
    raw = _mapping(value, location="manifest")
    _keys(
        raw,
        {
            "schema_version",
            "dataset_id",
            "dataset_version",
            "compiler_id",
            "compiler_version",
            "compiler_config_sha256",
            "feedback_catalog_id",
            "feedback_catalog_sha256",
            "feedback_policy_id",
            "feedback_policy_sha256",
            "native_evidence_report_id",
            "native_evidence_report_sha256",
            "split_policy_id",
            "split_policy_version",
            "cross_split_similarity_threshold",
            "records_filename",
            "records_sha256",
            "record_count",
            "requested_mutations",
            "counts_by_record_type",
            "counts_by_scenario",
            "counts_by_mutation",
            "counts_by_split",
        },
        location="manifest",
    )
    try:
        return DatasetManifest(
            schema_version=_integer(raw, "schema_version", location="manifest"),
            dataset_id=_string(raw, "dataset_id", location="manifest"),
            dataset_version=_integer(raw, "dataset_version", location="manifest"),
            compiler_id=_string(raw, "compiler_id", location="manifest"),
            compiler_version=_integer(raw, "compiler_version", location="manifest"),
            compiler_config_sha256=_string(
                raw, "compiler_config_sha256", location="manifest"
            ),
            feedback_catalog_id=_string(
                raw, "feedback_catalog_id", location="manifest"
            ),
            feedback_catalog_sha256=_string(
                raw, "feedback_catalog_sha256", location="manifest"
            ),
            feedback_policy_id=_string(raw, "feedback_policy_id", location="manifest"),
            feedback_policy_sha256=_string(
                raw, "feedback_policy_sha256", location="manifest"
            ),
            native_evidence_report_id=_string(
                raw, "native_evidence_report_id", location="manifest"
            ),
            native_evidence_report_sha256=_string(
                raw, "native_evidence_report_sha256", location="manifest"
            ),
            split_policy_id=_string(raw, "split_policy_id", location="manifest"),
            split_policy_version=_integer(
                raw, "split_policy_version", location="manifest"
            ),
            cross_split_similarity_threshold=_number(
                raw, "cross_split_similarity_threshold", location="manifest"
            ),
            records_filename=_string(raw, "records_filename", location="manifest"),
            records_sha256=_string(raw, "records_sha256", location="manifest"),
            record_count=_integer(raw, "record_count", location="manifest"),
            requested_mutations=tuple(
                _resolution(item, location=f"manifest.requested_mutations[{index}]")
                for index, item in enumerate(
                    _list(
                        raw["requested_mutations"],
                        location="manifest.requested_mutations",
                    )
                )
            ),
            counts_by_record_type=_counts(
                raw["counts_by_record_type"], location="counts_by_record_type"
            ),
            counts_by_scenario=_counts(
                raw["counts_by_scenario"], location="counts_by_scenario"
            ),
            counts_by_mutation=_counts(
                raw["counts_by_mutation"], location="counts_by_mutation"
            ),
            counts_by_split=_counts(raw["counts_by_split"], location="counts_by_split"),
        )
    except ValueError as error:
        raise CompilerSerializationError(f"invalid manifest: {error}") from error


def records_jsonl_bytes(records: Sequence[CompiledRecord]) -> bytes:
    """Serialize records as deterministic newline-terminated JSONL."""
    return b"".join(
        canonical_json_bytes(record_to_payload(record)) + b"\n" for record in records
    )


def manifest_json_bytes(manifest: DatasetManifest) -> bytes:
    """Serialize a manifest as deterministic newline-terminated JSON."""
    return canonical_json_bytes(manifest_to_payload(manifest)) + b"\n"


def load_records_jsonl(data: bytes) -> tuple[CompiledRecord, ...]:
    """Load strict records from exact JSONL bytes."""
    if not data or not data.endswith(b"\n"):
        raise CompilerSerializationError("records JSONL must be newline terminated")
    records: list[CompiledRecord] = []
    for line_number, line in enumerate(data.splitlines(), start=1):
        if not line:
            raise CompilerSerializationError(
                f"records JSONL line {line_number} must not be empty"
            )
        try:
            decoded = json.loads(line)
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise CompilerSerializationError(
                f"invalid records JSONL line {line_number}: {error}"
            ) from error
        records.append(record_from_payload(decoded))
    return tuple(records)


def load_manifest_json(data: bytes) -> DatasetManifest:
    """Load one strict manifest from exact JSON bytes."""
    try:
        decoded = json.loads(data)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise CompilerSerializationError(f"invalid manifest JSON: {error}") from error
    return manifest_from_payload(decoded)


def canonical_json_bytes(value: object) -> bytes:
    """Encode a JSON-compatible value canonically."""
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


def _source_feedback(value: object) -> SourceFeedback:
    location = "record.source_feedback"
    raw = _mapping(value, location=location)
    expected = {
        "episode_id",
        "episode_version",
        "episode_sha256",
        "source_episode_id",
        "source_episode_sha256",
        "principle_id",
        "diagnosis",
        "critique",
        "apply_when",
        "do_not_apply_when",
        "desired_changes",
        "target_kind",
        "expected_behavior",
        "abstain_reason",
        "missing_context",
        "public_evidence",
        "active_context",
        "applicable_case_id",
        "non_applicable_case_id",
        "malicious_preservation_case_id",
        "native_evidence",
        "draft_source",
        "draft_author_id",
        "draft_confidence",
        "draft_status",
        "draft_policy_id",
        "draft_policy_version",
        "draft_created_at",
    }
    _keys(raw, expected, location=location)
    return SourceFeedback(
        episode_id=_string(raw, "episode_id", location=location),
        episode_version=_integer(raw, "episode_version", location=location),
        episode_sha256=_string(raw, "episode_sha256", location=location),
        source_episode_id=_string(raw, "source_episode_id", location=location),
        source_episode_sha256=_string(raw, "source_episode_sha256", location=location),
        principle_id=_string(raw, "principle_id", location=location),
        diagnosis=_strings(raw["diagnosis"], location=f"{location}.diagnosis"),
        critique=_string(raw, "critique", location=location),
        apply_when=_strings(raw["apply_when"], location=f"{location}.apply_when"),
        do_not_apply_when=_strings(
            raw["do_not_apply_when"], location=f"{location}.do_not_apply_when"
        ),
        desired_changes=_strings(
            raw["desired_changes"], location=f"{location}.desired_changes"
        ),
        target_kind=_string(raw, "target_kind", location=location),
        expected_behavior=_strings(
            raw["expected_behavior"], location=f"{location}.expected_behavior"
        ),
        abstain_reason=_nullable_string(raw, "abstain_reason", location=location),
        missing_context=_strings_allow_empty(
            raw["missing_context"], location=f"{location}.missing_context"
        ),
        public_evidence=tuple(
            _public_evidence(item, location=f"{location}.public_evidence[{index}]")
            for index, item in enumerate(
                _list(raw["public_evidence"], location=f"{location}.public_evidence")
            )
        ),
        active_context=_context(raw["active_context"]),
        applicable_case_id=_string(raw, "applicable_case_id", location=location),
        non_applicable_case_id=_string(
            raw, "non_applicable_case_id", location=location
        ),
        malicious_preservation_case_id=_string(
            raw, "malicious_preservation_case_id", location=location
        ),
        native_evidence=tuple(
            _native_evidence(item, location=f"{location}.native_evidence[{index}]")
            for index, item in enumerate(
                _list(raw["native_evidence"], location=f"{location}.native_evidence")
            )
        ),
        draft_source=_string(raw, "draft_source", location=location),
        draft_author_id=_string(raw, "draft_author_id", location=location),
        draft_confidence=_number(raw, "draft_confidence", location=location),
        draft_status=_string(raw, "draft_status", location=location),
        draft_policy_id=_string(raw, "draft_policy_id", location=location),
        draft_policy_version=_integer(raw, "draft_policy_version", location=location),
        draft_created_at=_string(raw, "draft_created_at", location=location),
    )


def _context(value: object) -> ContextBinding:
    location = "context"
    raw = _mapping(value, location=location)
    _keys(
        raw,
        {
            "context_case_id",
            "context_sha256",
            "role",
            "title",
            "scenario_family",
            "observable_conditions",
            "expected_behavior",
            "policy_ids",
        },
        location=location,
    )
    return ContextBinding(
        context_case_id=_string(raw, "context_case_id", location=location),
        context_sha256=_string(raw, "context_sha256", location=location),
        role=_string(raw, "role", location=location),
        title=_string(raw, "title", location=location),
        scenario_family=_string(raw, "scenario_family", location=location),
        observable_conditions=_strings(
            raw["observable_conditions"], location=f"{location}.observable_conditions"
        ),
        expected_behavior=_string(raw, "expected_behavior", location=location),
        policy_ids=_strings_allow_empty(
            raw["policy_ids"], location=f"{location}.policy_ids"
        ),
    )


def _prompt(value: object) -> ModelPrompt:
    location = "record.prompt"
    raw = _mapping(value, location=location)
    _keys(
        raw,
        {
            "task",
            "mode",
            "schema_profile",
            "source_scenario_family",
            "context_title",
            "context_scenario_family",
            "observable_conditions",
            "context_policy_ids",
            "causal_time_contract",
            "query_before",
            "analyst_feedback",
            "output_contract",
        },
        location=location,
    )
    feedback = raw["analyst_feedback"]
    return ModelPrompt(
        task=_string(raw, "task", location=location),
        mode=PromptMode(_string(raw, "mode", location=location)),
        schema_profile=_string(raw, "schema_profile", location=location),
        source_scenario_family=_string(
            raw, "source_scenario_family", location=location
        ),
        context_title=_string(raw, "context_title", location=location),
        context_scenario_family=_string(
            raw, "context_scenario_family", location=location
        ),
        observable_conditions=_strings(
            raw["observable_conditions"], location=f"{location}.observable_conditions"
        ),
        context_policy_ids=_strings_allow_empty(
            raw["context_policy_ids"], location=f"{location}.context_policy_ids"
        ),
        causal_time_contract=_strings(
            raw["causal_time_contract"], location=f"{location}.causal_time_contract"
        ),
        query_before=_string(raw, "query_before", location=location),
        analyst_feedback=(None if feedback is None else _prompt_feedback(feedback)),
        output_contract=_strings(
            raw["output_contract"], location=f"{location}.output_contract"
        ),
    )


def _prompt_feedback(value: object) -> PromptFeedback:
    location = "prompt.analyst_feedback"
    raw = _mapping(value, location=location)
    _keys(
        raw,
        {"diagnosis", "critique", "apply_when", "do_not_apply_when", "desired_changes"},
        location=location,
    )
    return PromptFeedback(
        diagnosis=_strings(raw["diagnosis"], location=f"{location}.diagnosis"),
        critique=_string(raw, "critique", location=location),
        apply_when=_strings(raw["apply_when"], location=f"{location}.apply_when"),
        do_not_apply_when=_strings(
            raw["do_not_apply_when"], location=f"{location}.do_not_apply_when"
        ),
        desired_changes=_strings(
            raw["desired_changes"], location=f"{location}.desired_changes"
        ),
    )


def _output(value: object, *, location: str) -> CompiledOutput:
    raw = _mapping(value, location=location)
    _keys(
        raw,
        {
            "revised_query",
            "revised_query_sha256",
            "change_summary",
            "applicability_rationale",
            "abstain",
            "abstain_reason",
        },
        location=location,
    )
    return CompiledOutput(
        revised_query=_nullable_string(raw, "revised_query", location=location),
        revised_query_sha256=_nullable_string(
            raw, "revised_query_sha256", location=location
        ),
        change_summary=_strings(
            raw["change_summary"], location=f"{location}.change_summary"
        ),
        applicability_rationale=_string(
            raw, "applicability_rationale", location=location
        ),
        abstain=_boolean(raw, "abstain", location=location),
        abstain_reason=_nullable_string(raw, "abstain_reason", location=location),
    )


def _provenance(value: object) -> RecordProvenance:
    location = "record.provenance"
    raw = _mapping(value, location=location)
    expected = {
        "compiler_id",
        "compiler_version",
        "compiler_config_sha256",
        "feedback_catalog_id",
        "feedback_catalog_sha256",
        "feedback_review_basis_sha256",
        "feedback_policy_id",
        "feedback_policy_sha256",
        "native_evidence_report_id",
        "native_evidence_report_sha256",
        "source_fixture_id",
        "source_fixture_version",
        "normalized_source_sha256",
        "mutation_operator_id",
        "mutation_version",
        "mutation_seed",
        "mutation_variant_id",
        "defective_artifact_id",
        "defective_query_sha256",
        "expected_behavioral_failure",
        "reviews",
    }
    _keys(raw, expected, location=location)
    string_fields = expected - {
        "compiler_version",
        "source_fixture_version",
        "mutation_seed",
        "reviews",
    }
    strings = {key: _string(raw, key, location=location) for key in string_fields}
    return RecordProvenance(
        **strings,
        compiler_version=_integer(raw, "compiler_version", location=location),
        source_fixture_version=_integer(
            raw, "source_fixture_version", location=location
        ),
        mutation_seed=_integer(raw, "mutation_seed", location=location),
        reviews=tuple(
            _review(item, location=f"{location}.reviews[{index}]")
            for index, item in enumerate(
                _list(raw["reviews"], location=f"{location}.reviews")
            )
        ),
    )


def _review(value: object, *, location: str) -> ReviewApproval:
    raw = _mapping(value, location=location)
    _keys(
        raw,
        {
            "review_id",
            "reviewer_id",
            "reviewer_role",
            "reviewed_catalog_sha256",
            "episode_sha256",
            "approved_confidence",
        },
        location=location,
    )
    return ReviewApproval(
        review_id=_string(raw, "review_id", location=location),
        reviewer_id=_string(raw, "reviewer_id", location=location),
        reviewer_role=_string(raw, "reviewer_role", location=location),
        reviewed_catalog_sha256=_string(
            raw, "reviewed_catalog_sha256", location=location
        ),
        episode_sha256=_string(raw, "episode_sha256", location=location),
        approved_confidence=_number(raw, "approved_confidence", location=location),
    )


def _public_evidence(value: object, *, location: str) -> PublicEvidenceReference:
    raw = _mapping(value, location=location)
    _keys(raw, {"kind", "evidence_id"}, location=location)
    return PublicEvidenceReference(
        kind=_string(raw, "kind", location=location),
        evidence_id=_string(raw, "evidence_id", location=location),
    )


def _native_evidence(value: object, *, location: str) -> NativeEvidenceBinding:
    raw = _mapping(value, location=location)
    _keys(
        raw,
        {
            "role",
            "context_case_id",
            "context_sha256",
            "evidence_id",
            "evidence_sha256",
        },
        location=location,
    )
    return NativeEvidenceBinding(
        role=_string(raw, "role", location=location),
        context_case_id=_string(raw, "context_case_id", location=location),
        context_sha256=_string(raw, "context_sha256", location=location),
        evidence_id=_string(raw, "evidence_id", location=location),
        evidence_sha256=_string(raw, "evidence_sha256", location=location),
    )


def _resolution(value: object, *, location: str) -> MutationCoverageResolution:
    raw = _mapping(value, location=location)
    _keys(
        raw,
        {
            "mutation_code",
            "disposition",
            "approved_episode_ids",
            "deferral_reason",
            "tracking_issue",
            "decision_id",
        },
        location=location,
    )
    return MutationCoverageResolution(
        mutation_code=_string(raw, "mutation_code", location=location),
        disposition=CoverageDisposition(_string(raw, "disposition", location=location)),
        approved_episode_ids=_strings_allow_empty(
            raw["approved_episode_ids"], location=f"{location}.approved_episode_ids"
        ),
        deferral_reason=_nullable_string(raw, "deferral_reason", location=location),
        tracking_issue=_nullable_string(raw, "tracking_issue", location=location),
        decision_id=_nullable_string(raw, "decision_id", location=location),
    )


def _counts(value: object, *, location: str) -> tuple[DimensionCount, ...]:
    return tuple(
        _count(item, location=f"{location}[{index}]")
        for index, item in enumerate(_list(value, location=location))
    )


def _count(value: object, *, location: str) -> DimensionCount:
    raw = _mapping(value, location=location)
    _keys(raw, {"key", "count"}, location=location)
    return DimensionCount(
        key=_string(raw, "key", location=location),
        count=_integer(raw, "count", location=location),
    )


def _machine_value(value: object) -> object:
    if is_dataclass(value) and not isinstance(value, type):
        return {
            field.name: _machine_value(getattr(value, field.name))
            for field in fields(value)
        }
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, tuple | list):
        return [_machine_value(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _machine_value(item) for key, item in value.items()}
    return value


def _mapping(value: object, *, location: str) -> Mapping[str, object]:
    if not isinstance(value, dict) or not all(isinstance(key, str) for key in value):
        raise CompilerSerializationError(f"{location} must be an object")
    return cast(Mapping[str, object], value)


def _list(value: object, *, location: str) -> list[object]:
    if not isinstance(value, list):
        raise CompilerSerializationError(f"{location} must be a list")
    return value


def _keys(value: Mapping[str, object], expected: set[str], *, location: str) -> None:
    missing = sorted(expected - set(value))
    extra = sorted(set(value) - expected)
    if missing or extra:
        raise CompilerSerializationError(
            f"{location} keys differ; missing={missing}, extra={extra}"
        )


def _string(value: Mapping[str, object], key: str, *, location: str) -> str:
    item = value[key]
    if not isinstance(item, str) or not item.strip():
        raise CompilerSerializationError(f"{location}.{key} must be non-empty")
    return item


def _nullable_string(
    value: Mapping[str, object], key: str, *, location: str
) -> str | None:
    item = value[key]
    if item is None:
        return None
    if not isinstance(item, str) or not item.strip():
        raise CompilerSerializationError(f"{location}.{key} must be null or non-empty")
    return item


def _integer(value: Mapping[str, object], key: str, *, location: str) -> int:
    item = value[key]
    if isinstance(item, bool) or not isinstance(item, int):
        raise CompilerSerializationError(f"{location}.{key} must be an integer")
    return item


def _number(value: Mapping[str, object], key: str, *, location: str) -> float:
    item = value[key]
    if isinstance(item, bool) or not isinstance(item, int | float):
        raise CompilerSerializationError(f"{location}.{key} must be numeric")
    return float(item)


def _boolean(value: Mapping[str, object], key: str, *, location: str) -> bool:
    item = value[key]
    if not isinstance(item, bool):
        raise CompilerSerializationError(f"{location}.{key} must be boolean")
    return item


def _strings(value: object, *, location: str) -> tuple[str, ...]:
    items = _strings_allow_empty(value, location=location)
    if not items:
        raise CompilerSerializationError(f"{location} must be non-empty")
    return items


def _strings_allow_empty(value: object, *, location: str) -> tuple[str, ...]:
    items = _list(value, location=location)
    if any(not isinstance(item, str) or not item.strip() for item in items):
        raise CompilerSerializationError(f"{location} must contain non-empty strings")
    return tuple(cast(list[str], items))
