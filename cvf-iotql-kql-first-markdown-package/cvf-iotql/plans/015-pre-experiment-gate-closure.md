# Issue 015 Pre-experiment Gate Closure

**Issue or milestone:** 015G / pre-Issue-017 scientific gate  
**Status:** Engineering complete; scientific authorization pending human review
**Owner:** analyst-vpaklatzis-01 and Codex  
**Created:** 2026-07-18  
**Last updated:** 2026-07-18

## Purpose and user-visible outcome

Close the remaining engineering and protocol gates after the Issue 015
research-integrity remediation without running the full multi-seed study or
opening the protected final-test artifact. The repository will expose an exact
human-review packet for the operational projection, a machine-verifiable audit
of the failed QD-02 preservation pair, preference-gradient sanity diagnostics,
a corrected one-step ordinary-DPO smoke, an equal-budget six-principle
preservation diagnostic across four engineering checkpoints, and a frozen
scientific preregistration candidate.

Scientific training remains blocked until a human reviewer approves the exact
versioned operational-projection packet. Repository automation may prepare and
hash that packet and an approval template, but it may not invent or append the
human decision.

## Background and repository context

Commit `d4b47198414b6e7e626ae3f88a3bb4b80cc7f6d5` records the completed
015R remediation. D-035 through D-038 separate the operational projection from
the evaluator contract, isolate runtime training to
`data/model_inputs/pilot-operational-v1/train/artifact.json`, attest historical
source identity, and record the sole remediation candidate. That candidate
changed an explicitly required hourly bin to five minutes. It is retained as
an observed engineering preservation failure with zero behavioral credit; it
is not a remediation failure or a research result.

Relevant immutable inputs and controls include:

- `data/annotations/pilot-operational-feedback-v1.json`;
- `data/evaluator/pilot-feedback-evaluator-contract-v1.json`;
- the approved source catalog
  `data/annotations/pilot-feedback-review-state-v2-r2.json`;
- the explicit train artifact and its nine contextual framework rows;
- `pilot-baseline-generation-v1`: one candidate, zero retries, zero repairs,
  768 maximum output tokens, and no reranking;
- the corrected remediation SFT and contextual adapter artifacts, which remain
  engineering-only and warm-start-ineligible outside this diagnostic chain;
- the protected validation and final-test artifacts, which are not runtime
  inputs to this work.

## Scope

- Freeze and re-verify the byte identities of historical and remediation
  evidence without rerunning an existing run ID.
- Build an immutable review packet from the unchanged seven-record operational
  projection, approved source catalog, evaluator contract, existing semantic
  lint, and the exact nine train framework prompts.
- Build a QD-02 preservation-pair audit with source/query hashes, exact prompt,
  actual processor tokens, chosen/rejected completion masks, provenance, the
  preserved failed candidate, and a semantic query diff.
- Add general preference-margin measurement before optimization, after the
  first optimizer step, and after adapter checkpoint reload.
- Add disposable one-pair and all-nine-row engineering overfit diagnostics.
- Run a new one-step ordinary-DPO engineering smoke from the same corrected SFT
  source and verify one frozen-budget raw-first candidate through native Kusto.
- Define six train-family non-applicable diagnostic cases and evaluate the
  common corrected SFT, ordinary-DPO, contextual-DPO, and
  contextual-DPO-plus-preservation engineering checkpoints with identical
  generation budgets.
- Commit a machine-readable scientific preregistration candidate that freezes
  inputs, methods, seeds, budgets, metrics, selection, stopping, invalid-query
  treatment, and the final-test opening ceremony.
- Record actual failures and zero-credit outcomes without changing expected
  outputs or adding candidate-specific corrections.

## Non-goals

- No full multi-seed training, validation-driven model selection, scientific
  method comparison, final-test read, final-test execution, or final-test
  metric.
- No modification or reuse of an existing historical/remediation run ID.
- No overwrite of the operational projection, approved feedback catalog,
  evaluator contract, remediation manifests, adapters, raw outputs, native
  verification, hashes, or prior commit.
- No scientific warm start from any Issue 013–015 or 015R adapter. Existing
  corrected checkpoints may be loaded only as explicitly classified
  engineering inputs to the diagnostics in this plan.
- No hidden labels, native result rows, evaluator identifiers, or protected
  split labels in model prompts.
- No candidate-specific prompt rule, parser relaxation, retry, repair,
  expected-output revision, or performance benchmark.

## Research-integrity and safety analysis

- **Final-test custody:** Commands for this gate run under a protected-open
  audit. Training and generation receive only the train artifact. The frozen
  final-test hash is copied from already committed custody metadata; this task
  does not recompute it by opening the test artifact.
