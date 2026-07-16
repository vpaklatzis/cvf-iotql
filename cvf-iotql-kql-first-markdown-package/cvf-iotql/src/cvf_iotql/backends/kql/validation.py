"""Conservative static policy checks for native KQL query artifacts."""

from __future__ import annotations

import re

from cvf_iotql.backends.base import ValidationIssue, ValidationResult

_MANAGEMENT_COMMAND = re.compile(r"(?:\A|;)\s*\.", re.IGNORECASE | re.MULTILINE)
_HIDDEN_LABEL_REFERENCE = re.compile(
    r"\b(?:HiddenAnomalyIntervals?|AnomalyLabels?|LabelId|label_id)\b|data/labels",
    re.IGNORECASE,
)
_EXTERNAL_ACCESS = re.compile(
    r"\b(?:externaldata|external_table|externaldata_uri)\s*\(",
    re.IGNORECASE,
)
_REMOTE_ACCESS = re.compile(r"\b(?:cluster|database)\s*\(", re.IGNORECASE)
_SANDBOX_PLUGIN = re.compile(r"\b(?:evaluate\s+python|evaluate\s+r)\b", re.IGNORECASE)
_PARAMETER_DECLARATION = re.compile(r"\bdeclare\s+query_parameters\b", re.IGNORECASE)
_TELEMETRY_REBIND = re.compile(r"\blet\s+IoTTelemetry\s*=", re.IGNORECASE)
_DYNAMIC_TABLE = re.compile(r"\btable\s*\(", re.IGNORECASE)
_WILDCARD_ENTITY_SCAN = re.compile(
    r"\b(?:search|find)\b|\bunion\s+(?:withsource\s*=\s*\w+\s+)?\*",
    re.IGNORECASE,
)
_TELEMETRY_REFERENCE = re.compile(r"\bIoTTelemetry\b", re.IGNORECASE)


def validate_kql(query: str) -> ValidationResult:
    """Return static policy findings without treating them as native parsing."""
    issues: list[ValidationIssue] = []
    if not query.strip():
        issues.append(ValidationIssue("empty_query", "query must be non-empty"))
        return ValidationResult(valid=False, issues=tuple(issues))

    checks = (
        (
            _MANAGEMENT_COMMAND,
            "management_command",
            "generated queries cannot contain management commands",
        ),
        (
            _HIDDEN_LABEL_REFERENCE,
            "hidden_label_reference",
            "query references hidden-label storage or fields",
        ),
        (
            _EXTERNAL_ACCESS,
            "external_access",
            "external data and external table access are prohibited",
        ),
        (
            _REMOTE_ACCESS,
            "remote_access",
            "cross-database and cross-cluster access are prohibited",
        ),
        (
            _SANDBOX_PLUGIN,
            "sandbox_plugin",
            "sandboxed language plugins are prohibited",
        ),
        (
            _PARAMETER_DECLARATION,
            "parameter_declaration",
            "the harness owns causal query-parameter declarations",
        ),
        (
            _TELEMETRY_REBIND,
            "telemetry_rebind",
            "the harness owns the IoTTelemetry binding",
        ),
        (
            _DYNAMIC_TABLE,
            "dynamic_table_reference",
            "table() references are reserved for the causal harness wrapper",
        ),
        (
            _WILDCARD_ENTITY_SCAN,
            "wildcard_entity_scan",
            "wildcard entity scans can bypass the causal table binding",
        ),
    )
    for pattern, code, message in checks:
        if pattern.search(query) is not None:
            issues.append(ValidationIssue(code=code, message=message))
    return ValidationResult(valid=not issues, issues=tuple(issues))


def references_iot_telemetry(query: str) -> bool:
    """Return whether a query uses the table controlled by causal replay."""
    return _TELEMETRY_REFERENCE.search(query) is not None
