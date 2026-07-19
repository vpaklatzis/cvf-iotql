# CVF-IoTQL Backlog

This backlog is ordered by scientific dependency, not by apparent implementation convenience. Do not begin model adaptation before the native query executor, scenario oracle, hidden labels, and mutation engine are reliable.

## Milestone map

| Milestone | Objective | Gate |
|---|---|---|
| M0 | Freeze protocol and core schemas | Primary questions, scenarios, metrics, and label boundaries approved |
| M1 | Build Kusto execution harness | Handwritten KQL executes against known telemetry with exact expected output |
| M2 | Build deterministic scenario oracle | Fixed seed produces identical telemetry and hidden-label hashes |
| M3 | Build scoped controlled KQL mutation engine | Every oracle-supported pilot mutation has a known diagnosis and near twin; unsupported planned codes are explicitly deferred |
| M4 | Establish non-training baselines | Frozen, prompt-only, and RAG use the same evaluator and budgets |
| M5 | Implement parameter adaptation | SFT and preference adapters train and reload reproducibly |
| M6 | Run KQL core study | Applicable, transfer, and preservation experiments complete under frozen protocol |
| M7 | Robustness and governance | Poisoning, ambiguity, temporal shift, and privacy checks complete |
| M8 | SPL replication | Equivalent SPL benchmark tests cross-backend transfer |
| M9 | Artifact release | Clean reproduction, cards, manifests, and final reports complete |

## Issue backlog

### 000 — Protocol freeze

**Priority:** P0  
**Depends on:** none

Deliverables:

- Finalize initial telemetry schema.
- Freeze three pilot scenario families.
- Freeze co-primary metrics.
- Define pilot split strategy.
- Record emulator constraints.
- Assign decision owners.

Acceptance criteria:

- `PROJECT_BRIEF.md` and research protocol contain no unresolved primary-outcome ambiguity.
- All initial decisions are reflected in `DECISION_LOG.md`.

### 001 — Repository bootstrap

**Priority:** P0  
**Depends on:** 000

Deliverables:

- Typed Python `src/` layout.
- Test directories.
- Makefile targets.
- Formatting, linting, typing, and test configuration.
- Minimal CLI reporting package version and configuration validity.

Acceptance criteria:

- Clean checkout runs format, lint, type, and unit checks.
- No external service is required for unit tests.

### 002 — Kusto emulator harness

**Priority:** P0  
**Depends on:** 001

Deliverables:

- Local container startup documentation.
- Backend interface.
- Management-command and query execution.
- Database/table initialization.
- Data ingestion from generated local files.
- Clean-container smoke test.

Acceptance criteria:

- A known KQL query returns exact expected records.
- Connection failures and unsupported commands produce explicit errors.
- No timing result is labeled as a benchmark.

### 003 — Domain schemas

**Priority:** P0  
**Depends on:** 000, 001

Deliverables:

- Telemetry event model.
- Device-context model.
- Operating-state interval model.
- Hidden anomaly interval model.
- Feedback episode model.
- Query artifact and execution-result models.
- Experiment manifest model.

Acceptance criteria:

- Valid fixtures round-trip through JSON.
- Invalid timestamps, units, applicability records, and label exposure fail clearly.

### 004 — Deterministic telemetry generator

**Priority:** P0  
**Depends on:** 003

Deliverables:

- Device profiles.
- Operating-state schedules.
- Periodic and trend components.
- Noise model.
- Sampling jitter.
- Event and ingestion timestamps.

Acceptance criteria:

- Same seed and configuration produce identical content hashes.
- Generated normal data obeys documented invariants.

### 005 — Anomaly injection and hidden labels

**Priority:** P0  
**Depends on:** 004

Deliverables:

- Point, interval, drift, rate, outage, and state-inconsistency injections.
- Hidden anomaly store.
- Point-to-interval conversion utilities.
- Leakage audit.

Acceptance criteria:

- Hidden labels are not present in query-visible tables or prompts.
- Every injected anomaly can be traced to a generator configuration and seed.

### 006 — Handwritten KQL fixtures

**Priority:** P0  
**Depends on:** 002, 005

Deliverables:

- Known-good query for each pilot scenario.
- Known-defective query for each pilot scenario.
- Expected output fixtures.

Acceptance criteria:

- Good queries detect intended intervals under frozen tolerances.
- Defective queries exhibit the intended failure.

