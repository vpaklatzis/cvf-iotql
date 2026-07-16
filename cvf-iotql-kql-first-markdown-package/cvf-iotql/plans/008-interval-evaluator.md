# Build the Validity-First Causal Evaluator

**Issue or milestone:** 008 — Interval evaluator  
**Status:** Completed  
**Owner:** Codex  
**Created:** 2026-07-17  
**Last updated:** 2026-07-17

## Purpose and user-visible outcome

Provide a typed, deterministic evaluator that turns one native KQL execution
attempt into a machine-readable validity and behavior record. Researchers will
be able to normalize point or interval results, compare predictions with
private half-open anomaly intervals, inspect individual matches and failure
categories, and compute Correction Gain and Spillover Harm from paired episode
records without reducing the result to one composite score.

The evaluator will execute primary detections through the existing causal
Kusto wrapper with explicit `analysis_start` and `analysis_end`. A native
integration test will add a query-visible post-cutoff perturbation, prove that
an unbounded retrospective control changes, and prove that the causal result
does not. Hidden labels remain in Python and are never ingested or joined by
candidate KQL.

## Background and repository context

`docs/EVALUATION_PLAN.md` defines a validity-first pipeline, causal replay as
the primary temporal mode, half-open intervals, device- and scenario-aware
matching, point and interval metrics, and paired contextual metrics. Decisions
D-005, D-006, D-008, D-009, D-012, and D-016 require private labels, native
execution, co-reporting Correction Gain and Spillover Harm, correctness-only
emulator use, explicit cutoffs, and reuse of the Issue 006 oracle.

Issues 002 and 006 expose `QueryBackend.execute(..., analysis_start,
analysis_end)`, seven canonical native KQL fixtures, exact result rows, and nine
private behavior cases. Issues 004–005 expose deterministic query-visible
telemetry and three `HiddenAnomalyInterval` records. Issue 007 intentionally
stopped at binary fixture classification; this issue replaces that local test
logic with a reusable evaluator while retaining the frozen Issue 006 oracle.

The evaluation plan intentionally leaves the primary overlap threshold and
one-to-one assignment detail to be frozen before final evaluation. This plan
selects those details before any Issue 008 metric output is observed. It does
not change a co-primary outcome, split, dataset rule, candidate procedure,
statistical test, or go/no-go threshold, so no protocol amendment is required.
The decision will be recorded in `DECISION_LOG.md`.

## Scope

- Add a strict, hashable evaluation policy loaded from a committed pilot TOML.
- Freeze same-scenario/same-device matching at IoU at least `0.5`, or label
  onset tolerance, with deterministic maximum-cardinality one-to-one matching.
- Treat all prediction, label, behavior, and observation windows as half-open.
- Normalize native interval rows and configured-width point rows into typed
  prediction intervals.
- Implement validity gates for output envelope, static KQL policy, native
  execution, result schema, explicit causal bounds, and post-cutoff audit.
- Implement exact-grid point precision, recall, F1, false-positive rate, and
  false alerts per device-day.
- Implement interval precision, recall, signed onset delta, separate detection
  delay and early-warning lead, duration error, recovery delay, duplicate
  alerts, false alerts per device-day, and missed-device count.
- Return undefined denominator metrics as JSON `null`, never as a fabricated
  perfect score.
- Classify missed anomalies, malicious-preservation failures, normal false
  alerts, duplicate alerts, invalidity, and causal leakage separately.
- Make invalid or non-executable attempts behaviorally ineligible and unable to
  record correction success.
- Compute paired Correction Gain, Spillover Harm, and preservation rate overall
  and by feedback principle from matching reference/adapted episode records.
- Serialize deterministic machine-readable evaluation and paired records with
  evaluator and policy provenance.
- Add Docker-independent edge-case unit tests and one marked native Kusto
  generate → ingest → execute → evaluate workflow.

## Non-goals

- A composite utility score, metric weights, confidence intervals, bootstrap,
  McNemar tests, mixed-effects models, or final-study reporting tables.
- Candidate generation, repair, selection, reranking, or use of final labels
  for selection.
- Output-envelope parsing for a model provider; Issue 008 models the gate but
  does not add provider or prompt code.
