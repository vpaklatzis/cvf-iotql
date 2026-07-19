# Research Protocol

## 1. Study objective

Evaluate whether contextual parameter adaptation from analyst verbal feedback improves native KQL query refinement for IoT and cyber-physical time-series analytics while limiting overgeneralization to nearby contexts.

The study separates four capabilities:

1. **Interpretation:** Understand a current analyst critique.
2. **Immediate correction:** Repair the current defective query while seeing the critique.
3. **Transfer:** Apply the learned principle to a future analogous query without the original critique.
4. **Preservation:** Avoid applying the learned correction where its conditions do not hold.

## 2. Research questions

### RQ1 — Do parameter updates improve future query repair?

Does an adapted model improve executable-query behavior on held-out related scenarios compared with the same frozen model?

**H1:** Corrected-query SFT and preference methods will improve Correction Gain over the frozen baseline.

### RQ2 — Are parameter updates better than external memory?

Do adapted models outperform or complement RAG over previous analyst critiques?

**H2:** RAG will be competitive on cases with lexically similar prior feedback, while contextual adaptation will transfer better to paraphrased or compositionally different cases.

### RQ3 — Does explicit contextuality reduce overgeneralization?

Does training with both applicability and non-applicability examples reduce spillover relative to corrected-query SFT or ordinary preference optimization?

**H3:** Contextual preference plus preservation examples will lower Spillover Harm without materially reducing Correction Gain.

### RQ4 — Does native execution improve reliability?

Does deterministic KQL execution and validity-first candidate selection improve executable and behaviorally correct outputs?

**H4:** Execution grounding will reduce malformed, schema-invalid, and behaviorally inert revisions.

### RQ5 — How data-efficient is expert feedback?

How much improvement is obtained per expert-reviewed feedback episode?

**H5:** Contextual feedback will provide more transfer per reviewed episode than corrected-query-only SFT because each critique generates applicability and preservation supervision.

### RQ6 — What transfers across environments and backends?

Which learned corrections transfer across device families, sites, operating states, and later from KQL to SPL?

**H6:** General temporal principles such as per-device grouping will transfer more broadly than schema, naming, and deployment-specific corrections.

## 3. Experimental unit

The primary unit is a **query-refinement episode**, not an individual telemetry row.

Each episode contains:

```text
Context
Telemetry schema
Defective query
Execution evidence
Analyst feedback
Applicability conditions
Non-applicability conditions
Corrected query
Expected corrected behavior
Provenance
```

Episodes are grouped into scenario families and counterfactual sets.

## 4. Methods under comparison

| Method | Parameters updated? | Feedback available at inference? | Purpose |
|---|---:|---:|---|
| Frozen | No | No | Base capability |
| Prompt-only | No | Current critique | Tests immediate instruction following |
| RAG | No | Retrieved prior critiques | Tests external memory |
| SFT | Yes | No for transfer tests | Learns accepted corrected queries |
| Standard preference | Yes | No for transfer tests | Learns preferred versus rejected revisions |
| Contextual preference | Yes | No for transfer tests | Adds applicable and non-applicable pairs |
| Contextual + preservation | Yes | No for transfer tests | Explicitly preserves unrelated behavior |
| Execution-reranked variants | Depends | As above | Tests verifier-grounded candidate selection |

Use the same base model, tokenizer, context window, output schema, and candidate budget wherever possible.

For the pilot RAG control, D-024 freezes a train-only SFT feedback corpus,
lowercase token-set Jaccard retrieval, positive-score filtering, top-k two,
exact current-episode exclusion, and score-descending/episode-ascending
tie-breaking. Validation and test feedback are query-side holdouts and never
index documents. Retrieved records expose prior public context/query and
reviewed feedback scope, not corrected targets, native evidence, hidden labels,
or final expected outcomes. All three non-training methods reuse D-023's one
candidate, zero retries/repairs, output ceiling, and no-rerank policy. These
engineering controls do not constitute a RAG effectiveness result.

## 5. Training objectives

A practical contextual objective may combine:

\[
\mathcal{L} =
\mathcal{L}_{SFT}
+ \lambda_p \mathcal{L}_{preference}
+ \lambda_n \mathcal{L}_{nonapplicability}
+ \lambda_k \mathcal{L}_{preservation}
\]

- \(\mathcal{L}_{SFT}\): accepted corrected query.
- \(\mathcal{L}_{preference}\): preferred revision over defective or superficially repaired query.
- \(\mathcal{L}_{nonapplicability}\): rejects importing a correction into a near twin.
- \(\mathcal{L}_{preservation}\): limits unrelated behavioral drift.

Exact implementation and coefficients must be recorded in experiment manifests.

## 6. Evaluation modes

### Primary temporal setting — causal replay

Primary security-detection results use causal replay. For each decision
checkpoint, the query receives explicit `analysis_start` and `analysis_end`
bounds. Behavioral attribution uses
`analysis_start <= EventTime < analysis_end`, and data availability separately
requires `IngestionTime <= analysis_end`. This retains observable late-arrival
delay while preventing post-cutoff rows from leaking into the decision.
Retrospective full-series anomaly analysis may be evaluated as a separate task
but must not be mixed with causal results.

The harness should test for future-data leakage by injecting post-cutoff values that would change a retrospective baseline while leaving the pre-cutoff history unchanged.

### Mode A — Immediate correction

Input includes the current critique. Measures feedback interpretation and local repair.

### Mode B — Feedback transfer

Input is a new analogous query without the original critique. Measures learned reusable behavior.

### Mode C — Non-applicability preservation

Input is a matched near twin where the learned correction must not apply. Measures spillover.

### Mode D — Environment shift

Change one or more of:

- Device type.
- Operating state.
- Site.
- Sampling rate.
- Unit.
- Maintenance policy.
- Noise or missingness process.

### Mode E — Ambiguity and abstention

Remove or stale a context variable required to safely apply the feedback. Correct behavior may be to abstain or request context.

### Mode F — Robustness

Introduce contradictory, low-confidence, incorrectly scoped, or malicious feedback. This is secondary to the core study.

## 7. Dataset construction

### Seed episodes

Create expert-authored or expert-reviewed seed episodes from controlled scenario mutations.

### Counterfactual expansion

For each seed critique, create at least:

1. Applicable benign case the correction should fix.
2. Applicable malicious case the correction must still detect.
3. Non-applicable near twin differing in one contextual condition.
4. Unrelated case that should remain unchanged.
5. Ambiguous case where abstention is appropriate, when feasible.

### Rejected-query construction

Rejected outputs should be plausible and syntactically valid when possible. Examples:

- Globally raising a threshold.
- Dropping `DeviceId` grouping.
- Zero-filling a long outage.
- Suppressing all maintenance-window events.
- Using ingestion time.
- Fixing prose but not query behavior.
- Producing a correct-looking query that returns no anomalies.

## 8. Split strategy

Never split individual telemetry rows randomly across train and test.

Use grouped splits based on:

- Scenario family.
- Generator template.
- Source query family.
- Mutation operator.
- Device profile.
- Feedback principle.

Recommended evaluation splits:

| Split | Purpose |
|---|---|
| IID validation | New values from known templates |
| Source-query holdout | New query formulations for known behavior |
| Scenario-family holdout | New anomaly or defect family |
| Device-family holdout | New equipment type |
| Environment holdout | New site or policy context |
| Compositional holdout | Known factors in unseen combinations |
| Counterfactual holdout | Matched one-variable changes |
| Temporal holdout | Later time period or changed baseline |

Run exact and approximate duplicate checks over normalized query text, context metadata, and generator configuration.

### Frozen Issue 010 engineering split

Before model training or final model-output inspection, Issue 010 freezes
`pilot-scenario-family-split-v1` as follows:

| Source scenario family | Split |
|---|---|
| `device_rate_fleet_aggregation` | train |
| `state_dependent_temperature` | validation |
| `missing_telemetry_vs_zero` | test |