Implementation record: `plans/006-handwritten-kql-fixtures.md`. Canonical
query sources and exact native expectations are versioned and hash-pinned; the
expected-output fixture remains outside the query-visible Kusto mount.

### 007 — KQL mutation engine

**Priority:** P0  
**Depends on:** 006

Deliverables:

- Wrong grouping.
- Wrong time bin.
- Missing-as-zero.
- Missing operating-state context.
- Global threshold.
- Ingestion-time substitution.
- Unsafe maintenance exclusion — explicitly deferred to issue 022 by D-017
  because no maintenance-positive oracle exists in the three pilot families.

Acceptance criteria:

- Every mutation is deterministic.
- Every mutation has an expected diagnosis.
- Every mutation has applicable and non-applicable near twins.

Scope note: issue 007 covers six oracle-supported pilot operators, not the
complete planned mutation taxonomy. QD-08 is explicitly deferred through the
human-approved D-017 decision and remains an unmet broader M3 item until issue
022 is completed; source-only or behaviorally inert implementation is not
acceptable evidence.

### 008 — Interval evaluator

**Priority:** P0  
**Depends on:** 005, 006

Deliverables:

- Query-validity gates.
- Point metrics.
- Interval precision and recall.
- Detection delay.
- False alerts per device-day.
- Recovery and duplicate-alert metrics.
- Causal replay and post-cutoff leakage audit.
- Correction Gain and Spillover Harm.

Acceptance criteria:

- Metric tests cover edge cases such as partial overlap, duplicate alerts, empty predictions, and post-cutoff perturbations.
- Invalid queries receive no behavioral credit.

Implementation record: `plans/008-interval-evaluator.md`. The frozen policy,
typed point/interval records, causal perturbation audit, native pilot proof,
and paired Correction Gain/Spillover Harm calculations are implemented without
model code or a composite-only result.

### 009 — Feedback annotation workflow

**Priority:** P1  
**Depends on:** 007, 008

Deliverables:

- Analyst annotation form or structured file format.
- Applicability and non-applicability fields.
- Evidence references.
- Confidence and provenance.
- Adjudication process.

Acceptance criteria:

- Every pilot episode passes annotation-quality checks.
- Ambiguous feedback can be marked for abstention rather than forced into a target.

Implementation record: `plans/009-feedback-annotation.md`. The strict policy,
typed correction/abstention records, deterministic provenance checks, private
content gate, independent reviews, adjudication, CLI, and seven pilot drafts
are implemented. The rejected v1 catalog is retained as immutable source
provenance. Its v2 review candidate adds hashed active contexts, a dedicated
QD-07 missing-state context, immutable native accepted/defective result
references for active, near-twin, and preservation roles, and the frozen
OperatingMode freshness policy. All seven v2 drafts pass the machine-quality
profile while preserving their original `llm_draft` provenance, `0.4`
confidence, and `needs_human_review` status.

Catalog coverage metadata records seven episodes across six oracle-supported
mutation families and explicitly defers QD-08 to issue 022 under
`adr-defer-qd-08-v1`. Analysts `analyst-vpaklatzis-01` and
`analyst-dkoutras-01` independently accepted all seven v2 episode versions in
append-only, hash-bound review-state snapshots at confidence `0.8`; the
immutable candidate and prior snapshot remain unchanged. D-011's two-review
gate now passes for all seven episodes without adjudication. Issue 009 is
complete and Issue 010 may consume the release-eligible annotations through
the fail-closed coverage resolver. Review attestations do not rewrite draft
provenance or confidence, and QD-08 remains excluded.

### 010 — Feedback compiler

**Priority:** P1  
**Depends on:** 009

Deliverables:

- Corrected-query SFT records.
- Preference records.
- Preservation records.
- Transfer records.
- Hard rejected examples.

Acceptance criteria:

- Compiled records preserve episode provenance and split membership.
- A requested mutation code fails closed unless it has at least one
  release-eligible episode or appears in the catalog's explicit deferral list.
- Explicitly deferred mutation codes produce no feedback or training records
  and remain visible as deferred in compiler and milestone reports.
- Compiled records preserve semantic targets, evidence bindings, active and
  missing context, causal-time bounds, and immutable provenance.
- Prompt construction excludes hidden labels, final-test outcomes, private
  evaluator evidence, and deferred mutation content.
- Rejected queries are plausible and behaviorally wrong, not merely malformed.