- **Validation custody:** Validation remains unmounted unless a later approved
  preregistration activates the frozen checkpoint-selection rule. It cannot
  enter gradients, retrieval, diagnostics, or generation here.
- **Hidden labels:** Model-visible packets and prompts are generated only from
  the operational projection and train-scoped public rows. Native engineering
  checks use synthetic query-visible telemetry; hidden-label artifacts are not
  mounted, written, ingested, or used for credit.
- **Evaluator leakage:** The review packet presents evaluator-only fields for
  humans in a separately typed section. Prompt snapshots are linted both by
  schema and semantic/protected-value checks, and the packet proves that none
  of those fields entered model text.
- **Observed failure preservation:** The five-minute QD-02 candidate and its
  zero-credit disposition remain immutable. Diagnostics may explain its pair
  orientation and learning signal but may not relabel it or tune specifically
  to that output.
- **Development selection:** Tiny-overfit and preservation diagnostics are
  engineering-only, disposable, scientific-comparison-ineligible, and
  warm-start-ineligible. Their outputs cannot select the scientific method,
  checkpoint, hyperparameters, or final-test procedure.
- **Equal budgets:** All four diagnostic methods use the same one-candidate,
  zero-retry, zero-repair, 768-token policy. Failed parsing or execution stays
  visible and receives no behavioral or preservation credit.
- **Defensive scope:** All native execution is against synthetic telemetry on
  the loopback Kusto emulator. No credential, cloud endpoint, live IoT system,
  actuation, or performance benchmarking is introduced.

## Proposed design

### Immutable review packet and approval boundary

Create a strict schema-v1 packet that binds the exact projection file and
record hashes, approved candidate/catalog hash, evaluator-contract hash, a
per-episode source-to-projection semantic diff, the complete allowlisted
model-visible fields, the complete evaluator-only fields, leakage-lint
findings, and all nine processor-rendered train prompts. The packet includes a
separate approval template containing the packet SHA-256 and required reviewer
attestations. Its status remains `pending_human_review` until an actual reviewer
approves that exact hash in a later immutable adjudication record.

### QD-02 pair audit

Resolve the exact non-applicable train record by its immutable record ID, not
by mutation text. Bind its split-record hash, framework-row hash, source
episode/projection hashes, exact provider-rendered prompt, source/chosen/
rejected KQL, normalized hashes, processor token IDs and decoded token pieces,
completion-only chosen/rejected masks, and train provenance. Compare it with
the existing immutable raw candidate and verification record. A typed audit
fails unless the hourly task is explicit, chosen preserves the hourly query,
  rejected-answer and generated-candidate changes are reported separately,
  orientation is not inverted, changed completion tokens carry loss, and no
  evaluator-only value appears in the prompt. The immutable training rejection
  is one minute while the generated candidate is five minutes, so the requested
  five-minute rejected-answer assertion is retained as a visible failure.

### Preference-gradient diagnostics

Measure the policy completion log probability for chosen and rejected answers
with the train adapter active and define margin as
`chosen_logp - rejected_logp`. Record margins before the first optimizer step,
after exactly one step, and after saving/reloading the train adapter. The
one-step sanity gate fails if the margin decreases beyond a frozen numerical
tolerance or if reload changes it beyond a frozen reload tolerance.

The one-pair and all-nine-row overfit diagnostics use the same general DPO
implementation and deterministic sequential sampling. They receive unique run
IDs and disposable output roots. Their manifests explicitly deny scientific
comparison and warm-start use. Any failure is preserved rather than tuned
away.

### Ordinary-DPO smoke and engineering preservation matrix

The ordinary smoke selects only the three applicable train preference pairs,
starts from the corrected SFT upstream, preserves a fixed reference, performs
one optimizer step, saves/reloads, records one raw output, and executes the
sole valid candidate once against train-family synthetic telemetry.

The preservation matrix defines one public non-applicable train-family case
for each supported principle: intentional fleet aggregation, explicit hourly
reporting, authoritative zero-event semantics, absent/stale operating state,
deliberately global homogeneous threshold, and ingestion-pipeline arrival
analysis. A common runner supplies each exact prompt to four engineering
checkpoints with the frozen budget and records raw, parse, static, native, and
preservation dispositions. The evaluator uses only public task semantics and
query equivalence/abstention; it does not read hidden intervals or award credit
for execution alone.

### Scientific preregistration candidate

Write a strict machine-readable protocol binding the model/tokenizer revisions,
approved-projection gate and candidate hash, evaluator contract, already
committed split hashes, fixed training/generation seeds, method-specific
configurations, generation budgets, primary/secondary metrics, validation-only
checkpoint-selection rule, early stopping, invalid-query policy, and a
two-person final-test opening procedure. Until the review packet receives
versioned human approval, the protocol is `preregistration_candidate` and
`scientific_run_authorized=false`.

