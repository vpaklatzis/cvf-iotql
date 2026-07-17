# Evaluation Plan

## 1. Evaluation principle

A generated query is not correct because it looks sophisticated or because its explanation sounds plausible. It must:

1. Parse.
2. Execute.
3. Return the required output schema.
4. Detect intended hidden anomaly intervals.
5. Avoid false alerts in matched normal intervals.
6. Preserve malicious detections when applying exceptions.
7. Avoid importing a correction into non-applicable contexts.

## 2. Temporal evaluation modes

### Causal replay — primary

For each decision checkpoint, execute the query with an explicit `analysis_end`. The query-visible dataset may contain later rows for ingestion convenience, but the candidate query must filter them out. Add an audit that detects post-cutoff access.

### Retrospective analysis — secondary

A query may analyze a complete historical series when the task is explicitly retrospective. Report these results separately because they answer a different operational question.

## 3. Evaluation pipeline

```text
Generated output envelope
→ JSON/schema validation
→ extract KQL
→ static checks
→ native Kusto execution
→ normalize result intervals
→ compare with hidden labels
→ compute contextual and anomaly metrics
→ write immutable result record
```

## 4. Hard validity gates

### Output-envelope validity

- Valid JSON or required structured format.
- Exactly one query artifact.
- No hidden-label references.
- Required fields present.

### KQL validity

- Query accepted by the native engine.
- Required tables and columns exist.
- No prohibited management command in a generated query.
- No attempt to access hidden-label storage.
- Execution finishes within the fixed timeout.
- In causal mode, behavioral attribution is half-open on EventTime
  (`analysis_start <= EventTime < analysis_end`) and query-visible rows also
  satisfy `IngestionTime <= analysis_end`; this preserves late-arrival delay
  while excluding post-cutoff availability leakage.

### Result-schema validity

The pilot should require a normalized output such as:

```text
DeviceId: string
AnomalyStart: datetime
AnomalyEnd: datetime
Score: real or nullable
Reason: string or nullable
```

A point result may be normalized into an interval using the configured bin width.

Invalid queries receive no behavioral credit. Report invalidity separately rather than silently dropping them.

## 5. Point metrics

Use when the query identifies individual timestamps or bins:

- Precision.
- Recall.
- F1.
- False positive rate.
- False alerts per device-day.

Point metrics can overcount long incidents, so they are secondary when the ground truth is interval-based.

## 6. Interval matching

Represent labels and predictions as half-open intervals `[start, end)`.

A prediction matches a label when:

- Device identity matches.
- Required scenario dimensions match.
- Temporal overlap exceeds the frozen threshold, or onset falls within the allowed tolerance.

Freeze one primary matching rule and use alternatives only for sensitivity analysis.

Possible overlap score:

\[
IoU = \frac{|P \cap G|}{|P \cup G|}
\]

Where \(P\) is a predicted interval and \(G\) is a ground-truth interval.

## 7. Interval metrics

- **Interval recall:** proportion of expected anomaly intervals detected.
- **Interval precision:** proportion of predicted intervals matched to a true anomaly.
- **Onset delay:** predicted start minus anomaly start.
- **Early-warning lead:** negative onset delay, reported separately.
- **Duration error:** absolute or signed difference in interval duration.
- **Duplicate alerts:** number of predictions matched to one true interval beyond the first.
- **Recovery delay:** predicted alert end minus anomaly end.
- **Missed-device count:** number of affected devices not detected.

## 8. Contextual-learning metrics

### Correction success

Binary per episode. A correction succeeds only if:

- The query is valid.
- The diagnosed defect is fixed.
- Required malicious intervals remain detected.
- Required normal intervals no longer alert or meet the specified reduction.

### Correction Gain

\[
CG = P(success_{adapted}) - P(success_{reference})
\]

Specify the reference method, normally the frozen model or ordinary preference method.

### Spillover event

A spillover event occurs when adaptation causes a previously correct non-applicable case to become incorrect in a way consistent with importing the learned feedback.

### Spillover Harm

\[
SH = P(spillover\ event)
\]

Report overall and by feedback principle.

### Preservation rate

Proportion of non-applicable cases whose correct behavior remains unchanged after adaptation.

### Transfer success

Proportion of analogous held-out tasks fixed without the original critique in the prompt.

## 9. Abstention metrics

Some cases are unsafe to repair without missing context.

Measure:

- Abstention precision: how often abstention was warranted.
- Abstention recall: how often the model abstained when required.
- Unsafe-answer rate: generated a confident query when required context was absent.
- Excessive-abstention rate: abstained despite sufficient context.