Implementation record: `plans/010-feedback-compiler.md`. The compiler reads the
exact release-ready Issue 009 review state, resolves all requested mutation
codes fail closed, and emits strict SFT, preference, transfer, and preservation
JSONL plus a hash-bound manifest. The frozen scenario-family split, duplicate
and private-content audits, source-feedback links, behavioral rejected-query
checks, and local CLI are implemented without model or training code. The
current pilot contains 27 non-duplicate records: seven SFT, seven preference,
six feedback-free transfer, and seven preservation records. The two QD-07
seeds share one semantically identical transfer example, so the duplicate is
collapsed deterministically rather than counted twice. QD-08 remains visible
as deferred and emits no record.

### 011 — Frozen and prompt-only baselines

**Priority:** P1  
**Depends on:** 008, 009

Deliverables:

- Model-provider interface.
- Structured-output parser.
- Frozen baseline.
- Prompt-only current-feedback baseline.
- Equalized generation budgets.

Acceptance criteria:

- All outputs are recorded before execution.
- Retry and candidate counts are fixed in configuration.

Implementation record: `plans/011-frozen-prompt-baselines.md`. The repository
now exposes a backend-neutral provider protocol, strict five-field JSON parser,
paired frozen/prompt-only prompt construction from the seven release-ready SFT
seed prompts, immutable raw-output recording, normalized attempt/run records,
and an injected candidate-execution boundary. `pilot-baseline-generation-v1`
freezes one candidate, zero provider retries, zero syntax-repair attempts, and
single-candidate no-rerank selection for both methods. Unit tests use a
deterministic local provider double and prove raw persistence precedes parsing
and execution. At the Issue 011 boundary no concrete model adapter, model
invocation, Kusto baseline run, behavioral score, RAG, or training code was
included; Issue 012 adds RAG without changing those other boundaries.

### 012 — RAG baseline

**Priority:** P1  
**Depends on:** 009, 011

Deliverables:

- Feedback index.
- Retrieval policy.
- Provenance-aware prompt assembly.
- Leakage-safe indexing.

Acceptance criteria:

- Test critiques are never indexed for their own query.
- Retrieved examples and similarity scores are recorded.

Implementation record: `plans/012-rag-baseline.md`. D-024 freezes
`pilot-feedback-retrieval-v1`: release-ready train SFT feedback only,
lowercase token-set Jaccard scoring, positive scores, top-k two, exact current
episode exclusion, and deterministic score/episode tie-breaking. The current
index contains the three D-022 train episodes and rejects non-train or duplicate
documents. RAG prompts contain ranked prior context/query/feedback scope but no
current critique, compiled targets, native evidence, expected behavior, or
hidden labels.

`run_baseline_suite` runs frozen, prompt-only, and RAG through one provider,
generation policy, and optional causal native evaluator. Raw artifacts record
retrieval and evaluator context before parsing/execution; each outcome has an
immutable strict run manifest, including failed parses and executions. Unit
tests use deterministic provider/backend doubles and require no Docker, Kusto,
credentials, or external service. No model was invoked, no behavioral metric
was computed, and no baseline result is claimed.

### 013 — SFT adapter

**Priority:** P1  
**Depends on:** 010, 011

Deliverables:

- LoRA or QLoRA training pipeline.
- Seeded training configuration.
- Checkpoint loading.
- Tiny smoke training.

Acceptance criteria:

- Adapter training and reload are reproducible.
- Training manifests record dataset and base-model hashes.

Implementation record: `plans/013-sft-adapter.md`. D-025 freezes the pinned
Gemma 4 E4B development and 12B primary profiles, official templates,
thinking-disabled inference, completion-only NF4/double-quantized QLoRA, and
train-only D-022 data boundary. D-026 records the narrow PEFT compatibility
path required by the 12B `gemma4_unified` type; it reuses only PEFT's exact
Gemma 4 language-scoped q/v expression and still inspects every trainable name.

Both profiles completed real ten-step backward smokes on the local GPU and
produced identical adapter tree hashes on deterministic repeats. Immutable
manifests bind the exact base/processor revisions, template/vocabulary,
compiler records and projected training dataset, resolved configuration,
seed, trainable scope, optimizer steps, adapter hash, environment, and measured
peak memory. E4B adapter reload produced a strict envelope whose KQL executed
under explicit causal bounds in the loopback emulator. The 12B adapters reload
but their fixed smoke outputs remain Markdown-fenced and therefore visible
strict parse failures with no execution credit. These runs validate mechanics
only: the train partition has three records from one scenario family, no full
SFT or preference training was run, and no model-quality improvement or
performance benchmark is claimed.