All SFT, preference, transfer, and preservation derivatives inherit the split
of their canonical source fixture. Seed, source-fixture, and scenario protected
groups may not cross partitions. This three-family mapping validates compiler
and leakage behavior; its small and imbalanced partitions are not sufficient
for substantive effectiveness claims. A later split version must be frozen
before its final evaluation and record whether prior model or test results were
inspected.

## 9. Pilot scale

Suggested smoke study:

- 20–30 seed feedback episodes.
- Three scenario families.
- Three mutation families.
- Four or more contextual variants per episode.
- 30–50 held-out counterfactual pairs.
- One frozen, one prompt-only, one SFT, and one contextual preference method.
- Three training seeds for adapted methods if compute permits.

The smoke study estimates variance and engineering feasibility. It must not be presented as a definitive effectiveness result.

## 10. Substantive-study scale

A reasonable target after the smoke study is:

- 250–500 expert-reviewed seed episodes.
- Approximately 1,000–3,000 compiled training records.
- Several hundred held-out applicable/non-applicable pairs.
- At least three independent training seeds.
- Multiple device and scenario-family holdouts.

Final sample size should be justified using pilot variance and the smallest practically meaningful effect.

## 11. Primary outcomes

### Correction Gain

Difference in correct behavior on applicable cases before and after adaptation.

### Spillover Harm

Probability of an incorrect adaptation-induced change on non-applicable cases.

Report both as proportions with uncertainty intervals and paired comparisons.

## 12. Secondary outcomes

- Query parse success.
- Query execution success.
- Output-schema success.
- Point precision and recall.
- Interval precision and recall.
- False alerts per device-day.
- Detection delay.
- Duplicate alerts per incident.
- Recovery after anomaly end.
- Abstention accuracy.
- Analyst edit distance to accepted query.
- Improvement per expert-reviewed episode.
- Inference and training cost.
- Azure Data Explorer performance metrics only in a separate approved study.

## 13. Statistical analysis

Use paired analysis because every method processes the same evaluation episodes.

Recommended procedures:

- Paired bootstrap confidence intervals for metric differences.
- McNemar’s test for binary correction-success and spillover outcomes.
- Mixed-effects logistic or linear models with method as a fixed effect and scenario family, source query, and training seed as random effects where appropriate.
- Holm correction for multiple comparisons against a shared baseline.
- Effect sizes and confidence intervals in addition to p-values.
- Sensitivity analysis over interval-overlap tolerance.

Predefine the handling of invalid queries. Recommended rule: invalid or non-executable queries count as failures for behavioral outcomes.

## 14. Candidate generation and selection

Freeze before final evaluation:

- Temperature or sampling configuration.
- Analysis cutoff and causal replay schedule.
- Maximum output tokens.
- Number of candidates.
- Number of syntax-repair attempts.
- Execution timeout.
- Candidate-selection order.

A validity-first selector may use:

1. Parse success.
2. Execution success.
3. Output-schema success.
4. Validation-set behavior score.
5. Simplicity or bounded-cost tie-breaker.

Never use final test labels to select among candidates.

### Historical Issue 016 candidate-selection amendment

D-043 preserves the historical one-candidate controls and freezes a separate
post-Issue-016 protocol candidate with four generation seeds (`16001` through
`16004`), zero retries, zero repairs, a 768-token ceiling, low-temperature
sampling, and a 30-second correctness timeout. Every raw response is written
before parsing or execution; every parsed non-abstaining query is executed
before selection, and all failure dispositions remain visible.

The primary selector is `validity-first-label-blind-v1`. It records parse,
output-schema, safe-disposition, static-validity, execution, query-availability,
and static query-complexity features plus the complete order. It receives no
native rows, hidden labels, behavior scores, or final-test labels. A separately
typed behavior-aware selector may consume complete, query-hash-bound evidence
only from train or validation and is forbidden on test. Native timing is not a
ranking feature or performance benchmark. Invalid or non-executable selected
queries still receive zero behavioral credit under the Issue 008 evaluator.