- RAG, SFT, DPO, adapters, training, SPL, or any model implementation.
- Retrospective results as primary outcomes or emulator performance metrics.
- Maintenance/QD-08 evaluation before Issue 022 supplies its private oracle.
- Cloud Kusto, credentials, private telemetry, live systems, or actuation.

## Research-integrity and safety analysis

- Hidden-label exposure: labels and behavior cases enter only Python evaluator
  calls after native execution. Record serialization may contain opaque label
  IDs but is never mounted into or queried by Kusto.
- Temporal leakage: primary attempts require explicit UTC bounds. The
  perturbation audit compares canonicalized causal results before and after
  adding post-cutoff visible rows and requires a changing retrospective control
  so an inert perturbation cannot pass.
- Invalidity: an invalid envelope, unsafe KQL, backend error, timeout, schema
  error, missing causal audit, or failed perturbation audit yields no interval
  or point metrics and `behavior_correct == false`.
- Matching leakage: matching uses only opaque scenario/device identity and
  private interval boundaries after execution. It is not available to
  candidate selection.
- Metric shopping: policy version, matching rule, threshold, point bin width,
  timeout, and policy hash are recorded. Sensitivity analyses require a
  separately identified policy and cannot replace the pilot primary record.
- Duplicate handling: one-to-one matching makes surplus eligible predictions
  false positives and reports them separately as duplicate alerts.
- Empty sets: undefined precision or recall is `null`; validity and contextual
  correctness remain explicit so empty results cannot acquire silent credit.
- Live-system risk: all tests use deterministic synthetic data and the
  loopback-only emulator.
- Claims discipline: test outcomes establish evaluator correctness for frozen
  fixtures, not model effectiveness, production security, or performance.

## Proposed design

`evaluation.policy` will strictly load `configs/evaluation/pilot.toml` and hash
its canonical resolved form. The policy will freeze causal mode, the matching
rule, minimum IoU, point bin width, execution timeout, and requirement for a
meaningful post-cutoff perturbation audit.

`evaluation.models` will define UTC half-open predictions, labels, behavior
cases, observation windows, validity state, metric records, contextual episode
identity, and canonical serialization helpers. Prediction and label IDs must
be unique within one evaluation. Scenario and device identities must match
before temporal eligibility is considered.

`evaluation.interval_metrics` will build eligible edges when IoU is at least
the policy threshold or prediction onset is within the label's frozen
before/after tolerance. A deterministic augmenting-path assignment will find a
maximum-cardinality one-to-one matching. Candidate ordering will prefer larger
IoU, smaller absolute onset delta, then stable IDs. Unmatched predictions that
were eligible for an already consumed label are both duplicate alerts and
false-positive predictions. One prediction can match at most one label and one
label can consume at most one prediction.

`evaluation.point_metrics` will score exact scenario/device/timestamp keys
against an explicit evaluation grid. Predictions and labels outside that grid
will fail loudly. False alerts per device-day will use the sum of explicit
half-open observation-window durations, not inferred wall-clock time.

`evaluation.validity` will normalize the required five-column interval schema
or a documented point schema. `evaluation.causal` will validate an envelope,
run static checks, execute with explicit bounds and timeout, normalize backend
errors, and compare before/after result hashes for the perturbation audit.

`evaluation.contextual_metrics` will classify private expected-alert and
expected-non-alert cases. Applicable correction success requires a fully valid
attempt and correct behavior for every intended, normal, and malicious
preservation case. Paired aggregation will include invalid adapted attempts as
failures. A spillover event requires a reference-correct non-applicable case,
an adapted incorrect case, and explicit evidence that the failure is
consistent with importing that feedback principle.

`evaluation.reporting` will write canonical JSON Lines. Records will expose
validity, point metrics, interval metrics, individual matches, contextual
failure categories, causal audit, provenance, and artifact paths as separate
fields. No aggregate composite score will be added.

## Implementation sequence

### Step 1 — Freeze policy and public records

Files:

- `configs/evaluation/pilot.toml`
- `src/cvf_iotql/evaluation/models.py`
- `src/cvf_iotql/evaluation/policy.py`
- `src/cvf_iotql/evaluation/reporting.py`
- `src/cvf_iotql/evaluation/__init__.py`
- `DECISION_LOG.md`