## Implementation sequence

### Step 1 — Freeze history and implement review packet

Files:

- `src/cvf_iotql/training/gate_closure.py`
- `scripts/build_issue_015_gate_packet.py`
- `experiments/reviews/issue-015-operational-projection-review-packet-v1.json`
- tests for schema, hashing, exact prompts, and immutable input hashes

Exit condition:

- The exact unchanged projection is represented completely; packet generation
  is deterministic apart from no timestamps, and its approval state is
  explicitly pending.

### Step 2 — Implement the QD-02 orientation/mask audit

Files:

- gate-closure schema/builder modules
- a machine-readable QD-02 audit snapshot
- focused unit and processor-backed integrity tests

Exit condition:

- All six requested pair assertions pass against the exact row and actual
  tokenizer; the preserved candidate remains zero-credit.

### Step 3 — Add margin and disposable overfit diagnostics

Files:

- preference diagnostic runtime and manifest schemas
- engineering-only one-pair and all-nine configurations
- unit tests for margin direction, reload equality, eligibility, and failure
  preservation

Exit condition:

- A real one-step QD-02 margin increases or an immutable visible failure is
  recorded; both disposable overfit paths complete or preserve their exact
  failure.

### Step 4 — Run corrected ordinary-DPO smoke

Files:

- versioned ordinary-DPO gate config and decision record
- raw-first/native verifier support and tests
- immutable local run outputs plus a committed attestation

Exit condition:

- One optimizer step, fixed-reference check, save/reload, one frozen-budget raw
  output, and exactly one train-only native execution disposition are recorded.

### Step 5 — Build and run the six-principle preservation diagnostic

Files:

- typed diagnostic case catalog and common runner
- four checkpoint bindings
- machine-readable manifest/results and tests

Exit condition:

- Twenty-four honest candidate dispositions exist under identical budgets;
  parse/execution/preservation failures remain failures and no hidden labels
  are read.

### Step 6 — Freeze preregistration and synchronize records

Files:

- `experiments/preregistration/pilot-scientific-protocol-candidate-v1.json`
- `DECISION_LOG.md`
- `BACKLOG.md`
- relevant protocol, engineering, model-strategy, and this plan documentation

Exit condition:

- All scientific inputs and procedures are hash-bound, but launch remains
  blocked solely on the exact human projection-review decision and any visible
  diagnostic failure explicitly named by the protocol.

### Step 7 — Validate, attest, and clean the worktree

Behavior:

- Run static, unit, integrity, dependency, artifact, and permitted native Kusto
  checks with a protected-file-open audit.
- Recompute all historical/remediation hashes, review the complete worktree,
  commit logical source/protocol and outcome records, and verify a clean tree.

Exit condition:

- Actual commands and outcomes are recorded, no protected test file was
  opened, all immutable remediation bytes match, and the worktree is clean.

## Validation plan

Planned commands; this section does not claim their outcomes:

```bash
make PYTHON=.venv/bin/python format-check
make PYTHON=.venv/bin/python lint
make PYTHON=.venv/bin/python typecheck
.venv/bin/python -m pytest <unit-and-integrity-suite-under-protected-open-guard>
.venv/bin/python scripts/build_issue_015_gate_packet.py --check
.venv/bin/python -m cvf_iotql train preference-sanity <frozen-options>
.venv/bin/python -m cvf_iotql train dpo <new-one-step-options>
.venv/bin/python -m cvf_iotql model verify-dpo-adapter <new-native-options>
.venv/bin/python -m cvf_iotql model preservation-diagnostic <frozen-options>
ACCEPT_KUSTO_EULA=Y .venv/bin/python -m pytest -m integration <permitted-train-only-kusto-tests>
.venv/bin/python -m pip check
git diff --check
git status --short
```

The protected-open report is itself an acceptance artifact. Tests whose sole
purpose is to read the canonical final-test artifact are not executed in this
task; equivalent contamination checks use synthetic temporary fixtures.

## Progress

- [x] 2026-07-18: Read repository instructions, project brief, planning rules,
  research protocol, data/schema contract, evaluation plan, complete existing
  Issue 015 remediation plan, relevant backlog/model/engineering gates, and
  D-035 through D-038.
- [x] 2026-07-18: Confirmed clean worktree at remediation commit
  `d4b47198414b6e7e626ae3f88a3bb4b80cc7f6d5`.
- [x] 2026-07-18: Captured pre-change immutable historical/remediation byte
  hashes and bound them into the packet and pair audit without modifying those
  files.
- [x] 2026-07-18: Built and deterministically checked the complete seven-record
  operational-projection review packet with all nine exact framework prompts;
  human review remains pending.