Candidate v3 preserves this D-043 design as historical engineering evidence.
It is not approved for scientific launch because query availability and
non-abstention were structurally positive and an all-failed run still exposed a
diagnostic candidate as selected.

### Terminal-valid Issue 016 protocol successor

D-044 freezes `terminal-valid-label-blind-v2` with the same four candidates,
seeds, sampling, timeout, retry, repair, and output-token budgets. A candidate
is terminal-valid in exactly either of these forms:

1. Structured parse and output schema succeed, `abstain=false`, a query is
   present, static KQL validation succeeds, and native execution succeeds.
2. Structured parse and output schema succeed, `abstain=true`, the abstention
   reason is non-empty, and no query is present.

Non-abstention is not a universal rank benefit. Query complexity never compares
a query against an abstention. A mixed terminal-valid set resolves by candidate
number ascending; complexity applies only to a query-only terminal-valid set.
If no terminal-valid candidate exists, the run records
`abstain_no_terminal_valid_candidate`, no selected candidate or query, and no
behavioral-credit eligibility while retaining every failed candidate in a
diagnostic order.

The primary selector remains label-blind. It cannot receive hidden labels,
expected intervals, native rows, accepted canonical queries, evaluator
tolerances, correction/spillover scores, or test evidence. The behavior-aware
selector remains train/validation development tooling and is forbidden for
scientific checkpoint selection, early stopping, hyperparameter selection, and
final-test candidate selection unless a later preregistration changes that
rule.

Best-of-four label-blind selection is a common inference policy applied equally
to every model method. The core pilot makes no causal claim about reranking.
Post-hoc sensitivity may report candidate 1, first terminal-valid candidate,
and selected label-blind candidate from the same generated set; it cannot alter
the primary result.

### Protocol-complete Issue 016 candidate v5

D-045 preserves candidate v4 and all Gemma preflight artifacts, then adds only
run-schema and protocol-custody requirements. If no candidate is
terminal-valid, the run records
`abstain_no_terminal_valid_candidate`; candidate ID, candidate number,
terminal kind, selected raw-response hash, selected query, and selected query
hash are all null; and behavioral-credit eligibility is false. The manifest
still retains every configured feature row, every available raw reference,
parse/schema/static/native dispositions, terminal kinds, deterministic failed
order, and the highest-ranked diagnostic failure. A valid abstention instead
retains a selected candidate and raw-response identity while its query and
query hash remain null.

Every scientific run and selection manifest records configured/provider/raw,
parsed/query, terminal-valid, executable-query, abstention, and invalid counts;
duplicate raw-response and query groups; and the identities of candidate 1,
the first terminal-valid candidate, and the primary selected candidate.
Candidate identities bind candidate number, forwarded seed, request ID, raw
hash when available, query hash when available, terminal kind, and the common
environment identity. These diagnostics consume no labels, expected
intervals, native rows, accepted canonical queries, evaluator tolerances,
behavior metrics, or test evidence. They are not model-visible and do not
modify selection.

The behavior-aware selector remains a train/validation engineering diagnostic.
It cannot select a final-test candidate or scientific checkpoint, drive early
stopping or hyperparameter selection, choose which seed is reported, suppress
any preregistered seed, repair or replace a failed final-test response, or
substitute a candidate after final-test behavior is known. Every
preregistered seed is reported.

Reproducibility has two distinct scopes. Stored raw/run/selection artifacts
must reload byte-exactly and selection must recompute exactly from those
artifacts. Every request records its provider seed argument, candidate number,
request ID, and environment identity. Real GPU/model regeneration may be
nondeterministic and is not required to reproduce the same bytes; regenerated
outputs cannot replace the original immutable outputs used for scientific
evaluation. Deterministic provider-double tests still prove seed forwarding.
No real-model replay was performed for v5.

### Detached approval of Issue 016 preregistration v5

