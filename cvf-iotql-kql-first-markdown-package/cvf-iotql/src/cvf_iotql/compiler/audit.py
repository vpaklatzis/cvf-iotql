"""Leakage, duplicate, output-validity, and protected-split audits."""

from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from dataclasses import dataclass
from enum import StrEnum

from cvf_iotql.backends.kql.validation import validate_kql
from cvf_iotql.compiler.models import (
    CompiledOutput,
    CompiledRecord,
    CompiledRecordType,
    PromptMode,
)
from cvf_iotql.compiler.serialization import canonical_json_bytes, record_to_payload
from cvf_iotql.query_fixtures import normalized_kql_sha256


class AuditCode(StrEnum):
    """Stable compiler audit finding codes."""

    PRIVATE_CONTENT = "private_content"
    DUPLICATE_RECORD_ID = "duplicate_record_id"
    DUPLICATE_PAYLOAD = "duplicate_payload"
    PROTECTED_SPLIT_CROSSING = "protected_split_crossing"
    CROSS_SPLIT_DUPLICATE = "cross_split_duplicate"
    CROSS_SPLIT_NEAR_DUPLICATE = "cross_split_near_duplicate"
    SOURCE_FEEDBACK_MISMATCH = "source_feedback_mismatch"
    PRESERVATION_SOURCE_MISMATCH = "preservation_source_mismatch"
    PROMPT_MODE_MISMATCH = "prompt_mode_mismatch"
    INVALID_CHOSEN_OUTPUT = "invalid_chosen_output"
    INVALID_REJECTED_OUTPUT = "invalid_rejected_output"
    NONBEHAVIORAL_REJECTION = "nonbehavioral_rejection"


@dataclass(frozen=True, slots=True)
class AuditIssue:
    """One machine-readable compiler audit finding."""

    code: AuditCode
    message: str
    record_ids: tuple[str, ...]


class CompilerAuditError(ValueError):
    """Raised when compiled records fail a required research-integrity audit."""

    def __init__(self, issues: tuple[AuditIssue, ...]) -> None:
        self.issues = issues
        summary = "; ".join(
            f"{issue.code.value}: {issue.message}" for issue in issues[:5]
        )
        if len(issues) > 5:
            summary += f"; and {len(issues) - 5} more"
        super().__init__(summary)


_PRIVATE_PATTERNS = (
    re.compile(r"\b(?:hiddenanomaly|anomalylabels?|label_id|labelid)\b", re.I),
    re.compile(r"\blabel-[a-z0-9]+\b", re.I),
    re.compile(r"\b(?:anomaly_start|anomaly_end|anomaly_type|root_cause)\b", re.I),
    re.compile(r"(?:^|[\\/])data[\\/]labels(?:[\\/]|$)", re.I),
    re.compile(r"\b(?:final[_ -]?test|expected[_ -]?test[_ -]?outcome)\b", re.I),
    re.compile(r"\b\d{4}-\d{2}-\d{2}t\d{2}:\d{2}", re.I),
)
_TOKEN = re.compile(r"[a-z0-9_]+", re.I)


def audit_compiled_records(
    records: tuple[CompiledRecord, ...], *, similarity_threshold: float
) -> tuple[AuditIssue, ...]:
    """Return every deterministic research-integrity finding."""
    if not 0.0 < similarity_threshold <= 1.0:
        raise ValueError("similarity_threshold must be in (0, 1]")
    issues: list[AuditIssue] = []
    issues.extend(_audit_record_ids_and_payloads(records))
    issues.extend(_audit_protected_splits(records))
    issues.extend(_audit_cross_split_content(records, similarity_threshold))
    issues.extend(_audit_source_feedback(records))
    for record in records:
        issues.extend(_audit_record(record))
    return tuple(issues)


def require_audit_clean(
    records: tuple[CompiledRecord, ...], *, similarity_threshold: float
) -> None:
    """Raise when any compiler audit finding is present."""
    issues = audit_compiled_records(records, similarity_threshold=similarity_threshold)
    if issues:
        raise CompilerAuditError(issues)