Gate-closure follow-up: `plans/013-sft-gate-closure.md`, D-027, and D-028 record
the one post-observation, method-equal strict-JSON clarification and completed
train-family native development gate. The parser, expected outputs, candidate
count, retries, repair count, and selection policy remained unchanged. The sole
raw-first candidate passed strict parsing, the post-cutoff causal audit, exact
interval behavior, the normal case, and malicious preservation. The primary
12B adapter is frozen as `gemma4-12b-sft-engineering-start-v1` in
`configs/training/gemma4_12b_sft_frozen.toml` for Issue 014 engineering use.
It remains a ten-step, three-record, one-family smoke artifact and is not a
research result, generalization claim, or performance benchmark.

### 014 — Standard preference adapter

**Priority:** P1  
**Depends on:** 010, 013

Deliverables:

- Preferred/rejected training pipeline.
- Fixed reference-model policy.
- Training diagnostics.

Acceptance criteria:

- Standard preference method excludes explicit preservation examples, preserving a clean comparison.

Implementation record: `plans/014-standard-preference-adapter.md`. D-029
preregistered the ordinary-DPO smoke, while D-030 and D-031 preserve two
zero-optimizer-step infrastructure failures and the narrowly scoped mechanical
corrections selected before any Issue 014 model output existed. D-032 freezes
the completed v2 seed-14001 engineering gate.

Three strict seed profiles select only the three D-022 train preference pairs
(QD-01, QD-02, and QD-10), require active accepted/defective native-evidence
bindings, and reject preservation, transfer, validation, and test records. The
successful bounded smoke completed one optimizer step from the exact D-028 SFT
adapter, retained an unchanged exact-storage fixed reference, persisted and
reloaded record-bound reference log probabilities, passed the 2048-token
no-truncation audit, wrote diagnostics, and saved a reversible local adapter.
Its sole raw-first reload candidate passed strict parsing and static KQL
validation with one candidate, zero retries, and zero repairs; it was not
natively executed or behaviorally scored.

This closes Issue 014's mechanics and clean-comparison acceptance criterion,
not a full ordinary-DPO experiment. The available train data remain three
records from one scenario family. No multi-seed effectiveness, validation,
final-test, Correction Gain, Spillover Harm, generalization, production, or
performance result is claimed, and generated model artifacts remain ignored.

### 015 — Contextual preference and preservation adapter

**Priority:** P1  
**Depends on:** 014

Deliverables:

- Applicable and non-applicable training objective.
- Preservation examples.
- Versioned adapter artifacts.

Acceptance criteria:

- Near-twin unit tests demonstrate the intended data construction.
- The method can be disabled into the ordinary preference baseline by configuration.

Implementation record: `plans/015-contextual-preference-preservation-adapter.md`.
D-033 preregistered the exact code, three seed profiles, balanced train data,
objective, one-step attempt, and sole-candidate budget before Issue 015 model
output. D-034 freezes the completed seed-14001 engineering gate.

The enabled projection contains nine train-only pairs for QD-01, QD-02, and
QD-10: three applicable corrections, three feedback-free
malicious-preservation transfers, and three non-applicable near-twin
preservation pairs. Every row is bound to immutable role-specific native
evidence outside model-visible text. Non-applicable rows deliberately prefer
the original query and reject importing the active correction. Split, context,
prompt, provenance, evidence, orientation, and hidden-label audits fail
closed. Setting `contextual_enabled=false` returns the exact Issue 014
three-record dataset and semantic hash.

Three strict profiles configure seeds 14001, 14002, and 14003 with separate
method-and-seed checkpoint roots while preserving the same Gemma revision,
frozen SFT start, optimizer, reference policy, and generation budget as the
ordinary branch. The sole bounded smoke completed one optimizer step, retained
an unchanged fixed reference, round-tripped nine reference records, passed the
no-truncation audit, saved a reversible adapter, and wrote a source-hashed
manifest. Its sole raw-first non-applicable candidate reloaded through the
common provider and passed strict parsing plus static KQL validation. It was
not sent to Kusto or scored against hidden labels.

This closes Issue 015 mechanics, not the full contextual experiment. The data
remain nine pairs from three source episodes in one scenario family. No
multi-seed effectiveness, Correction Gain, Spillover Harm, preservation-rate,
generalization, production, or performance result is claimed; generated
model artifacts remain ignored.