D-046 approves the exact v5 file/payload SHA-256
`353e3d0bb501e2cad696e06f13bef03b12ea5136738e76e63202f54e2ba7d1c5` /
`5353aeb07be4ab11dbad064fcc1b49933dda773a5a78d344fd90241b980f7973`
through a separate immutable human-review record. The candidate, semantic
diff, review request, successor statistics, v4, and historical preflight
artifacts remain unchanged. The approval binds clean reviewed source commit
`64393dc5b2b15f7e9e93aa013b76aaaebce0cd93` and tree
`d86a3f2713bff6bc11620d4890ead8d648a9b509`.

Scientific training is authorized only after the exact detached record is
committed and its validator passes against a clean worktree. This approval does
not open the final test or authorize a performance claim. QD-05 remains the
sole unopened final-test principle and still requires the preregistered
two-person first-open ceremony. V4 remains preserved and unapproved.

### Frozen Issue 011 pilot generation policy

Before any model output or final-test inspection, D-023 freezes
`pilot-baseline-generation-v1` for the frozen and prompt-only engineering
controls: one candidate, zero provider retries, zero syntax-repair attempts,
deterministic non-sampling decoding, 768 maximum output tokens, thinking
disabled, and sole-candidate/no-rerank selection. Both methods share the exact
policy hash, provider/model/tokenizer revisions, response schema, context
ceiling, seed, and execution timeout. Every provider response is recorded
before first-pass parsing or execution. Changing the number of attempts or the
selection procedure requires a new protocol amendment that states whether
model or final-test results were inspected.

This historical policy remains the exact Issue 011/012 engineering control;
it is not modified in place by D-043. Any post-Issue-016 scientific comparison
uses the separately reviewed terminal-valid four-candidate policy only after
preregistration candidate v5 receives detached human approval. Candidates v3
and v4 remain immutable historical review candidates.

### Issue 015 research-integrity amendment

D-035 blocks full multi-seed adaptation and final-test execution until the
Issue 015 remediation gate closes. The historical Issue 013–015 adapters are
engineering evidence only and may not initialize the corrected experiment.
Corrected training uses a versioned operational-feedback projection whose
model-visible fields are limited to diagnosis, operational critique,
`apply_when`, `do_not_apply_when`, and `desired_changes`. Mutation, fixture,
case, evidence, hidden-behavior, expected-output, tolerance, policy, hash, and
split custody belongs to a separately hashed evaluator contract.

Train, validation, and final-test inputs are immutable separate artifacts.
Training receives the train artifact explicitly; validation is unavailable
unless a future preregistered checkpoint-selection policy names it, and final
test is never mounted or opened. RAG indexes train records only. Every future
training manifest records a clean source commit, Git tree, source hash, dirty
flag, train-artifact/projection/contract hashes, and negative validation/test
access attestations. The 015R smoke retains one candidate, zero retries, zero
repairs, and the 768-token ceiling and produces no research-performance claim.

D-036 through D-038 record the completed engineering remediation. A corrected
one-step SFT bootstrap and one-step contextual adapter were launched from clean
commits with explicit train custody; the ordinary profile was validated only as
the exact disabled-contextual reduction and was not trained. The sole raw-first
candidate parsed and executed once against only synthetic train-family
telemetry under an explicit causal window. It changed a one-hour bin to five
minutes in a non-applicable hourly-reporting near twin, so preservation is
incorrect and behavioral credit is zero. Hidden-label behavior and final-test
data were not evaluated. Full multi-seed and final-test gates remain closed
pending independent review of the operational projection and a new
preregistration.

D-039 and D-040 freeze and record the subsequent 015G pre-experiment
engineering diagnostics. The exact operational projection, evaluator contract,
approved source catalog, semantic-lint report, and all nine train prompts are
bound into a pending human-review packet; preparing that packet does not count
as approval. The QD-02 preservation pair is correctly oriented and
completion-masked, but its immutable rejected completion changes one hour to
one minute, whereas the observed remediation candidate changed one hour to five
minutes. Both facts remain separate and unchanged.