Behavior:

- Strictly load and hash the frozen pilot policy.
- Validate all UTC, half-open, identifier, seed, digest, and metric invariants.
- Serialize records deterministically without a composite score.

Tests:

- Valid load/hash, malformed configuration, interval validation, record JSON
  round trip, and undefined-metric serialization.

Exit condition:

- The pilot policy has one stable hash and invalid records cannot be created.

### Step 2 — Point and interval metrics

Files:

- `src/cvf_iotql/evaluation/point_metrics.py`
- `src/cvf_iotql/evaluation/interval_metrics.py`
- `tests/unit/test_point_metrics.py`
- `tests/unit/test_interval_metrics.py`

Behavior:

- Implement all frozen point and interval calculations and deterministic
  matching.
- Preserve separate raw counts, rates, per-match timing fields, and duplicates.

Tests:

- Empty sets, exact matches, half-open adjacency, partial overlap below/above
  threshold, duplicate predictions, one prediction/multiple labels,
  cross-device and cross-scenario overlap, early prediction, late recovery,
  and missed devices.

Exit condition:

- Every Section 14 metric edge case that does not require Kusto passes in unit
  tests with exact expected values.

### Step 3 — Validity, causal replay, and contextual paired metrics

Files:

- `src/cvf_iotql/evaluation/normalization.py`
- `src/cvf_iotql/evaluation/validity.py`
- `src/cvf_iotql/evaluation/causal.py`
- `src/cvf_iotql/evaluation/contextual_metrics.py`
- `tests/unit/test_evaluation_policy_and_records.py`
- `tests/unit/test_causal_replay.py`
- `tests/unit/test_contextual_metrics.py`

Behavior:

- Fail closed at every validity gate and deny behavioral credit.
- Require explicit bounds in primary causal mode.
- Audit a meaningful post-cutoff perturbation.
- Compute applicable correction and paired overall/per-principle contextual
  metrics without dropping invalid records.

Tests:

- Invalid envelope, unsafe query, native failure, timeout, malformed schema,
  empty valid result, unchanged/changed perturbations, successful/failed paired
  corrections, spillover, preservation, and empty denominators.

Exit condition:

- Invalid attempts cannot produce successful behavior and paired metrics match
  hand-calculated episode contributions.

### Step 4 — Native pilot evaluation

Files:

- `tests/kusto/test_evaluation_pipeline.py`
- `tests/fixtures/evaluation/issue-006-pilot-v1.json` (read-only oracle)

Behavior:

- Evaluate every canonical Issue 006 query against generated private labels
  and behavior cases under the frozen policy.
- Prove all known-good fixtures have the expected exact interval outcomes.
- Prove each defective fixture fails in its declared category.
- Ingest a synthetic post-cutoff rate perturbation, prove the retrospective
  control changes, and prove causal output and its hash remain unchanged.
- Write and parse machine-readable records in a temporary directory only.

Tests:

- One marked `integration`/`kusto` workflow that owns and cleans its database,
  generated data, private labels, perturbation file, container, and volume.

Exit condition:

- Native records agree with the Issue 006 oracle and the causal audit passes
  without exposing labels to Kusto.

### Step 5 — Documentation, validation, and closure

Files:

- `README.md`
- `plans/008-interval-evaluator.md`

Behavior:

- Document policy identity, null-denominator semantics, invalidity behavior,
  and remaining unsupported analysis.
- Record actual commands, native observations, cleanup, and risks.

Exit condition:

- All checks pass or failures are recorded; generated/emulator artifacts are
  absent before the plan is marked completed.

## Validation plan

```bash
make PYTHON=.venv/bin/python format
make PYTHON=.venv/bin/python format-check
make PYTHON=.venv/bin/python lint
make PYTHON=.venv/bin/python typecheck
make PYTHON=.venv/bin/python test
make PYTHON=.venv/bin/python validate-data
ACCEPT_KUSTO_EULA=Y .venv/bin/python -m pytest -m integration tests/kusto/test_evaluation_pipeline.py -vv
ACCEPT_KUSTO_EULA=Y make PYTHON=.venv/bin/python test-integration
.venv/bin/python -m pip check
git diff --check
```

