"""Strict separation of model-visible feedback and evaluator contracts."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from cvf_iotql.domain._validation import require_non_empty, require_non_empty_items


class OperationalProjectionError(ValueError):
    """Raised when operational feedback or evaluator custody is unsafe."""


@dataclass(frozen=True, slots=True)
class OperationalFeedback:
    """The only feedback fields eligible for model-visible projection."""

    diagnosis: tuple[str, ...]
    operational_critique: str
    apply_when: tuple[str, ...]
    do_not_apply_when: tuple[str, ...]
    desired_changes: tuple[str, ...]

    def __post_init__(self) -> None:
        require_non_empty(self.operational_critique, field_name="operational_critique")
        for field_name in (
            "diagnosis",
            "apply_when",
            "do_not_apply_when",
            "desired_changes",
        ):
            require_non_empty_items(getattr(self, field_name), field_name=field_name)
        if any(
            re.fullmatch(r"[a-z][a-z0-9_]*", item) is None for item in self.diagnosis
        ):
            raise ValueError("diagnosis values must be operational snake_case terms")


@dataclass(frozen=True, slots=True)
class OperationalProjectionRecord:
    """One source-bound projection with metadata outside model-visible text."""

    projection_record_id: str
    projection_record_sha256: str
    source_episode_id: str
    source_episode_sha256: str
    model_visible: OperationalFeedback

    def __post_init__(self) -> None:
        for field_name in ("projection_record_id", "source_episode_id"):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        _require_digest(
            self.projection_record_sha256,
            field_name="projection_record_sha256",
        )
        _require_digest(self.source_episode_sha256, field_name="source_episode_sha256")


@dataclass(frozen=True, slots=True)
class OperationalFeedbackProjection:
    """Versioned human-reviewable snapshot of all operational feedback."""

    schema_version: int
    projection_id: str
    projection_version: int
    projection_status: str
    human_review_required_for_scientific_use: bool
    source_catalog_id: str
    source_catalog_version: int
    source_catalog_sha256: str
    records_sha256: str
    records: tuple[OperationalProjectionRecord, ...]

    def __post_init__(self) -> None:
        if self.schema_version != 1 or self.projection_version != 1:
            raise ValueError("operational projection schema and version must be 1")
        if self.projection_id != "pilot-operational-feedback-v1":
            raise ValueError("unsupported operational projection identity")
        if self.projection_status not in {
            "engineering_review_candidate",
            "human_approved",
        }:
            raise ValueError("unsupported operational projection status")
        if self.projection_status != "human_approved" and not (
            self.human_review_required_for_scientific_use
        ):
            raise ValueError(
                "unapproved projection must retain the scientific-review gate"
            )
        for field_name in ("source_catalog_id",):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        if self.source_catalog_version <= 0:
            raise ValueError("source catalog version must be positive")
        for field_name in ("source_catalog_sha256", "records_sha256"):
            _require_digest(getattr(self, field_name), field_name=field_name)
        if len(self.records) != 7:
            raise ValueError("pilot operational projection must contain seven records")
        source_ids = tuple(item.source_episode_id for item in self.records)
        record_ids = tuple(item.projection_record_id for item in self.records)
        if len(set(source_ids)) != len(source_ids):
            raise ValueError("operational projection source episode IDs must be unique")
        if len(set(record_ids)) != len(record_ids):
            raise ValueError("operational projection record IDs must be unique")

    @property
    def records_by_source_episode(self) -> dict[str, OperationalProjectionRecord]:
        """Return a source-episode lookup after constructor uniqueness checks."""
        return {item.source_episode_id: item for item in self.records}


@dataclass(frozen=True, slots=True)
class EvaluatorContractRecord:
    """Evaluator-only source, target, context, and native-evidence custody."""

    source_episode_id: str
    source_episode_sha256: str
    mutation_code: str
    principle_id: str
    source_fixture_id: str
    source_fixture_version: int
    normalized_source_sha256: str
    accepted_fixture_id: str | None
    accepted_query_sha256: str | None
    defective_artifact_id: str
    defective_query_sha256: str
    target_kind: str
    expected_behavior: tuple[str, ...]
    evaluator_policy_ids: tuple[str, ...]
    context_case_ids: tuple[str, ...]
    context_sha256s: tuple[str, ...]
    native_evidence_ids: tuple[str, ...]
    native_evidence_sha256s: tuple[str, ...]

    def __post_init__(self) -> None:
        for field_name in (
            "source_episode_id",
            "mutation_code",
            "principle_id",
            "source_fixture_id",
            "defective_artifact_id",
            "target_kind",
        ):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        if self.source_fixture_version <= 0:
            raise ValueError("source fixture version must be positive")
        for field_name in (
            "source_episode_sha256",
            "normalized_source_sha256",
            "defective_query_sha256",
        ):
            _require_digest(getattr(self, field_name), field_name=field_name)
        if (self.accepted_fixture_id is None) != (self.accepted_query_sha256 is None):
            raise ValueError("accepted fixture and query hash must both be optional")
        if self.accepted_query_sha256 is not None:
            _require_digest(
                self.accepted_query_sha256, field_name="accepted_query_sha256"
            )
        require_non_empty_items(self.expected_behavior, field_name="expected_behavior")
        for field_name in (
            "context_case_ids",
            "context_sha256s",
            "native_evidence_ids",
            "native_evidence_sha256s",
        ):
            values = getattr(self, field_name)
            require_non_empty_items(values, field_name=field_name)
            if len(values) != 3:
                raise ValueError(f"{field_name} must contain all three context roles")
        for digest in (*self.context_sha256s, *self.native_evidence_sha256s):
            _require_digest(digest, field_name="evaluator contract digest")
        if len(set(self.context_case_ids)) != 3:
            raise ValueError("evaluator context case IDs must be unique")


@dataclass(frozen=True, slots=True)
class FeedbackEvaluatorContract:
    """Hash-bound evaluator contract that is never serialized into prompts."""

    schema_version: int
    contract_id: str
    contract_version: int
    source_catalog_id: str
    source_catalog_sha256: str
    native_evidence_report_id: str
    native_evidence_report_sha256: str
    records_sha256: str
    records: tuple[EvaluatorContractRecord, ...]

    def __post_init__(self) -> None:
        if self.schema_version != 1 or self.contract_version != 1:
            raise ValueError("evaluator contract schema and version must be 1")
        if self.contract_id != "pilot-feedback-evaluator-contract-v1":
            raise ValueError("unsupported evaluator contract identity")
        for field_name in ("source_catalog_id", "native_evidence_report_id"):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        for field_name in (
            "source_catalog_sha256",
            "native_evidence_report_sha256",
            "records_sha256",
        ):
            _require_digest(getattr(self, field_name), field_name=field_name)
        if len(self.records) != 7:
            raise ValueError("pilot evaluator contract must contain seven records")
        episode_ids = tuple(item.source_episode_id for item in self.records)
        if len(set(episode_ids)) != len(episode_ids):
            raise ValueError("evaluator contract source episode IDs must be unique")

    @property
    def records_by_source_episode(self) -> dict[str, EvaluatorContractRecord]:
        """Return source episode lookup after constructor uniqueness checks."""
        return {item.source_episode_id: item for item in self.records}


_MODEL_VISIBLE_KEYS = {
    "diagnosis",
    "operational_critique",
    "apply_when",
    "do_not_apply_when",
    "desired_changes",
}

_PROJECTION_KEYS = {
    "schema_version",
    "projection_id",
    "projection_version",
    "projection_status",
    "human_review_required_for_scientific_use",
    "source_catalog_id",
    "source_catalog_version",
    "source_catalog_sha256",
    "records_sha256",
    "records",
}

_PROJECTION_RECORD_KEYS = {
    "projection_record_id",
    "projection_record_sha256",
    "source_episode_id",
    "source_episode_sha256",
    "model_visible",
}

_CONTRACT_KEYS = {
    "schema_version",
    "contract_id",
    "contract_version",
    "source_catalog_id",
    "source_catalog_sha256",
    "native_evidence_report_id",
    "native_evidence_report_sha256",
    "records_sha256",
    "records",
}

_CONTRACT_RECORD_KEYS = {
    "source_episode_id",
    "source_episode_sha256",
    "mutation_code",
    "principle_id",
    "source_fixture_id",
    "source_fixture_version",
    "normalized_source_sha256",
    "accepted_fixture_id",
    "accepted_query_sha256",
    "defective_artifact_id",
    "defective_query_sha256",
    "target_kind",
    "expected_behavior",
    "evaluator_policy_ids",
    "context_case_ids",
    "context_sha256s",
    "native_evidence_ids",
    "native_evidence_sha256s",
}

_FORBIDDEN_CONCEPT_PATTERNS = tuple(
    re.compile(pattern, flags=re.IGNORECASE)
    for pattern in (
        r"\bhidden[-_ ]?(?:label|anomaly)",
        r"\blabel(?:ed)? interval\b",
        r"\bground truth\b",
        r"\bgold(?:en)? (?:answer|label|output|query)\b",
        r"\boracle\b",
        r"\bfrozen pilot\b",
        r"\b(?:overlap|temporal) tolerance\b",
        r"\bexpected[_ ]behavior\b",
        r"\bmutation (?:code|operator)\b",
        r"\b(?:semantic )?case[-_ ]role id\b",
        r"\bevidence id\b",
        r"\bfixture id\b",
        r"\baccepted[-_ ]query hash\b",
        r"\b(?:train|training|validation|test|final[-_ ]test) "
        r"(?:split|record|artifact|label)\b",
        r"\bpolicy id\b",
    )
)

_PROTECTED_IDENTIFIER_PATTERNS = tuple(
    re.compile(pattern, flags=re.IGNORECASE)
    for pattern in (
        r"\bQD-[0-9]{2}\b",
        r"\b(?:case|evidence|compiled|kql)-[a-z0-9][a-z0-9-]*-v[0-9]+\b",
        r"\boperating-mode-freshness-pilot-v[0-9]+\b",
        r"\b[a-f0-9]{64}\b",
        r"\b[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}",
        r"\b[0-9]+\s*(?:milliseconds?|seconds?|minutes?|hours?|days?)\b",
    )
)

_OPERATIONAL_ANCHORS = frozenset(
    {
        "query",
        "device",
        "publisher",
        "sample",
        "observation",
        "metric",
        "time bin",
        "operatingmode",
        "operating mode",
        "temperature",
        "eventtime",
        "ingestiontime",
        "timestamp",
        "threshold",
        "state",
    }
)


def load_operational_projection(path: Path) -> OperationalFeedbackProjection:
    """Load and semantically verify one strict operational projection."""
    raw = _load_json_object(path, label="operational projection")
    _require_keys(raw, _PROJECTION_KEYS, location="projection")
    records_raw = _list(raw["records"], location="projection.records")
    records = tuple(
        _projection_record(item, index=index) for index, item in enumerate(records_raw)
    )
    expected_records_hash = hashlib.sha256(
        canonical_json_bytes([projection_record_payload(item) for item in records])
    ).hexdigest()
    if raw["records_sha256"] != expected_records_hash:
        raise OperationalProjectionError(
            "operational projection records_sha256 does not match records"
        )
    try:
        projection = OperationalFeedbackProjection(
            schema_version=_integer(raw, "schema_version", location="projection"),
            projection_id=_string(raw, "projection_id", location="projection"),
            projection_version=_integer(
                raw, "projection_version", location="projection"
            ),
            projection_status=_string(raw, "projection_status", location="projection"),
            human_review_required_for_scientific_use=_boolean(
                raw,
                "human_review_required_for_scientific_use",
                location="projection",
            ),
            source_catalog_id=_string(raw, "source_catalog_id", location="projection"),
            source_catalog_version=_integer(
                raw, "source_catalog_version", location="projection"
            ),
            source_catalog_sha256=_string(
                raw, "source_catalog_sha256", location="projection"
            ),
            records_sha256=expected_records_hash,
            records=records,
        )
    except ValueError as error:
        raise OperationalProjectionError(
            f"invalid operational projection: {error}"
        ) from error
    audit_operational_projection(projection)
    return projection


def load_evaluator_contract(path: Path) -> FeedbackEvaluatorContract:
    """Load and hash-check an evaluator-only feedback contract."""
    raw = _load_json_object(path, label="evaluator contract")
    _require_keys(raw, _CONTRACT_KEYS, location="contract")
    records = tuple(
        _contract_record(item, index=index)
        for index, item in enumerate(_list(raw["records"], location="contract.records"))
    )
    expected_records_hash = hashlib.sha256(
        canonical_json_bytes(
            [evaluator_contract_record_payload(item) for item in records]
        )
    ).hexdigest()
    if raw["records_sha256"] != expected_records_hash:
        raise OperationalProjectionError(
            "evaluator contract records_sha256 does not match records"
        )
    try:
        return FeedbackEvaluatorContract(
            schema_version=_integer(raw, "schema_version", location="contract"),
            contract_id=_string(raw, "contract_id", location="contract"),
            contract_version=_integer(raw, "contract_version", location="contract"),
            source_catalog_id=_string(raw, "source_catalog_id", location="contract"),
            source_catalog_sha256=_string(
                raw, "source_catalog_sha256", location="contract"
            ),
            native_evidence_report_id=_string(
                raw, "native_evidence_report_id", location="contract"
            ),
            native_evidence_report_sha256=_string(
                raw, "native_evidence_report_sha256", location="contract"
            ),
            records_sha256=expected_records_hash,
            records=records,
        )
    except ValueError as error:
        raise OperationalProjectionError(
            f"invalid evaluator contract: {error}"
        ) from error


def audit_operational_projection(
    projection: OperationalFeedbackProjection,
    *,
    evaluator_contract: FeedbackEvaluatorContract | None = None,
) -> None:
    """Fail on structural, semantic, or protected-value model-input leakage."""
    if evaluator_contract is not None:
        if (
            projection.source_catalog_id,
            projection.source_catalog_sha256,
        ) != (
            evaluator_contract.source_catalog_id,
            evaluator_contract.source_catalog_sha256,
        ):
            raise OperationalProjectionError(
                "projection and evaluator contract source catalogs differ"
            )
        if set(projection.records_by_source_episode) != set(
            evaluator_contract.records_by_source_episode
        ):
            raise OperationalProjectionError(
                "projection and evaluator contract source episodes differ"
            )
    protected = (
        ()
        if evaluator_contract is None
        else tuple(_protected_contract_values(evaluator_contract))
    )
    findings: list[str] = []
    for record in projection.records:
        feedback = record.model_visible
        fields = operational_feedback_payload(feedback)
        text_values = tuple(_iter_text(fields))
        joined = "\n".join(text_values)
        if not any(anchor in joined.casefold() for anchor in _OPERATIONAL_ANCHORS):
            findings.append(
                f"{record.projection_record_id}: critique lacks an operational anchor"
            )
        for pattern in _FORBIDDEN_CONCEPT_PATTERNS:
            match = pattern.search(joined)
            if match is not None:
                findings.append(
                    f"{record.projection_record_id}: forbidden concept "
                    f"{match.group(0)!r}"
                )
        for pattern in _PROTECTED_IDENTIFIER_PATTERNS:
            match = pattern.search(joined)
            if match is not None:
                findings.append(
                    f"{record.projection_record_id}: protected identifier or exact "
                    f"tolerance {match.group(0)!r}"
                )
        folded = joined.casefold()
        for value in protected:
            candidate = value.strip().casefold()
            if len(candidate) >= 5 and candidate in folded:
                findings.append(
                    f"{record.projection_record_id}: evaluator contract value exposed"
                )
                break
    if findings:
        raise OperationalProjectionError(
            "model-visible operational projection failed semantic leakage audit: "
            + "; ".join(findings)
        )


def operational_feedback_payload(feedback: OperationalFeedback) -> dict[str, object]:
    """Return the complete and exclusive model-visible feedback object."""
    payload: dict[str, object] = {
        "diagnosis": list(feedback.diagnosis),
        "operational_critique": feedback.operational_critique,
        "apply_when": list(feedback.apply_when),
        "do_not_apply_when": list(feedback.do_not_apply_when),
        "desired_changes": list(feedback.desired_changes),
    }
    if set(payload) != _MODEL_VISIBLE_KEYS:
        raise OperationalProjectionError("model-visible feedback fields differ")
    return payload


def projection_record_payload(record: OperationalProjectionRecord) -> dict[str, object]:
    """Return one canonical source-bound projection record."""
    return {
        "projection_record_id": record.projection_record_id,
        "projection_record_sha256": record.projection_record_sha256,
        "source_episode_id": record.source_episode_id,
        "source_episode_sha256": record.source_episode_sha256,
        "model_visible": operational_feedback_payload(record.model_visible),
    }


def evaluator_contract_record_payload(
    record: EvaluatorContractRecord,
) -> dict[str, object]:
    """Return one canonical evaluator-only custody record."""
    return {
        "source_episode_id": record.source_episode_id,
        "source_episode_sha256": record.source_episode_sha256,
        "mutation_code": record.mutation_code,
        "principle_id": record.principle_id,
        "source_fixture_id": record.source_fixture_id,
        "source_fixture_version": record.source_fixture_version,
        "normalized_source_sha256": record.normalized_source_sha256,
        "accepted_fixture_id": record.accepted_fixture_id,
        "accepted_query_sha256": record.accepted_query_sha256,
        "defective_artifact_id": record.defective_artifact_id,
        "defective_query_sha256": record.defective_query_sha256,
        "target_kind": record.target_kind,
        "expected_behavior": list(record.expected_behavior),
        "evaluator_policy_ids": list(record.evaluator_policy_ids),
        "context_case_ids": list(record.context_case_ids),
        "context_sha256s": list(record.context_sha256s),
        "native_evidence_ids": list(record.native_evidence_ids),
        "native_evidence_sha256s": list(record.native_evidence_sha256s),
    }


def build_projection_record(
    *,
    projection_record_id: str,
    source_episode_id: str,
    source_episode_sha256: str,
    model_visible: OperationalFeedback,
) -> OperationalProjectionRecord:
    """Build one deterministic projection record and its semantic digest."""
    core = {
        "projection_record_id": projection_record_id,
        "source_episode_id": source_episode_id,
        "source_episode_sha256": source_episode_sha256,
        "model_visible": operational_feedback_payload(model_visible),
    }
    digest = hashlib.sha256(canonical_json_bytes(core)).hexdigest()
    return OperationalProjectionRecord(
        projection_record_id=projection_record_id,
        projection_record_sha256=digest,
        source_episode_id=source_episode_id,
        source_episode_sha256=source_episode_sha256,
        model_visible=model_visible,
    )


def canonical_json_bytes(value: object) -> bytes:
    """Encode one JSON-compatible value canonically."""
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


def _projection_record(value: object, *, index: int) -> OperationalProjectionRecord:
    location = f"projection.records[{index}]"
    raw = _mapping(value, location=location)
    _require_keys(raw, _PROJECTION_RECORD_KEYS, location=location)
    visible = _operational_feedback(raw["model_visible"], location=location)
    expected_hash = hashlib.sha256(
        canonical_json_bytes(
            {
                "projection_record_id": raw["projection_record_id"],
                "source_episode_id": raw["source_episode_id"],
                "source_episode_sha256": raw["source_episode_sha256"],
                "model_visible": operational_feedback_payload(visible),
            }
        )
    ).hexdigest()
    if raw["projection_record_sha256"] != expected_hash:
        raise OperationalProjectionError(f"{location} SHA-256 does not match")
    try:
        return OperationalProjectionRecord(
            projection_record_id=_string(
                raw, "projection_record_id", location=location
            ),
            projection_record_sha256=expected_hash,
            source_episode_id=_string(raw, "source_episode_id", location=location),
            source_episode_sha256=_string(
                raw, "source_episode_sha256", location=location
            ),
            model_visible=visible,
        )
    except ValueError as error:
        raise OperationalProjectionError(f"invalid {location}: {error}") from error


def _operational_feedback(value: object, *, location: str) -> OperationalFeedback:
    nested = f"{location}.model_visible"
    raw = _mapping(value, location=nested)
    _require_keys(raw, _MODEL_VISIBLE_KEYS, location=nested)
    try:
        return OperationalFeedback(
            diagnosis=_strings(raw["diagnosis"], location=f"{nested}.diagnosis"),
            operational_critique=_string(raw, "operational_critique", location=nested),
            apply_when=_strings(raw["apply_when"], location=f"{nested}.apply_when"),
            do_not_apply_when=_strings(
                raw["do_not_apply_when"], location=f"{nested}.do_not_apply_when"
            ),
            desired_changes=_strings(
                raw["desired_changes"], location=f"{nested}.desired_changes"
            ),
        )
    except ValueError as error:
        raise OperationalProjectionError(f"invalid {nested}: {error}") from error


def _contract_record(value: object, *, index: int) -> EvaluatorContractRecord:
    location = f"contract.records[{index}]"
    raw = _mapping(value, location=location)
    _require_keys(raw, _CONTRACT_RECORD_KEYS, location=location)
    try:
        return EvaluatorContractRecord(
            source_episode_id=_string(raw, "source_episode_id", location=location),
            source_episode_sha256=_string(
                raw, "source_episode_sha256", location=location
            ),
            mutation_code=_string(raw, "mutation_code", location=location),
            principle_id=_string(raw, "principle_id", location=location),
            source_fixture_id=_string(raw, "source_fixture_id", location=location),
            source_fixture_version=_integer(
                raw, "source_fixture_version", location=location
            ),
            normalized_source_sha256=_string(
                raw, "normalized_source_sha256", location=location
            ),
            accepted_fixture_id=_nullable_string(
                raw, "accepted_fixture_id", location=location
            ),
            accepted_query_sha256=_nullable_string(
                raw, "accepted_query_sha256", location=location
            ),
            defective_artifact_id=_string(
                raw, "defective_artifact_id", location=location
            ),
            defective_query_sha256=_string(
                raw, "defective_query_sha256", location=location
            ),
            target_kind=_string(raw, "target_kind", location=location),
            expected_behavior=_strings(
                raw["expected_behavior"], location=f"{location}.expected_behavior"
            ),
            evaluator_policy_ids=_strings_allow_empty(
                raw["evaluator_policy_ids"],
                location=f"{location}.evaluator_policy_ids",
            ),
            context_case_ids=_strings(
                raw["context_case_ids"], location=f"{location}.context_case_ids"
            ),
            context_sha256s=_strings(
                raw["context_sha256s"], location=f"{location}.context_sha256s"
            ),
            native_evidence_ids=_strings(
                raw["native_evidence_ids"],
                location=f"{location}.native_evidence_ids",
            ),
            native_evidence_sha256s=_strings(
                raw["native_evidence_sha256s"],
                location=f"{location}.native_evidence_sha256s",
            ),
        )
    except ValueError as error:
        raise OperationalProjectionError(f"invalid {location}: {error}") from error


def _protected_contract_values(
    contract: FeedbackEvaluatorContract,
) -> Iterable[str]:
    for record in contract.records:
        yield record.mutation_code
        yield record.principle_id
        yield record.source_fixture_id
        yield record.normalized_source_sha256
        yield record.defective_artifact_id
        yield record.defective_query_sha256
        if record.accepted_fixture_id is not None:
            yield record.accepted_fixture_id
        if record.accepted_query_sha256 is not None:
            yield record.accepted_query_sha256
        yield from record.expected_behavior
        yield from record.evaluator_policy_ids
        yield from record.context_case_ids
        yield from record.context_sha256s
        yield from record.native_evidence_ids
        yield from record.native_evidence_sha256s


def _iter_text(value: object) -> Iterable[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, Mapping):
        for item in value.values():
            yield from _iter_text(item)
    elif isinstance(value, Sequence):
        for item in value:
            yield from _iter_text(item)


def _load_json_object(path: Path, *, label: str) -> Mapping[str, object]:
    try:
        data = path.read_bytes()
    except FileNotFoundError as error:
        raise OperationalProjectionError(f"{label} does not exist: {path}") from error
    except OSError as error:
        raise OperationalProjectionError(f"cannot read {label}: {error}") from error
    try:
        decoded = json.loads(data)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise OperationalProjectionError(f"invalid {label} JSON: {error}") from error
    return _mapping(decoded, location=label)


def _mapping(value: object, *, location: str) -> Mapping[str, object]:
    if not isinstance(value, dict) or any(not isinstance(key, str) for key in value):
        raise OperationalProjectionError(f"{location} must be an object")
    return cast(Mapping[str, object], value)


def _list(value: object, *, location: str) -> list[object]:
    if not isinstance(value, list):
        raise OperationalProjectionError(f"{location} must be a list")
    return cast(list[object], value)


def _require_keys(
    raw: Mapping[str, object], expected: set[str], *, location: str
) -> None:
    if set(raw) != expected:
        raise OperationalProjectionError(
            f"{location} keys differ: missing={sorted(expected - set(raw))}, "
            f"extra={sorted(set(raw) - expected)}"
        )


def _string(raw: Mapping[str, object], key: str, *, location: str) -> str:
    value = raw[key]
    if not isinstance(value, str) or not value.strip():
        raise OperationalProjectionError(f"{location}.{key} must be non-empty text")
    return value


def _nullable_string(
    raw: Mapping[str, object], key: str, *, location: str
) -> str | None:
    value = raw[key]
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise OperationalProjectionError(f"{location}.{key} must be text or null")
    return value


def _integer(raw: Mapping[str, object], key: str, *, location: str) -> int:
    value = raw[key]
    if isinstance(value, bool) or not isinstance(value, int):
        raise OperationalProjectionError(f"{location}.{key} must be an integer")
    return value


def _boolean(raw: Mapping[str, object], key: str, *, location: str) -> bool:
    value = raw[key]
    if not isinstance(value, bool):
        raise OperationalProjectionError(f"{location}.{key} must be boolean")
    return value


def _strings(value: object, *, location: str) -> tuple[str, ...]:
    result = _strings_allow_empty(value, location=location)
    if not result:
        raise OperationalProjectionError(f"{location} must not be empty")
    return result


def _strings_allow_empty(value: object, *, location: str) -> tuple[str, ...]:
    values = _list(value, location=location)
    if any(not isinstance(item, str) or not item.strip() for item in values):
        raise OperationalProjectionError(f"{location} must contain only non-empty text")
    return tuple(cast(list[str], values))


def _require_digest(value: str, *, field_name: str) -> None:
    if re.fullmatch(r"[a-f0-9]{64}", value) is None:
        raise ValueError(f"{field_name} must be a lowercase SHA-256 digest")