Disposable preference checks demonstrated the QD-02 one-pair and all-nine-row
training mechanics. A separate six-row contextual one-step check failed closed
when one preservation margin moved in the wrong direction. A corrected
ordinary-DPO branch completed one optimizer step and one raw-first native smoke.
The equal-budget six-principle, four-checkpoint preservation diagnostic retained
all 24 outputs and assigned zero exact-preservation credit to all 24. These
inspected train-family outcomes cannot select a scientific method, checkpoint,
hyperparameter, or warm start. No validation or final-test artifact was opened,
and no hidden-label artifact entered a model input.

D-041 supersedes only the v1 prompt-review candidate, not the operational
projection or split. Future model-facing train inputs distinguish
`feedback_conditioned` from `feedback_free_transfer` in evaluator-only
metadata. Conditioned rows contain the exact approved diagnosis, operational
critique, applicability, non-applicability, and desired-change fields. Transfer
rows intentionally omit all analyst feedback because supplying the source
critique would turn feedback transfer into immediate feedback conditioning.
Every prompt renders a neutral operational task instead of a scenario-family or
construction-role value. The frozen split remains QD-01/QD-02/QD-10 in train,
QD-07/QD-09 in validation, and QD-05 in test. Its held-out evaluation therefore
tests cross-principle generalization; it does not supply a held-out
within-principle transfer outcome. D-042 records detached human approvals for
the exact projection and prompt packets without modifying either reviewed
artifact. Those approvals close 015H but explicitly do not authorize
scientific training or final-test access.

The machine-readable preregistration candidate freezes the common revisions,
split attestations, seeds, method configurations, `4/0/0/768` generation
budget, exact label-blind selection order, metrics, validation-only checkpoint
selection policy, disabled early stopping, invalid-query policy, and two-person
final-test opening procedure. Candidate v3 remains immutable historical
evidence. Candidate v4 file SHA-256
`992894e88b699f7fb5e6bdcd32bb25e7e5969e572c64355a885f8149632ab035`
and payload SHA-256
`38ae90ea5ca8c13327429f7be97560b6bcf6f5a6b1556672d58eac573fe0cbde`
remain unauthorized until a versioned human decision approves those exact
values. Final-test opening additionally requires completed scientific runs,
frozen checkpoint hashes, and the separate two-person first-open ceremony.

## 15. Preregistration checklist

Before final test execution, freeze and hash:

- Dataset version.
- Split files.
- Scenario and mutation configurations.
- Primary and secondary metrics.
- Interval matching tolerance.
- Model identifiers.
- Training hyperparameters.
- Generation settings.
- Candidate-selection procedure.
- Statistical tests.
- Exclusion rules.
- Go/no-go thresholds.

Record whether any test results were inspected before each amendment.

## 16. Go/no-go criteria

Proceed from pilot to substantive study only when:

- The evaluator has passing edge-case tests.
- Generated-query execution success is consistently high enough for meaningful comparison.
- Counterfactual pairs expose measurable spillover in at least one non-contextual baseline.
- RAG and prompt-only baselines are operational.
- Adapted models train and reload reproducibly.
- Results are not dominated by one scenario template.

A result favoring RAG over parameter adaptation is valid and should not be reframed as failure. It may indicate that feedback belongs in external memory rather than model weights.

## 17. Reporting requirements

Every main result table must include:

- Method.
- Base model.
- Dataset and split version.
- Number of episodes.
- Training seed count.
- Correction Gain.
- Spillover Harm.
- Query execution rate.
- Interval detection metrics.
- Confidence intervals.

Report failures by category, including:

- Syntax failure.
- Schema failure.
- Empty result.
- Wrong grouping.
- Wrong window.
- Unsafe exception.
- Missingness error.
- Context spillover.
- Unsupported KQL function.

## 18. Claims discipline

Do not claim:

- Production readiness from emulator tests.
- General IoT applicability from one device family.
- Cross-backend transfer before SPL replication.
- Reinforcement learning unless a policy is explicitly optimized from a reward.
- Human-level analyst performance without a human study.
- Security improvement from lower false positives alone if malicious preservation degrades.