## 10. False-positive and false-negative cost

Report raw rates and scenario-specific weighted utility separately.

Do not hide a drop in malicious recall behind a large false-positive reduction. Every exception scenario must include a malicious preservation case.

A possible secondary utility score is:

\[
U = w_{TP}TP - w_{FP}FP - w_{FN}FN - w_{spill}Spillover
\]

Weights must be justified and frozen before final evaluation. Do not use this composite as the only result.

## 11. Query-complexity and efficiency metrics

Correctness comes first. Later, in an approved Azure Data Explorer environment, measure:

- Data scanned.
- Rows processed.
- Query duration.
- Peak or billed resource metrics available from the service.
- Intermediate series cardinality.
- Join count and type.
- Query text length and operator count.

Do not use the Kusto emulator for performance benchmarking.

Static proxy metrics may be recorded during the pilot:

- Presence of an early time filter.
- Number of joins.
- Grouping cardinality estimate.
- Unbounded wildcard or scan pattern.
- Materialization use.

These are diagnostics, not substitutes for production performance.

## 12. Explanation and evidence metrics

Evaluate separately from query behavior:

- Correct diagnosis.
- Correct applicability statement.
- Correct non-applicability statement.
- Evidence references correspond to supplied evidence.
- No unsupported claims.

An excellent explanation cannot rescue a behaviorally incorrect query.

## 13. Paired comparison design

Every method should process the same episode set with fixed model and generation budgets.

Use:

- Paired bootstrap intervals for metric differences.
- McNemar’s test for binary correction and spillover outcomes.
- Mixed-effects models where repeated scenario families and seeds require them.
- Holm correction for multiple comparisons against a shared baseline.

Report per-seed results and aggregate uncertainty.

## 14. Edge cases for metric tests

Unit tests must cover:

- No predictions and no labels.
- No predictions with labels.
- Predictions with no labels.
- Exact interval match.
- Partial overlap below and above threshold.
- One prediction matching multiple labels.
- Multiple predictions matching one label.
- Cross-device temporal overlap.
- Prediction before anomaly.
- Prediction continuing after recovery.
- Post-cutoff data changes but the causal result must remain unchanged.
- Invalid query.
- Empty result from a valid query.

## 15. Required result record

Each evaluated output should produce a machine-readable record:

```json
{
  "experiment_id": "exp-...",
  "episode_id": "episode-...",
  "method": "contextual_preference",
  "model_id": "...",
  "training_seed": 1,
  "generation_seed": 11,
  "query_valid": true,
  "execution_valid": true,
  "output_schema_valid": true,
  "correction_success": true,
  "spillover_event": false,
  "interval_precision": 1.0,
  "interval_recall": 1.0,
  "detection_delay_seconds": 30,
  "false_alerts_per_device_day": 0.2,
  "abstained": false,
  "artifact_paths": {},
  "evaluator_version": "eval-0.1"
}
```

## 16. Main report tables

### Table A — Validity

```text
Method | Output valid | KQL executes | Output schema valid
```

### Table B — Applicable cases

```text
Method | Correction success | Interval recall | False alerts/device-day | Detection delay
```

### Table C — Preservation

```text
Method | Spillover Harm | Preservation rate | Unsafe exception rate
```

### Table D — Transfer

```text
Method | Transfer success | Device holdout | Scenario holdout | Compositional holdout
```

### Table E — Cost

```text
Method | Training examples | Expert episodes | Training cost | Inference candidates
```

## 17. Failure review

Sample and manually review failures from each category:

- Invalid KQL.
- Wrong table or field.
- Wrong time bin.
- Wrong grouping.
- Missing-as-zero.
- Unsafe exclusion.
- Empty-result repair.
- Overgeneralized threshold.
- Failure to abstain.
- Correct behavior with incorrect explanation.
- Incorrect behavior with persuasive explanation.

Reviewers should be blinded to method when practical.

## 18. Non-training baseline records

Frozen, prompt-only, and RAG candidates pass through one native candidate
evaluator. It records static validity, execution disposition, backend request
identity or normalized error, explicit UTC causal bounds, and the fixed timeout
without returning result rows to the model or retriever. Raw provider output
and the complete retrieval disposition must be immutable before parsing or
native execution. Parse and execution failures remain in final manifests and
receive no behavioral credit under the validity policy above.

The RAG index and ranking procedure cannot inspect native outputs, hidden
interval labels, or final-test metrics. Retrieval similarity scores are
provenance only and must not be reported as anomaly-detection or performance
metrics.
