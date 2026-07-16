# Analyst Annotation Guide

## 1. Purpose

Analyst feedback is the central supervision signal. A useful critique must explain not only what is wrong, but also **where the correction applies and where it must not apply**.

The annotation objective is to capture stable reasoning without embedding transient secrets, device identities, or one-off incident facts into model parameters.

## 2. Required annotation fields

Every feedback episode must include:

```text
Diagnosis
Critique
Apply when
Do not apply when
Desired changes
Evidence references
Analyst confidence
Provenance
Accepted corrected query or accepted behavior
```

## 3. Good feedback pattern

Use this structure:

> **Problem:** The query combines all devices and treats normal sterilization temperature as anomalous.  
> **Apply when:** The asset is a sterilizer and operating-state telemetry is present and fresh.  
> **Change:** Partition by device and condition the expected temperature on operating mode.  
> **Do not apply when:** Temperature remains elevated during cooling, the state is missing or stale, or the asset is refrigeration equipment.  
> **Preserve:** Keep detection of high temperature after the sterilization cycle and do not globally raise the threshold.

## 4. Weak feedback examples

### Too vague

> Fix the false positives.

Missing diagnosis, scope, and expected behavior.

### Universalizes a contextual fact

> High temperature is normal.

Unsafe because temperature is state- and asset-dependent.

### Gives only a final query

> Use this KQL instead.

A corrected query is useful, but without rationale and scope the project cannot test contextual learning.

### Encodes a transient fact into weights

> Device `plant-a-sterilizer-07` is trusted this week.

Store this in retrieval or configuration, not as a stable training principle.

## 5. Diagnosis taxonomy

Annotators may select multiple codes:

```text
wrong_grouping
wrong_time_bin
wrong_baseline_window
temporal_leakage
missing_as_zero
unsafe_interpolation
missing_operating_state_context
unsafe_global_exception
global_threshold
wrong_timestamp
unit_mismatch
stale_context
join_multiplication
missing_persistence
excessive_persistence
empty_behavior_repair
query_cost_risk
other
```

Use `other` only with a clear explanation.

## 6. Applicability rules

`apply_when` should describe the minimum conditions under which the critique is valid.

Good conditions are observable and testable:

- Asset type is sterilizer.
- Operating state is present and no older than two sampling intervals.
- Metric unit is Celsius.
- Device has at least seven days of baseline history.
- Maintenance window is approved for the affected production line.

Avoid subjective conditions such as “when this looks suspicious.”

## 7. Non-applicability rules

`do_not_apply_when` should include:

- Near-identical cases where the correction is unsafe.
- Cases requiring abstention.
- Other device classes.
- Malicious cases that an exception must not suppress.

At least one condition should be represented by a matched benchmark case.

## 8. Evidence references

Reference evidence by stable IDs rather than copying large raw telemetry blocks into feedback.

Examples:

```text
false-positive interval normal-018
missed anomaly label-042
query execution result result-201
context record context-17
```

Evidence should support the diagnosis and desired change.

## 9. Confidence

Use a calibrated scale:

| Confidence | Meaning |
|---:|---|
| 1.0 | Verified by query execution and domain review |
| 0.8 | Strong evidence; minor uncertainty remains |
| 0.6 | Plausible but requires adjudication |
| 0.4 | Exploratory hypothesis; do not train without review |
| 0.0 | Rejected or invalid feedback |

Define a minimum training threshold before dataset compilation.

## 10. Feedback categories

Classify feedback by where it belongs:

| Category | Example | Preferred mechanism |
|---|---|---|
| Stable temporal principle | Partition independent devices | Parameter adapter |
| Stable domain heuristic | State-aware thresholds | Adapter with preservation examples |
| Backend-specific KQL detail | Correct `make-series` null handling | KQL adapter |
| Organization policy | Approved maintenance policy | Versioned adapter or retrieval, depending on stability |
| Current device fact | Device currently under maintenance | Retrieval/configuration only |
| Secret or identity | Internal hostname or credential | Never include in training |

## 11. Corrected query review

Before accepting a corrected query:

- It parses and executes.
- It returns the required result schema.
- It fixes the diagnosed defect.
- It detects the malicious preservation case.
- It does not alert the matched normal interval.
- It does not access hidden labels.
- It does not introduce an unbounded scan without justification.

## 12. Adjudication

For a reviewed subset:

1. Two analysts annotate independently.
2. Compare diagnosis, applicability, non-applicability, and desired behavior.
3. Resolve disagreements with a third reviewer or documented consensus process.
4. Preserve original annotations and adjudicated output.

Measure agreement separately for categorical diagnosis and contextual conditions.

## 13. Poisoning and provenance controls

- Use authenticated reviewer identities in production extensions.
- Store hashed annotator identifiers in released data.
- Require secondary approval for broad exemptions.
- Flag feedback that reduces malicious recall.
- Reject feedback referencing unauthorized data or live-system actions.
- Batch model updates rather than training immediately on one comment.

## 14. Annotation checklist

Before marking an episode complete:

- [ ] Diagnosis identifies the behavioral failure.
- [ ] Critique explains why the query failed.
- [ ] `apply_when` is observable and testable.
- [ ] `do_not_apply_when` includes a near twin.
- [ ] A malicious preservation case is named.
- [ ] Desired changes do not prescribe unsafe global suppression.
- [ ] Evidence references exist.
- [ ] Confidence and provenance are recorded.
- [ ] Corrected query passes execution and behavior checks.
- [ ] No sensitive operational details are included.