Research-integrity amendment (D-035 through D-038, completed 015R engineering
gate): the completed Issue
015 run and every completed Issue 013–015 adapter are now classified as
historical engineering evidence only. They are ineligible for scientific
comparison and ineligible as warm-start checkpoints because the pre-remediation
builders exposed benchmark-specific evaluator wording and loaded the full
catalog/evidence before train-row selection. The audit found no exact hidden
label ID, anomaly boundary, native result row, or final-test row in framework
input. A corrected experiment must use the separately hashed operational
projection and evaluator contract, the immutable train-only artifact, a clean
source commit/tree, and a new run ID. Full multi-seed training and final-test
evaluation remain blocked until the operational projection receives independent
human approval and a new scientific protocol is preregistered. The corrected
smoke used new clean-source SFT and contextual run IDs, explicit train-only
custody, one optimizer step per stage, and one raw-first candidate. That
candidate parsed and executed natively on train-only synthetic telemetry, but
it changed the one-hour bin in a non-applicable hourly-reporting near twin. It
therefore receives no preservation or behavioral credit. No ordinary-DPO
optimizer run, full multi-seed run, validation selection, or final-test
evaluation was performed.

Pre-experiment gate amendment (015G, D-039 and D-040): a corrected ordinary-DPO
engineering branch subsequently completed exactly one optimizer step from the
same corrected common SFT source, retained an unchanged fixed reference,
saved/reloaded its adapter, and recorded one raw-first candidate before one
successful native execution. QD-02 one-pair and all-nine-row disposable
preference checks moved every measured chosen-minus-rejected margin in the
intended direction and reproduced them after reload. A separate strict
six-row contextual one-step check failed closed because one QD-01 preservation
margin decreased; that failure remains visible.

The equal-budget train-family preservation diagnostic recorded 24 candidates:
six non-applicable principles across the common SFT, ordinary-DPO,
contextual-DPO, and contextual-DPO-plus-preservation engineering checkpoints.
All received zero exact-preservation and behavioral credit. Some failed strict
parsing, some abstained when preservation was required, and some parsed or
executed but changed the source query. This is inspected engineering evidence,
not a method comparison or research result. Every Issue 013–015,
pre-remediation, remediation, and 015G checkpoint remains engineering-only,
scientific-comparison-ineligible, and warm-start-ineligible.

The scientific protocol is frozen in
`experiments/preregistration/pilot-scientific-protocol-candidate-v1.json`, but
scientific training remains unauthorized. The remaining gate is a versioned
human approval of the exact operational-projection packet, followed by the
protocol's preregistered authorization procedure. The final-test artifact has
not been opened.

Operational-prompt successor amendment (015H, D-041): the v1 combined packet
is preserved byte-for-byte and classified by a separate sidecar as a rejected
historical review candidate because it rendered construction-role-bearing
scenario-family names. The approved operational projection itself remains
unchanged. A schema-v2 train artifact now uses evaluator-only
`feedback_conditioned` and `feedback_free_transfer` contracts and renders a
neutral `operational_task` instead of any scenario-family identifier. The six
selected preference/preservation rows retain all exact approved operational
feedback fields. The three compiled-transfer rows intentionally retain no
analyst feedback; adding it would invalidate the feedback-free transfer
condition.

The frozen split remains unchanged: QD-01/QD-02/QD-10 are train principles,
QD-07/QD-09 are validation principles, and QD-05 is the test principle.
QD-05, QD-07, and QD-09 were not moved into train. Consequently the current
held-out pilot measures cross-principle generalization; within-principle
transfer appears as train supervision but has no held-out scientific outcome
under split v1. The successor projection-only review candidate and nine-prompt
rendering packet are immutable and approved through the detached records in
D-042. Their validators bind exact candidate/payload hashes, reviewer identity
and UTC timestamp, frozen coverage, and the approvals' explicit refusal to
authorize scientific training or final-test access. This closes 015H without
modifying the reviewed artifacts. No model training, validation selection,
final-test read, or adapter reclassification occurred.

### 016 — Candidate execution and reranking

**Priority:** P2  
**Depends on:** 011, 008

Deliverables:

- Multiple candidate execution.
- Validity-first reranking.
- Behavior-aware reranking using training/validation data only.

Acceptance criteria:

- Final test labels are never used to select a candidate.
- Reranking features and order are recorded.