Additional audits will verify that KQL and query-visible schemas contain no
label fields or private paths, every committed evaluation policy hash is
stable, JSON records contain no composite score field, and no generated data,
evaluation output, Kusto container, volume, or network remains after testing.

Expected observable outcomes:

- Unit tests require neither Docker nor Kusto and cover all required edge
  cases with exact values.
- Known-good pilot fixtures produce one matched interval, precision and recall
  of `1.0`, no duplicate, and no contextual failure for their family.
- Missing-state defective KQL fails with a normal false alert; fleet grouping
  and zero-coercion defects fail with missed-anomaly and malicious-preservation
  categories.
- Invalid/non-executable attempts contain explicit validity errors, no point or
  interval metric object, and no behavioral success.
- Paired synthetic records reproduce hand-computed Correction Gain, Spillover
  Harm, and preservation rate overall and per principle.
- The native post-cutoff perturbation changes the retrospective control but not
  the causally bounded result.

Baseline evidence before implementation:

- `make PYTHON=.venv/bin/python format-check` — exit 0; 66 files formatted.
- `make PYTHON=.venv/bin/python lint` — exit 0.
- `make PYTHON=.venv/bin/python typecheck` — exit 0; strict mypy passed 66
  files.
- `make PYTHON=.venv/bin/python test` — exit 0; 157 unit tests passed.
- The pre-existing unrelated Gemma strategy/reference/manifest edits remain
  unstaged and outside this plan.

## Progress

- [x] 2026-07-17: Read repository instructions, project brief, research and
  schema protocols, evaluation plan, engineering plan, decisions, backlog, and
  completed Issue 006/007 plans.
- [x] 2026-07-17: Audited the clean Issue 008 baseline and unrelated dirty
  Gemma files.
- [x] 2026-07-17: Created this ExecPlan before evaluator source changes.
- [x] 2026-07-17: Froze `pilot-evaluation-v1`, recorded D-018, and implemented
  typed validity, point, interval, contextual, audit, and result records.
- [x] 2026-07-17: Implemented deterministic one-to-one interval assignment,
  exact-grid point metrics, and all required empty/overlap/duplicate/device
  edge cases.
- [x] 2026-07-17: Implemented causal replay, normalized execution failures,
  meaningful post-cutoff perturbation auditing, and paired Correction Gain,
  Spillover Harm, and preservation calculations.
- [x] 2026-07-17: Added and passed the native seven-fixture pilot evaluation,
  including exact output checks, private behavior categories, and causal
  invariance with a changing retrospective control.
- [x] 2026-07-17: Ran final formatting, linting, typing, unit, data, dependency,
  native integration, diff, leakage, and cleanup checks; removed all empty
  integration artifact directories and confirmed no test container, volume, or
  network remained.

## Discoveries and surprises

- Issue 006's binary helper expands the whole label interval by tolerance.
  Section 6 of the evaluation plan instead defines the tolerance alternative
  in terms of prediction onset. Issue 008 will follow the evaluation plan and
  use label tolerances only around onset; IoU remains the independent overlap
  path.
- The backend already shadows `IoTTelemetry` with an `EventTime <=
  analysis_end` view. A meaningful perturbation audit still needs a
  retrospective control that changes, otherwise an inert perturbation could
  falsely appear to prove causality.
- Point false-positive rate requires an explicit negative opportunity grid;
  inferring true negatives from predictions and labels alone is impossible.
  The point API will therefore require that grid and explicit device windows.
- The first native evaluator run failed before metric evaluation because the
  perturbation helper looked for `message_rate`; the committed generator uses
  `messages_per_minute`. The disposable database and container were cleaned,
  the helper was corrected, and both the focused and full native suites then
  passed.
- The state-agnostic temperature fixture returns a long interval whose overlap
  with the private anomaly was sufficient for Issue 006's binary any-overlap
  oracle but has IoU `4/14`, below the frozen `0.5` primary threshold. Issue 008
  therefore correctly records two native false positives, zero interval
  recall, and separate false-alert, missed-anomaly, and malicious-preservation
  failures. This does not alter the committed native expected rows.