def _audit_record_ids_and_payloads(
    records: tuple[CompiledRecord, ...],
) -> list[AuditIssue]:
    issues: list[AuditIssue] = []
    ids: dict[str, list[str]] = defaultdict(list)
    payloads: dict[str, list[str]] = defaultdict(list)
    for record in records:
        ids[record.record_id].append(record.record_id)
        payload = record_to_payload(record)
        semantic = {
            "record_type": payload["record_type"],
            "prompt": payload["prompt"],
            "chosen": payload["chosen"],
            "rejected": payload["rejected"],
        }
        digest = hashlib.sha256(canonical_json_bytes(semantic)).hexdigest()
        payloads[digest].append(record.record_id)
    for record_id, occurrences in ids.items():
        if len(occurrences) > 1:
            issues.append(
                AuditIssue(
                    AuditCode.DUPLICATE_RECORD_ID,
                    f"record_id {record_id} occurs {len(occurrences)} times",
                    tuple(occurrences),
                )
            )
    for digest, record_ids in payloads.items():
        if len(record_ids) > 1:
            issues.append(
                AuditIssue(
                    AuditCode.DUPLICATE_PAYLOAD,
                    f"model-visible semantic payload {digest} is duplicated",
                    tuple(record_ids),
                )
            )
    return issues


def _audit_protected_splits(records: tuple[CompiledRecord, ...]) -> list[AuditIssue]:
    groups: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    for record in records:
        for group_id in record.protected_group_ids:
            groups[group_id][record.split.value].append(record.record_id)
    return [
        AuditIssue(
            AuditCode.PROTECTED_SPLIT_CROSSING,
            f"protected group {group_id} crosses splits {sorted(by_split)}",
            tuple(
                record_id for split in sorted(by_split) for record_id in by_split[split]
            ),
        )
        for group_id, by_split in groups.items()
        if len(by_split) > 1
    ]


def _audit_cross_split_content(
    records: tuple[CompiledRecord, ...], threshold: float
) -> list[AuditIssue]:
    issues: list[AuditIssue] = []
    signatures = {record.record_id: _content_signature(record) for record in records}
    tokens = {record.record_id: _content_tokens(record) for record in records}
    for index, left in enumerate(records):
        for right in records[index + 1 :]:
            if left.split is right.split or left.record_type is not right.record_type:
                continue
            pair = (left.record_id, right.record_id)
            if signatures[left.record_id] == signatures[right.record_id]:
                issues.append(
                    AuditIssue(
                        AuditCode.CROSS_SPLIT_DUPLICATE,
                        "normalized model-visible content appears in different splits",
                        pair,
                    )
                )
                continue
            similarity = _jaccard(tokens[left.record_id], tokens[right.record_id])
            if similarity >= threshold:
                issues.append(
                    AuditIssue(
                        AuditCode.CROSS_SPLIT_NEAR_DUPLICATE,
                        f"cross-split token similarity {similarity:.4f} meets threshold {threshold:.4f}",
                        pair,
                    )
                )
    return issues


def _audit_source_feedback(records: tuple[CompiledRecord, ...]) -> list[AuditIssue]:
    snapshots: dict[str, tuple[str, str]] = {}
    issues: list[AuditIssue] = []
    for record in records:
        payload = record_to_payload(record)["source_feedback"]
        digest = hashlib.sha256(canonical_json_bytes(payload)).hexdigest()
        current = (digest, record.source_feedback.episode_sha256)
        prior = snapshots.setdefault(record.source_feedback_episode_id, current)
        if prior != current:
            issues.append(
                AuditIssue(
                    AuditCode.SOURCE_FEEDBACK_MISMATCH,
                    "one source feedback episode has inconsistent snapshots",
                    (record.record_id,),
                )
            )
        if any(
            review.episode_sha256 != record.source_feedback.episode_sha256
            for review in record.provenance.reviews
        ):
            issues.append(
                AuditIssue(
                    AuditCode.SOURCE_FEEDBACK_MISMATCH,
                    "review approval hash differs from source feedback episode hash",
                    (record.record_id,),
                )
            )
        if (
            record.record_type is CompiledRecordType.PRESERVATION
            and record.source_feedback_episode_id != record.source_feedback.episode_id
        ):
            issues.append(
                AuditIssue(
                    AuditCode.PRESERVATION_SOURCE_MISMATCH,
                    "preservation record does not reference its source feedback",
                    (record.record_id,),
                )
            )
    return issues


