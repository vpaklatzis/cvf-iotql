"""Construction of hard-gate validity status for evaluation records."""

from __future__ import annotations

from cvf_iotql.evaluation.causal import ExecutionAttempt
from cvf_iotql.evaluation.models import CausalAuditRecord, ValidityStatus
from cvf_iotql.evaluation.policy import EvaluationPolicy


def assess_validity(
    attempt: ExecutionAttempt,
    *,
    output_schema_valid: bool,
    policy: EvaluationPolicy,
    causal_audit: CausalAuditRecord | None,
    schema_issue: str | None = None,
) -> ValidityStatus:
    """Combine execution, schema, and perturbation gates without hiding errors."""
    issues = list(attempt.issues)
    error_category = attempt.error_category
    if not output_schema_valid:
        if schema_issue is not None:
            issues.append(schema_issue)
        if attempt.execution_valid and error_category is None:
            error_category = "output_schema"

    audit_valid: bool | None = None
    if causal_audit is not None:
        audit_bounds_match = (
            attempt.analysis_start == causal_audit.analysis_start
            and attempt.analysis_end == causal_audit.analysis_end
        )
        audit_valid = causal_audit.passed and audit_bounds_match
        if not audit_bounds_match:
            issues.append("post-cutoff audit bounds differ from execution bounds")
            if error_category is None:
                error_category = "causal_audit_bounds"
        elif not causal_audit.passed:
            issues.append(
                "post-cutoff perturbation changed the causal result or did not "
                "change the retrospective control"
            )
            if error_category is None:
                error_category = "causal_leakage"
    elif policy.require_post_cutoff_perturbation:
        issues.append("required post-cutoff perturbation audit was not supplied")
        if error_category is None:
            error_category = "causal_audit_missing"

    return ValidityStatus(
        output_envelope_valid=attempt.output_envelope_valid,
        static_policy_valid=attempt.static_policy_valid,
        query_valid=attempt.query_valid,
        execution_valid=attempt.execution_valid,
        output_schema_valid=output_schema_valid and attempt.execution_valid,
        causal_bounds_valid=attempt.causal_bounds_valid,
        post_cutoff_audit_valid=audit_valid,
        error_category=error_category,
        issues=tuple(dict.fromkeys(issues)),
    )
