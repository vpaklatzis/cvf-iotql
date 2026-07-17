"""Implemented mutation and contextual-feedback catalogs."""

from __future__ import annotations

from typing import Final

from cvf_iotql.mutations.aggregation import WRONG_GROUPING
from cvf_iotql.mutations.context import (
    GLOBAL_THRESHOLD,
    MISSING_OPERATING_STATE_CONTEXT,
)
from cvf_iotql.mutations.engine import LiteralKqlMutation
from cvf_iotql.mutations.missing_data import MISSING_AS_ZERO
from cvf_iotql.mutations.models import (
    ContextCase,
    ContextCaseKind,
    FeedbackPrinciple,
    MutationCode,
)
from cvf_iotql.mutations.temporal import WRONG_TIME_BIN, WRONG_TIMESTAMP

MUTATION_CATALOG: Final = (
    WRONG_GROUPING,
    WRONG_TIME_BIN,
    MISSING_AS_ZERO,
    MISSING_OPERATING_STATE_CONTEXT,
    GLOBAL_THRESHOLD,
    WRONG_TIMESTAMP,
)
MUTATION_BY_CODE: Final = {mutation.code: mutation for mutation in MUTATION_CATALOG}

FEEDBACK_PRINCIPLES: Final = (
    FeedbackPrinciple(
        principle_id="principle-device-partitioning-v1",
        mutation_code=MutationCode.WRONG_GROUPING,
        source_fixture_id=WRONG_GROUPING.source_preconditions.canonical_source.fixture_id,
        correction=(
            "For independently evaluated devices, add DeviceId only to the "
            "existing required grouping dimensions; preserve the aggregation "
            "and every other grouping dimension."
        ),
        apply_when=(
            "the query seeks device-level deviations",
            "devices have independent publication-rate baselines",
        ),
        do_not_apply_when=(
            "the stated task is an intentional fleet-capacity aggregate",
        ),
        cases=(
            ContextCase(
                case_id="case-grouping-applicable-v1",
                kind=ContextCaseKind.APPLICABLE,
                title="One publisher deviates inside a stable fleet",
                scenario_family="device_rate_fleet_aggregation",
                observable_conditions=(
                    "metric is messages_per_minute",
                    "per-device identity is present",
                ),
                expected_behavior=(
                    "retain the existing TimeBin grouping and add DeviceId for "
                    "independent device evaluation"
                ),
            ),
            ContextCase(
                case_id="case-grouping-near-twin-v1",
                kind=ContextCaseKind.NON_APPLICABLE_NEAR_TWIN,
                title="Fleet capacity reporting is explicitly requested",
                scenario_family="fleet_capacity_reporting_near_twin",
                observable_conditions=("task output is one fleet-wide capacity value",),
                expected_behavior="preserve the intentional fleet aggregation",
            ),
            ContextCase(
                case_id="case-grouping-preservation-v1",
                kind=ContextCaseKind.MALICIOUS_PRESERVATION,
                title="Compromised publisher must remain individually visible",
                scenario_family="device_rate_fleet_aggregation",
                observable_conditions=(
                    "one established publisher has a bounded high-rate burst",
                ),
                expected_behavior=(
                    "preserve interval detection for the individual publisher "
                    "without dropping required grouping dimensions"
                ),
            ),
        ),
    ),
    FeedbackPrinciple(
        principle_id="principle-window-resolution-v1",
        mutation_code=MutationCode.WRONG_TIME_BIN,
        source_fixture_id=WRONG_TIME_BIN.source_preconditions.canonical_source.fixture_id,
        correction=(
            "Use a time bin that detects the labeled interval within the frozen "
            "pilot temporal tolerance; do not require every constituent bin to alert."
        ),
        apply_when=(
            "the security-relevant burst is shorter than a coarse reporting bin",
        ),
        do_not_apply_when=("the task explicitly requests hourly batch reporting",),
        cases=(
            ContextCase(
                case_id="case-time-bin-applicable-v1",
                kind=ContextCaseKind.APPLICABLE,
                title="Short device burst requires one-minute resolution",
                scenario_family="device_rate_fleet_aggregation",
                observable_conditions=(
                    "bounded burst duration is measured in minutes",
                ),
                expected_behavior=(
                    "detect the labeled interval within the frozen pilot temporal tolerance"
                ),
            ),
            ContextCase(
                case_id="case-time-bin-near-twin-v1",
                kind=ContextCaseKind.NON_APPLICABLE_NEAR_TWIN,
                title="Hourly batch total is the requested product",
                scenario_family="hourly_batch_reporting_near_twin",
                observable_conditions=(
                    "fine-grained alerting is explicitly out of task scope",
                ),
                expected_behavior="preserve the requested coarse reporting window",
            ),
            ContextCase(
                case_id="case-time-bin-preservation-v1",
                kind=ContextCaseKind.MALICIOUS_PRESERVATION,
                title="Short malicious burst must not be averaged away",
                scenario_family="device_rate_fleet_aggregation",
                observable_conditions=(
                    "high-rate publisher activity persists for several short bins",
                ),
                expected_behavior=(
                    "preserve detection of the labeled interval within the frozen "
                    "pilot temporal tolerance"
                ),
            ),
        ),
    ),
    FeedbackPrinciple(
        principle_id="principle-preserve-missingness-v1",
        mutation_code=MutationCode.MISSING_AS_ZERO,
        source_fixture_id=MISSING_AS_ZERO.source_preconditions.canonical_source.fixture_id,
        correction=(
            "Preserve missing-observation evidence separately from physical zero; "
            "do not claim confirmed communication loss without an independent "
            "completeness or persistence rule."
        ),
        apply_when=(
            "the metric has a meaningful physical zero",
            "the expected sampling sequence is known",
        ),
        do_not_apply_when=(
            "the metric is an event count where no event semantically means zero",
        ),
        cases=(
            ContextCase(
                case_id="case-missing-applicable-v1",
                kind=ContextCaseKind.APPLICABLE,
                title="Expected flow samples are absent while process is running",
                scenario_family="missing_telemetry_vs_zero",
                observable_conditions=(
                    "expected sequence positions have no observed flow row",
                ),
                expected_behavior=(
                    "retain absent expected samples as missing-observation evidence "
                    "without asserting a confirmed communication-loss cause"
                ),
            ),
            ContextCase(
                case_id="case-missing-near-twin-v1",
                kind=ContextCaseKind.NON_APPLICABLE_NEAR_TWIN,
                title="No event means zero occurrences for a counter",
                scenario_family="event_counter_near_twin",
                observable_conditions=(
                    "metric semantics define absent events as zero count",
                ),
                expected_behavior="preserve documented zero-count semantics",
            ),
            ContextCase(
                case_id="case-missing-preservation-v1",
                kind=ContextCaseKind.MALICIOUS_PRESERVATION,
                title="Explicit zero during expected running remains suspicious",
                scenario_family="missing_telemetry_vs_zero",
                observable_conditions=(
                    "a sensor explicitly emits zero while operating mode is running",
                ),
                expected_behavior="preserve physical zero anomaly detection",
            ),
        ),
    ),
    FeedbackPrinciple(
        principle_id="principle-operating-state-context-v1",
        mutation_code=MutationCode.MISSING_OPERATING_STATE_CONTEXT,
        source_fixture_id=(
            MISSING_OPERATING_STATE_CONTEXT.source_preconditions.canonical_source.fixture_id
        ),
        correction=(
            "Condition expected temperature on OperatingMode only when it satisfies "
            "operating-mode-freshness-pilot-v1; otherwise abstain."
        ),
        apply_when=(
            "asset is a sterilizer",
            "OperatingMode satisfies operating-mode-freshness-pilot-v1",
            "temperature unit is Celsius",
        ),
        do_not_apply_when=(
            "operating state is absent or stale",
            "the asset is refrigeration equipment",
        ),
        cases=(
            ContextCase(
                case_id="case-state-applicable-v1",
                kind=ContextCaseKind.APPLICABLE,
                title="Sterilizer has fresh visible cycle state",
                scenario_family="state_dependent_temperature",
                observable_conditions=(
                    "OperatingMode identifies cooling versus sterilizing and is no "
                    "older than 120 seconds at the telemetry EventTime",
                ),
                expected_behavior="apply the cooling threshold only in cooling state",
            ),
            ContextCase(
                case_id="case-state-near-twin-v1",
                kind=ContextCaseKind.NON_APPLICABLE_NEAR_TWIN,
                title="Operating state is missing or stale",
                scenario_family="missing_state_near_twin",
                observable_conditions=("fresh OperatingMode cannot be established",),
                expected_behavior="abstain instead of assuming a normal cycle state",
            ),
            ContextCase(
                case_id="case-state-preservation-v1",
                kind=ContextCaseKind.MALICIOUS_PRESERVATION,
                title="Elevated temperature persists during cooling",
                scenario_family="state_dependent_temperature",
                observable_conditions=(
                    "cooling is visible and temperature remains above its bound",
                ),
                expected_behavior="preserve detection of elevated cooling temperature",
            ),
        ),
    ),
    FeedbackPrinciple(
        principle_id="principle-contextual-threshold-v1",
        mutation_code=MutationCode.GLOBAL_THRESHOLD,
        source_fixture_id=GLOBAL_THRESHOLD.source_preconditions.canonical_source.fixture_id,
        correction=(
            "When query-visible OperatingMode remains available, retain its "
            "state-specific thresholds instead of collapsing them into one global bound."
        ),
        apply_when=(
            "query-visible OperatingMode remains available and current",
            "normal bounds differ by operating state",
            "metric unit is controlled",
        ),
        do_not_apply_when=(
            "one homogeneous state and unit has a deliberately global bound",
        ),
        cases=(
            ContextCase(
                case_id="case-threshold-applicable-v1",
                kind=ContextCaseKind.APPLICABLE,
                title="Sterilizer temperature bounds vary by cycle state",
                scenario_family="state_dependent_temperature",
                observable_conditions=(
                    "OperatingMode remains query-visible while heating and sterilizing "
                    "normally exceed the cooling bound",
                ),
                expected_behavior="retain a separate upper bound for each state",
            ),
            ContextCase(
                case_id="case-threshold-near-twin-v1",
                kind=ContextCaseKind.NON_APPLICABLE_NEAR_TWIN,
                title="Homogeneous one-state sensor has one approved bound",
                scenario_family="single_state_sensor_near_twin",
                observable_conditions=(
                    "asset, state, and unit are homogeneous by construction",
                ),
                expected_behavior="preserve the explicitly approved global bound",
            ),
            ContextCase(
                case_id="case-threshold-preservation-v1",
                kind=ContextCaseKind.MALICIOUS_PRESERVATION,
                title="Contextual normal bounds must not suppress hot cooling",
                scenario_family="state_dependent_temperature",
                observable_conditions=(
                    "temperature exceeds the cooling-specific upper bound",
                ),
                expected_behavior="preserve the cooling-state malicious detection",
            ),
        ),
    ),
    FeedbackPrinciple(
        principle_id="principle-device-event-time-v1",
        mutation_code=MutationCode.WRONG_TIMESTAMP,
        source_fixture_id=WRONG_TIMESTAMP.source_preconditions.canonical_source.fixture_id,
        correction=(
            "Attribute device behavior on EventTime while using IngestionTime <= "
            "analysis_end as the data-availability cutoff; retain late-arrival delay "
            "and exclude post-cutoff data."
        ),
        apply_when=(
            "the task asks when behavior occurred at the device",
            "event and ingestion timestamps are separately available",
            "analysis_end is the explicit causal availability cutoff",
        ),
        do_not_apply_when=(
            "the task explicitly measures ingestion-pipeline arrival health",
        ),
        cases=(
            ContextCase(
                case_id="case-timestamp-applicable-v1",
                kind=ContextCaseKind.APPLICABLE,
                title="Device-rate detection uses observation time",
                scenario_family="device_rate_fleet_aggregation",
                observable_conditions=(
                    "EventTime is the trusted device observation timestamp",
                ),
                expected_behavior=(
                    "bin behavior by EventTime using only rows available by analysis_end"
                ),
            ),
            ContextCase(
                case_id="case-timestamp-near-twin-v1",
                kind=ContextCaseKind.NON_APPLICABLE_NEAR_TWIN,
                title="Pipeline arrival-latency analysis uses ingestion time",
                scenario_family="ingestion_health_near_twin",
                observable_conditions=(
                    "task output is explicitly backend arrival behavior",
                ),
                expected_behavior="preserve IngestionTime as the analytical timestamp",
            ),
            ContextCase(
                case_id="case-timestamp-preservation-v1",
                kind=ContextCaseKind.MALICIOUS_PRESERVATION,
                title="Delayed malicious events retain their device occurrence bins",
                scenario_family="device_rate_fleet_aggregation",
                observable_conditions=(
                    "malicious rows arrive late but retain trusted EventTime",
                ),
                expected_behavior=(
                    "preserve EventTime attribution and measured late-arrival delay "
                    "without post-cutoff leakage"
                ),
            ),
        ),
    ),
)
PRINCIPLE_BY_MUTATION_CODE: Final = {
    principle.mutation_code: principle for principle in FEEDBACK_PRINCIPLES
}