- [x] 2026-07-18: Built the exact QD-02 pair/mask audit. Five requested
  orientation/leakage properties pass; the requested rejected-answer `5m`
  assertion is false because the immutable rejected answer is `1m`, while the
  separately generated failed candidate is `5m`.
- [x] 2026-07-18: Ran the QD-02 one-step and one-pair-overfit diagnostics and
  the all-nine-row overfit diagnostic. Every measured margin in those accepted
  runs increased and every reloaded margin matched exactly. Preserved two
  superseded attempts under their original IDs: one command-level record
  round-trip failure and one failed contextual run that did not retain complete
  per-row margin evidence.
- [x] 2026-07-18: Repeated the six-row contextual one-step diagnostic under a
  new run ID after adding failure evidence retention. Five margins increased,
  one QD-01 preservation margin decreased by `0.5341033935546875`, all reload
  deltas were zero, and the run failed closed. No threshold or target changed.
- [x] 2026-07-18: Trained the corrected ordinary-DPO engineering adapter for
  exactly one optimizer step from the corrected common SFT source. The fixed
  reference remained unchanged, the checkpoint saved/reloaded, and its sole
  raw-first candidate parsed and executed once through native Kusto under the
  frozen `1/0/0/768` budget.
- [x] 2026-07-18: Ran the equal-budget six-principle preservation matrix across
  the common SFT, ordinary-DPO, contextual-DPO, and
  contextual-DPO-plus-preservation engineering checkpoints. All 24 raw outputs
  and dispositions were retained. None earned exact-preservation credit; parse,
  abstention, execution, and semantic-change failures remain explicit.
- [x] 2026-07-18: Froze and validated the scientific preregistration candidate
  without opening validation or final-test artifacts. Authorization remains
  false pending human projection approval.
- [x] 2026-07-18: Native harness smoke passed exact `4/2/2/2` row/device
  checks, and all six permitted Kusto integration tests passed. The complete
  output/hash inventory is recorded in
  `experiments/attestations/issue-015-pre-experiment-gates-v1.json`.
- [x] 2026-07-18: Final checks passed: 208 files formatted, Ruff clean,
  MyPy clean across 196 source files, dependency check clean, packet and
  preregistration validators clean, and 465 unit tests passed. The protected
  open trace recorded three metadata-only directory opens for each protected
  split and zero protected artifact-file opens. This distinction is preserved
  in `issue-015-protected-open-audit-v1` rather than claimed as mount isolation.
- [ ] Commit the final validation attestation and verify a clean tree.

## Discoveries and surprises

- The sole 015R candidate is an execution-valid but behaviorally wrong
  non-applicable result. This plan preserves that distinction and does not use
  the candidate to select a correction.
- Independent human approval of the operational projection is still absent.
  Preparing a packet can close the evidence gap but cannot close the human
  decision gate without an actual reviewer response bound to the packet hash.
- The exact QD-02 preservation training rejection changes `1h` to `1m`; only
  the later generated remediation candidate changes `1h` to `5m`. Altering the
  immutable rejection to make the requested assertion pass would violate the
  preservation requirement, so the audit records that assertion as false.
- The strict six-row contextual one-step diagnostic demonstrated aggregate
  optimizer interference: five pair margins increased while the QD-01
  preservation margin decreased. The strict per-pair policy correctly failed
  the run. The all-nine-row four-step engineering overfit diagnostic increased
  all nine margins, so masking/orientation mechanics are demonstrated without
  relabeling the failed one-step attempt.
- The four-method preservation matrix produced zero exact-preservation credits.
  Native execution alone never counted as preservation. These outputs diagnose
  engineering behavior under a tiny, inspected train-family set and are barred
  from paper claims, method selection, warm starts, or checkpoint selection.
- The ordinary-DPO candidate executed successfully over 368 deterministic
  query-visible telemetry rows in a disposable database. No hidden-label file
  was materialized by this gate fixture, and no native timing was recorded.
- The full unit-suite syscall trace shows that Git/repository identity checks
  enumerated the protected validation and test directories three times each.
  The stricter child-file search found no file open beneath either directory.
  Therefore the supported claim is "no protected artifact file was read," not
  "the protected directories were absent from the process filesystem."

## Decision log

- 2026-07-18: Keep the gate-closure work under identifier `015G`; do not alter
  the completed 015R run or imply a new backlog issue.
- 2026-07-18: Treat every training/checkpoint/output produced here as
  engineering-only, disposable, scientific-comparison-ineligible, and
  warm-start-ineligible.
- 2026-07-18: Use already committed custody metadata for the final-test
  artifact hash so this task can freeze the protocol without opening the
  protected file.
- 2026-07-18: Keep the operational projection immutable and append a separate
  review decision only after a human approves the exact packet hash.

## Outcomes and retrospective

Pending implementation and measured validation.