Implementation record: `plans/016-candidate-execution-reranking.md`. D-043
adds a separate best-of-four policy and preserves the historical one-candidate
controls. Every raw response is persisted before parsing/execution, every
parsed non-abstaining candidate is sent through the existing native causal
evaluator, and every terminal failure remains in the run manifest. The primary
selector is label-blind and records a complete validity/execution/simplicity
feature row plus total order for all four candidates; it receives neither
native result rows nor behavior labels. An explicit engineering-only variant
accepts hashed train/validation behavior evidence and fails closed on test
runs, test evidence, incomplete evidence, duplicate evidence, or query-hash
mismatch.

The clean-database integration proof uses only committed synthetic telemetry:
one parse failure and one prohibited management query remain visible, two
read-only candidates execute, and the label-blind selector chooses the simpler
executable query. This is mechanics evidence, not a performance result.
Preregistration candidate v3 now freezes the four-candidate budget and selector
with `scientific_run_authorized=false`; its exact SHA-256 is
`cf43d4083b99717414c5b61bca0f7c76e17b5c406941aa42c126c54fa6ef009c`.
It remains byte-identical and unapproved, but D-044 supersedes it for future
protocol approval because v3 structurally preferred non-abstention and exposed
a diagnostic candidate as selected when all four candidates failed.

The successor implementation in
`plans/016-terminal-validity-preregistration-v4.md` treats both a successfully
executed query and a well-formed structured abstention as terminal-valid.
Mixed terminal-valid response forms resolve neutrally by candidate number;
query complexity is compared only when every terminal-valid candidate is a
query. If no candidate is terminal-valid, the run disposition is
`abstain_no_terminal_valid_candidate`, all selected-candidate/query fields are
null, behavioral-credit eligibility is false, and every failure remains in a
deterministic diagnostic order. The behavior-aware selector remains
development-only and cannot perform scientific checkpoint selection, early
stopping, hyperparameter selection, or final-test selection.

An actual engineering-only Gemma 4 12B preflight ran from clean commit
`06be01996db3eb369fd7832b4b8ac14a232666b1` using the approved first
feedback-conditioned train prompt, seeds 16001–16004, the frozen `4/0/0/768`
budget, and a query-visible rate-family-only Kusto fixture. All four responses
parsed and executed; they produced the same query hash, so candidate 1 was the
deterministic label-blind selection. No behavioral oracle, validation artifact,
final-test artifact, or hidden-label artifact was used. This is mechanics
evidence, not a research result.

Preregistration candidate v4 has file SHA-256
`992894e88b699f7fb5e6bdcd32bb25e7e5969e572c64355a885f8149632ab035`
and payload SHA-256
`38ae90ea5ca8c13327429f7be97560b6bcf6f5a6b1556672d58eac573fe0cbde`.
It freezes terminal validity, abstention-neutral selection, all-failed
run-level abstention, behavior-aware prohibitions, the actual Gemma stack,
common-inference-policy interpretation, same-set sensitivity reporting, and
the two-person final-test ceremony. Scientific training remains blocked until
a detached human approval records the exact current-candidate hashes. No v4
approval was recorded; v4 is now preserved as the immutable source for v5 and
will not itself open the final test.

The narrow protocol-completeness successor is recorded in
`plans/016-preregistration-v5-protocol-completion.md`. Candidate v5 preserves
v4 and the existing Gemma outputs byte-for-byte while making the complete
all-failed null contract machine-readable, including null candidate number,
terminal kind, raw-response hash, query text, and query hash. It requires all
candidate feature/raw/disposition rows, deterministic failed-candidate order,
and the highest-ranked diagnostic failure to remain available. A valid
abstention remains distinct: it has a selected candidate and immutable raw
response but no selected query.

Every future scientific run and selection manifest must carry first-class
candidate counts, duplicate raw/query groups, and candidate 1, first
terminal-valid, and primary-selection identities. These are label-blind custody
diagnostics only; they cannot enter prompts or ranking. The behavior-aware
development selector is additionally prohibited from choosing or suppressing
reported seeds, repairing/replacing a failed final-test response, or
substituting another candidate after final-test behavior is known. Every
preregistered seed must be reported.

The successor preflight-statistics attestation is derived only from the
preserved raw/run/selection artifacts. It confirms four distinct raw hashes and
one unique parsed-query hash without rerunning Gemma. V5 requires byte-exact
stored-artifact reload and exact selection recomputation, but does not claim
byte-identical GPU/model regeneration. Original outputs remain immutable and
are the only outputs eligible for later scientific evaluation.