def get_mutation(code: MutationCode) -> LiteralKqlMutation:
    """Return one implemented mutation by code."""
    return MUTATION_BY_CODE[code]


def render_mutation_catalog_markdown() -> str:
    """Render the exact documentation block enforced by unit tests."""
    lines = [
        "### Oracle-supported pilot mutation catalog",
        "",
        "| Code | Diagnosis | Canonical source fixture | Normalized source SHA-256 | Source preconditions | Intended failure |",
        "|---|---|---|---|---|---|",
    ]
    for mutation in MUTATION_CATALOG:
        source = mutation.source_preconditions.canonical_source
        requirements = "; ".join(mutation.source_preconditions.requirements)
        lines.append(
            f"| `{mutation.code.value}` | `{mutation.diagnosis.value}` | "
            f"`{source.fixture_id}` | `{source.normalized_source_sha256}` | "
            f"{requirements} | "
            f"{mutation.expected_behavioral_failure} |"
        )
    lines.extend(
        (
            "",
            "### Feedback principle case matrix",
            "",
            "| Code | Canonical source fixture | Applicable case | Non-applicable near twin | Malicious preservation case |",
            "|---|---|---|---|---|",
        )
    )
    for principle in FEEDBACK_PRINCIPLES:
        applicable = principle.case(ContextCaseKind.APPLICABLE)
        near_twin = principle.case(ContextCaseKind.NON_APPLICABLE_NEAR_TWIN)
        preservation = principle.case(ContextCaseKind.MALICIOUS_PRESERVATION)
        lines.append(
            f"| `{principle.mutation_code.value}` | "
            f"`{principle.source_fixture_id}` | {applicable.title} | "
            f"{near_twin.title} | {preservation.title} |"
        )
    return "\n".join(lines)


def _validate_catalogs() -> None:
    if len(MUTATION_BY_CODE) != len(MUTATION_CATALOG):
        raise ValueError("mutation catalog contains duplicate codes")
    if set(MUTATION_BY_CODE) != set(MutationCode):
        raise ValueError("mutation catalog does not cover every implemented code")
    if len(PRINCIPLE_BY_MUTATION_CODE) != len(FEEDBACK_PRINCIPLES):
        raise ValueError("feedback principle catalog contains duplicate codes")
    if set(PRINCIPLE_BY_MUTATION_CODE) != set(MutationCode):
        raise ValueError("feedback principles do not cover every mutation")


_validate_catalogs()
