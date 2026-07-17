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

### Repository record format

The canonical review candidate is
`data/annotations/pilot-feedback-review-candidate-v2.json` under the frozen
policy in `configs/feedback/pilot.toml`. The rejected v1 artifact remains at
`data/annotations/pilot-feedback-drafts-v1.json` as an immutable provenance
source. Each v2 episode records:

- a controlled diagnosis and critique;
- explicit `apply_when`, `do_not_apply_when`, and desired-change arrays;
- public mutation, canonical-query, applicable-case, near-twin, and malicious
  preservation references;
- the original v1 episode ID and complete content hash;
- original annotation confidence, lifecycle status, `llm_draft` authorship,
  author ID, policy identity, and UTC creation time;
- the canonical source fixture/hash, deterministic mutation seed and output
  hash, and optional accepted-query fixture/hash; and
- either corrected expected behavior or an explicit abstention target;
- one active-context ID, role, and hash, where the hash includes any referenced
  observable policy; and
- three immutable native-evidence bindings: active, non-applicable near twin,
  and malicious preservation. Each binding resolves to accepted and defective
  native execution IDs and result hashes.

The catalog, policy, contexts, and native evidence have canonical SHA-256
hashes. A structured analyst review contains the complete review-candidate
catalog SHA-256 plus every episode version and content hash, so editing any
reviewed content makes that approval stale. The hash in a review is the
candidate with review arrays empty; this avoids a circular hash when the
review record is appended to a separate review-state snapshot. The immutable
candidate remains unchanged.

Two gates are deliberately separate:

1. **Machine quality** checks schema, public evidence, deterministic mutation
   provenance, scope/case consistency, target behavior, and private-content
   exclusions.
2. **Release eligibility** additionally requires structured human agreement on
   diagnosis, critique, applicability, counter-scope, desired changes,
   evidence, active context, behavior, and provenance; human-approved
   confidence of at least `0.8`; and two independent human reviews or valid
   human adjudication of those reviews.

The v2 episodes deliberately remain `llm_draft` artifacts at confidence `0.4`
and status `needs_human_review`. Human judgments live in separate attestations;
review must never rewrite the draft as human-authored from inception or replace
its draft confidence. The current r2 review-state snapshot contains two
independent accepting analyst attestations at confidence `0.8`, so all seven
episodes pass the frozen release gate. The prior warning still applies to any
future candidate lacking both reviews: machine quality alone is not training
approval.

The active-context policy `operating-mode-freshness-pilot-v1` uses only
query-visible evidence: choose the latest `OperatingMode` at or before the
telemetry `EventTime`, require an age of at most 120 seconds, and require the
state row's `IngestionTime` to be no later than `analysis_end`. Missing, future,
or older state requires abstention.

### Catalog coverage and downstream scope

The catalog root must declare mutation coverage explicitly. The current pilot
contains seven episodes across six oracle-supported mutation families,
including one QD-07 abstention episode. It lists QD-08 as deferred to issue 022
under the human-approved decision `adr-defer-qd-08-v1`; QD-08 is not an
implemented seventh family.

An implemented code means only that the catalog contains an episode for that
family. It does not mean that any episode is human-approved. Before Issue 010
can compile a requested mutation, the exact catalog and quality report must
resolve that code to either:

1. at least one release-eligible, human-approved episode; or
2. an explicit structured deferral.

Any other requested code fails closed. A deferred code remains visible in
coverage and milestone reports but produces no feedback, prompt, or training
record. In particular, no QD-08 record may be created before issue 022 has a
native behavioral oracle and completed human annotation review.

Validate the machine gate locally with:

```bash
make PYTHON=.venv/bin/python validate-feedback
```

The stricter command verifies that enough real independent human reviews are
recorded and now exits successfully for the r2 state:

```bash
.venv/bin/python -m cvf_iotql validate-feedback --require-release-ready
```

### Abstention target

When context required for a safe correction is missing or stale, use target
kind `abstain`. Set both accepted-query fields to `null`, bind the dedicated
missing-or-stale active context, identify the failed observable freshness
policy, explain why a target cannot be selected safely, and record the expected
abstention behavior. A diagnostic native execution may demonstrate how the
state-aware and state-blind queries behave, but it does not convert abstention
into an accepted corrected query.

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
controlled mutation QD-07
canonical query fixture kql-state-temperature-cooling-good-v1
applicable context case case-state-applicable-v1
non-applicable context case case-state-near-twin-v1
preservation context case case-state-preservation-v1
```

Evidence should support the diagnosis and desired change. Private hidden-label
IDs, anomaly boundaries, raw device IDs, and final-test outcomes belong only in
the evaluator and must not appear in model-visible annotation records.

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

For every release-eligible pilot episode:

1. A human analyst reviews the complete candidate hash and separately attests
   to diagnosis, critique, applicability, non-applicability, desired changes,
   evidence binding, active context, expected behavior, provenance, and
   human-approved confidence.
2. At least two human reviewers independently record those attestations for
   every exact episode version/hash. The source `llm_draft` provenance and
   draft confidence remain unchanged.
3. Two accepting reviews satisfy the review gate when they are independent of
   the draft author and each other.
4. Any rejection, requested change, or escalation requires a third independent
   human adjudicator. The adjudication must reference all human reviews and
   accept the corrected target or affirm abstention.
5. A material revision creates a new episode version and hash; reviews of the
   old content do not transfer. Preserve the original reviews and adjudication.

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
- [ ] Authorship is truthful; generated drafts are not labelled human-authored.
- [ ] Human agreement and approved confidence are stored in a separate review
  bound to the complete candidate SHA-256.
- [ ] Corrected query passes execution and behavior checks.
- [ ] No sensitive operational details are included.
- [ ] Two independent human reviews or a valid human adjudication are recorded.
- [ ] Catalog coverage identifies every requested mutation as represented or
  explicitly deferred.