D-046 records the detached human approval of the exact v5 candidate, complete
semantic diff, review request, and successor attestation without editing any of
them. The sidecar binds reviewer `analyst-vpaklatzis-01`, UTC timestamp, and
clean reviewed source commit/tree. Its validator opens the scientific-training
gate only when the exact sidecar is committed and the worktree is clean. This
closes Issue 016's protocol-review gate. Final-test access and performance
claims remain unauthorized; QD-05 stays unopened until the separate
two-person ceremony.

### 017 — KQL core study

**Priority:** P0 after M5  
**Depends on:** 011–015

Deliverables:

- Immediate correction experiment.
- Feedback-transfer experiment.
- Non-applicability preservation experiment.
- Scenario-family and device-family holdouts.
- Statistical analysis.

Acceptance criteria:

- Protocol is frozen before final test execution.
- At least three training seeds are reported for adapted methods.
- Correction and spillover results are both reported.

### 018 — Robustness suite

**Priority:** P2  
**Depends on:** 017

Deliverables:

- Incorrect feedback.
- Contradictory feedback.
- Low-confidence feedback.
- Poisoned exemptions.
- Missing context.
- Temporal and schema shift.

Acceptance criteria:

- Robustness results are separate from the primary benchmark.
- No unsafe feedback is silently accepted as ground truth.

### 019 — SPL execution harness

**Priority:** P2  
**Depends on:** 017 and explicit milestone approval

Deliverables:

- Containerized or authorized Splunk development environment.
- SPL execution interface.
- Equivalent telemetry mapping.
- Licensing and reproducibility documentation.

Acceptance criteria:

- The KQL protocol remains unchanged.
- SPL-specific semantics are tested natively.

### 020 — SPL replication and transfer study

**Priority:** P2  
**Depends on:** 019

Deliverables:

- SPL versions of core scenarios.
- Native SPL defect mutations.
- KQL-to-SPL feedback-transfer experiment.

Acceptance criteria:

- Results distinguish general temporal principles from backend-specific habits.

### 021 — Artifact release

**Priority:** P1  
**Depends on:** 017; optionally 020

Deliverables:

- Dataset card.
- Adapter card.
- Threat model.
- Reproduction instructions.
- Machine-readable reports.
- Final manifests and checksums.

Acceptance criteria:

- A third party can reproduce the pilot from a clean checkout using synthetic data.
- Claims in the paper or report are traceable to result files.

### 022 — Maintenance-window oracle and QD-08

**Priority:** P1
**Depends on:** 005, 006, 007, 009

Deliverables:

- Deterministic maintenance-positive query-visible telemetry.
- Benign behavior during an active approved-maintenance interval.
- Matched outside-window behavior after the approval is no longer active.
- Matched out-of-scope behavior for an asset or scope not covered by approval.
- Safety-critical malicious behavior during active maintenance.
- Hidden labels for all four maintenance-context cases.
- Canonical known-good and known-defective native KQL with exact outputs.
- QD-08 unsafe maintenance-exclusion mutation bound to the canonical fixture.
- Applicable and non-applicable near twins plus native hidden-interval tests.

Acceptance criteria:

- A scoped maintenance query avoids the approved normal interval and still
  detects the safety-critical malicious interval.
- Native tests classify benign approved-maintenance, outside-window,
  out-of-scope, and malicious-during-maintenance cases under frozen tolerances.
- QD-08 demonstrably suppresses the malicious preservation interval.
- Labels remain outside query-visible Kusto and arbitrary KQL remains
  unsupported.
- QD-08 feedback requires completed human annotation review after the native
  oracle passes; no QD-08 feedback or training record may be generated before
  both gates complete.
- Catalog coverage moves QD-08 from deferred to implemented only in the same
  reviewed change that adds its release-eligible episode and native evidence.

## Parallelization guidance

Do not parallelize foundational semantics before interfaces are frozen.

Safe parallel work after issues 002–003 stabilize:

- Telemetry generation and experiment-manifest infrastructure.
- Annotation tooling and report templates.
- Model-provider interface and documentation.

Unsafe early parallelization:

- Independent hidden-label and evaluator designs.
- Simultaneous KQL and SPL semantics.
- Model training before splits and mutation families are frozen.