- A final semantic audit found that contextual cases initially recomputed
  eligibility independently of one-to-one assignment. One broad prediction
  could therefore appear to satisfy two private labels even though interval
  recall credited only one. Contextual classification now consumes the actual
  frozen assignments, validates their IDs, and has a regression test.
- Incremental format and lint checks caught formatting and import-order changes
  after record and regression-test additions. They were corrected before the
  final validation run.

## Decision log

- 2026-07-17: Freeze the pilot primary matcher at same scenario and device,
  IoU at least `0.5` or onset within the private label tolerance, followed by
  deterministic maximum-cardinality one-to-one assignment. Duplicate eligible
  predictions remain false positives and are reported separately.
- 2026-07-17: Use JSON `null` for mathematically undefined rates. Do not turn
  empty/empty into perfect precision or recall; contextual correctness and
  validity are reported independently.
- 2026-07-17: Define point FPR over an explicit opportunity grid and false
  alerts/device-day over explicit half-open observation windows.
- 2026-07-17: Treat this as a protocol completion rather than an amendment.
  The evaluation plan requires one frozen rule but did not select it, and no
  Issue 008 metric output or final-test result has been inspected.

## Outcomes and retrospective

Issue 008 delivered a typed `cvf_iotql.evaluation` package covering strict
policy loading, validity gates, point and interval normalization, deterministic
half-open matching, contextual behavior, causal replay/auditing, paired
metrics, and deterministic JSON Lines records. The committed policy hash is
`ca798f2ef5c63e852c95dff438c5a63bf96f366cf3ed9cfe935e52b4cdc35970`.
No dependency, model code, credential, generated dataset, experimental result,
or composite score was added.

Measured native behavior remained separated from private interpretation:

- All seven canonical queries returned exactly the precommitted Issue 006
  native rows. The four known-good fixtures each returned one expected row;
  the temperature defect returned two rows, while the fleet-grouping and
  missing-as-zero defects returned none.
- Each known-good record had interval precision and recall `1.0`, no duplicate,
  and no contextual failure under the frozen evaluator.
- The state-context defect had recall `0.0` and the categories `false_alert`,
  `missed_anomaly`, and `malicious_preservation_failure`. The grouping and
  missingness defects each had recall `0.0` and the latter two categories.
- Three strictly post-cutoff query-visible rate rows changed the retrospective
  control hash while leaving the bounded causal output hash unchanged. Hidden
  label IDs were checked absent from the perturbation payload and labels were
  never ingested.
- Hand-calculated paired unit records produced Correction Gain `0.5`, Spillover
  Harm `0.5`, and preservation rate `0.5`; empty paired denominators remained
  `null`.

Validation evidence:

- `make PYTHON=.venv/bin/python format-check` — passed; 81 files formatted.
- `make PYTHON=.venv/bin/python lint` — passed.
- `make PYTHON=.venv/bin/python typecheck` — passed; strict mypy checked 81
  source files.
- `make PYTHON=.venv/bin/python test` — passed; 214 Docker-independent unit
  tests.
- `ACCEPT_KUSTO_EULA=Y .venv/bin/python -m pytest -m integration
  tests/kusto/test_evaluation_pipeline.py -vv` — passed; one focused native
  evaluator workflow.
- `ACCEPT_KUSTO_EULA=Y make PYTHON=.venv/bin/python test-integration` — passed;
  all five native workflows.
- `make PYTHON=.venv/bin/python validate-data` — passed with 368 visible rows,
  three private labels, telemetry SHA-256
  `b8f95858a3c5425ff06f3f68dbdc991628f7fa135663bae8a436481c1c0f67b8`,
  and label SHA-256
  `a5f30854958f1dca0dc132c68abad569078335888487c15f2c00ce44e6b20aa9`.
- `.venv/bin/python -m pip check` and `git diff --check` — passed.
- Post-run Docker and artifact audits found no CVF-IoTQL container, volume, or
  network and only the committed `.gitkeep` files under generated/label roots.

Remaining limitations are deliberate: no abstention evaluator, transfer
aggregate, confidence intervals or statistical tests, weighted utility,
production performance measurement, maintenance/QD-08 oracle, cloud Kusto,
model provider, candidate selection, or training implementation is included.
Retrospective execution exists only as the perturbation control and is not
reported as a primary outcome.