def _audit_record(record: CompiledRecord) -> list[AuditIssue]:
    issues: list[AuditIssue] = []
    visible = record_to_payload(record)
    visible_text = json.dumps(
        {
            "prompt": visible["prompt"],
            "chosen": visible["chosen"],
            "rejected": visible["rejected"],
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    if any(pattern.search(visible_text) for pattern in _PRIVATE_PATTERNS):
        issues.append(
            AuditIssue(
                AuditCode.PRIVATE_CONTENT,
                "model-visible content contains a private-label or final-test token",
                (record.record_id,),
            )
        )
    expected_mode = {
        CompiledRecordType.SFT: PromptMode.APPLY_FEEDBACK,
        CompiledRecordType.PREFERENCE: PromptMode.APPLY_FEEDBACK,
        CompiledRecordType.TRANSFER: PromptMode.TRANSFER_WITHOUT_FEEDBACK,
        CompiledRecordType.PRESERVATION: PromptMode.PRESERVE_NEAR_TWIN,
    }[record.record_type]
    if record.prompt.mode is not expected_mode:
        issues.append(
            AuditIssue(
                AuditCode.PROMPT_MODE_MISMATCH,
                "record type and prompt mode differ",
                (record.record_id,),
            )
        )
    chosen_issue = _output_issue(record.chosen)
    if chosen_issue is not None:
        issues.append(
            AuditIssue(
                AuditCode.INVALID_CHOSEN_OUTPUT,
                chosen_issue,
                (record.record_id,),
            )
        )
    if record.rejected is not None:
        rejected_issue = _output_issue(record.rejected)
        if rejected_issue is not None:
            issues.append(
                AuditIssue(
                    AuditCode.INVALID_REJECTED_OUTPUT,
                    rejected_issue,
                    (record.record_id,),
                )
            )
        if (
            record.expected_rejected_behavioral_failure is None
            or record.rejection_reason is None
        ):
            issues.append(
                AuditIssue(
                    AuditCode.NONBEHAVIORAL_REJECTION,
                    "rejected output lacks an explicit behavioral reason",
                    (record.record_id,),
                )
            )
    return issues


def _output_issue(output: CompiledOutput) -> str | None:
    if output.abstain:
        return None
    assert output.revised_query is not None
    assert output.revised_query_sha256 is not None
    validation = validate_kql(output.revised_query)
    if not validation.valid:
        return "; ".join(issue.message for issue in validation.issues)
    observed_hash = normalized_kql_sha256(output.revised_query)
    if observed_hash != output.revised_query_sha256:
        return "revised query hash does not match normalized KQL"
    return None


def _content_signature(record: CompiledRecord) -> str:
    query_values = [record.prompt.query_before]
    for output in (record.chosen, record.rejected):
        if output is not None and output.revised_query is not None:
            query_values.append(output.revised_query)
    payload = {
        "record_type": record.record_type.value,
        "context_scenario_family": record.prompt.context_scenario_family,
        "observable_conditions": list(record.prompt.observable_conditions),
        "query_hashes": [normalized_kql_sha256(query) for query in query_values],
    }
    return hashlib.sha256(canonical_json_bytes(payload)).hexdigest()


def _content_tokens(record: CompiledRecord) -> frozenset[str]:
    payload = record_to_payload(record)
    visible = json.dumps(
        {
            "record_type": payload["record_type"],
            "prompt": payload["prompt"],
            "chosen": payload["chosen"],
            "rejected": payload["rejected"],
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    return frozenset(token.casefold() for token in _TOKEN.findall(visible))


def _jaccard(left: frozenset[str], right: frozenset[str]) -> float:
    if not left and not right:
        return 1.0
    return len(left & right) / len(left | right)
