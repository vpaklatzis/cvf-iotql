# Issue 015 research-integrity remediation

**Issue or milestone:** 015R — Issue 015 research-integrity remediation
**Status:** Complete
**Owner:** Codex
**Created:** 2026-07-18
**Last updated:** 2026-07-18

## Purpose and user-visible outcome

Remediate the three independent research-integrity findings identified after
Issue 015 without rewriting any historical run. A researcher will be able to
inspect a source-attested historical classification, a separately hashed
operational-feedback projection and evaluator contract, immutable per-split
training inputs, train-only contextual and RAG builders, and a new bounded
engineering smoke launched from a clean committed source tree.

This work does not authorize a full multi-seed experiment or any final-test
evaluation. The corrected smoke validates data isolation, adapter mechanics,
raw-first generation, and one native Kusto execution only; it cannot support a
research-performance claim.

## Background and repository context

- D-022 freezes grouped scenario-family splits: device-rate is train,
  state-dependent temperature is validation, and missing-versus-zero is final
  test.
- D-023 freezes one candidate, zero retries, zero repair attempts, and a
  768-token output ceiling.
- The approved seven-episode feedback catalog is immutable and remains the
  evaluator-side human-review source of record.
- The Issue 010 compiler currently materializes all 27 rows and retains full
  feedback/evaluator provenance. Issue 013, Issue 014, and Issue 015 builders
  projected reviewed feedback directly from those full records.
- The audit found benchmark-specific language in three Issue 015 framework
  rows, a trainer path that loaded the full compiled dataset and native
  evidence before selecting train rows, and an Issue 015 manifest recorded
  from a dirty worktree at parent commit `94886f2` rather than directly bound
  to the later source commit.
- The audit found no evidence that exact hidden-label IDs, anomaly boundaries,
  native result rows, or final-test rows reached Issue 015 framework inputs.
- Historical source commit
  `8803fa0e9f2299cc500c8822fa5b905247e79f8f` has Git tree object
  `fe4ec2788c59af94e8730875e233eed39f979793`.
- The immutable historical Issue 015 manifest file SHA-256 is
  `4b6fc089364c060f27c23462a4091fc5eaf9ff17bf3f29a7dc7611aab43e63a2`.

## Scope

- Add a machine-readable historical registry and source-attestation sidecar.
  Classify the original Issue 015 run as `historical_engineering_smoke`, with
  scientific-comparison and warm-start eligibility both false.
- Preserve and recheck byte hashes for every original Issue 015 training and
  verification artifact. Never reuse the original run IDs.
- Add a strict operational-feedback projection whose model-visible payload is
  limited to diagnosis, operational critique, `apply_when`,
  `do_not_apply_when`, and `desired_changes`.
- Add a separate evaluator contract that retains source episode, mutation,
  context, evidence, policy, fixture, and hidden-behavior bindings outside all
  model-visible rows.
- Rewrite all seven operational projections, including the required QD-02
  bounded-publication-burst language and policy-neutral QD-07 freshness
  language. Preserve the approved source catalog unchanged.
- Add structural schema validation, protected-value comparison, semantic
  category checks, and text leakage linting. A denylist alone is insufficient.
- Materialize strict immutable train, validation, and test artifacts. Each
  artifact contains one split only and binds its source records, projection,
  evaluator contract, selection policy, inclusions, and exclusions.
- Make contextual training accept an explicit train artifact. It must not load
  the full compiler catalog, final-test artifact, or final-test native evidence.
  Validation is not part of this smoke and remains unmounted.
- Add a train-artifact RAG constructor and require every indexed document to
  be train-scoped.
- Capture filesystem reads in integrity tests and fail on protected test paths,
  `split=test` artifacts, or full native-evidence/catalog access during
  training.
- Scan SFT, ordinary DPO, contextual DPO, preservation, RAG, and repair-prompt
  inputs from Issues 013–015. Record exact findings and reclassify affected
  adapters as historical-only rather than changing their artifacts.
- Require future training manifests to record a clean source commit, Git tree
  object, source-tree hash, and dirty-worktree flag. Fail before training when
  the source tree is dirty.
- Launch one new remediation smoke from a clean common upstream checkpoint,
  not the historical Issue 015 adapter. Use only corrected train inputs, keep
  D-023 generation limits, persist raw output before parsing/execution, and
  execute at least one candidate through local native Kusto without opening
  the final-test split.
- Synchronize the backlog, decision log, relevant protocol/engineering/model
  documentation, tests, and this plan.

## Non-goals

- No edits to historical Issue 013–015 manifests, adapters, framework rows,
  caches, raw outputs, verification outputs, hashes, or commits.
- No reuse of a model-visible input or checkpoint classified as contaminated
  by evaluator-specific wording.
- No full three-seed training, validation-driven checkpoint selection,
  final-test read, final-test Kusto execution, final-test metric, or method
  comparison.
- No change to expected native outputs, hidden labels, anomaly boundaries,
  split membership, evaluator tolerances, metric definitions, candidate count,
  retries, repairs, or output length.
- No LLM-authored labels, fabricated result values, operational IoT data,
  cloud provider, credentials, SPL, candidate reranking, or performance timing.

## Research-integrity and safety analysis

- **Model-visible leakage:** The projection has a narrow typed payload and is
  generated as a reviewable immutable snapshot. Evaluator identifiers and
  semantics live in a different artifact type. Validation checks both field
  shape and semantic overlap with protected evaluator values.
- **Split isolation:** Training receives one explicit train artifact path.
  It cannot derive train rows by first loading a full dataset. Tests record
  actual file opens, and a train-only data-root audit rejects protected paths.
- **RAG isolation:** RAG construction accepts only a validated train artifact;
  every document and provenance reference must resolve to train.
- **Historical integrity:** Existing ignored artifacts remain in place and are
  hashed before and after remediation. Sidecars classify them but never edit
  them.
- **Checkpoint integrity:** Affected Issue 013–015 adapters are evidence of
  engineering mechanics only and are denied warm-start eligibility. The new
  smoke starts from a corrected common upstream derived from the exact base
  revision using train-only operational inputs.
- **Source identity:** The corrected run is launched only after implementation
  and preregistration are committed and the worktree is clean. Its manifest
  records commit, Git tree, source-tree hash, and dirty=false.
- **Hidden labels and native evidence:** Compilation may inspect evaluator-side
  evidence before creating split artifacts, but the trainer and model never
  load it. Native verification uses only the train case and remains outside the
  model prompt.
- **Claims discipline:** The smoke is marked engineering-only and cannot be
  compared scientifically or selected as proof of model quality.
- **Defensive scope:** All KQL execution is against synthetic local telemetry
  in the loopback emulator; no live system or external model service is used.

## Proposed design

### Operational projection and evaluator contract

`pilot-operational-feedback-v1` contains seven source-bound records. Each
record has non-model metadata (projection ID/version, source episode ID and
source SHA-256) and one model-visible object with exactly five fields. The
content is manually reviewed across every episode and serialized canonically.
The snapshot hash binds every record.

`pilot-feedback-evaluator-contract-v1` is separate. It maps source episodes to
the approved mutation/context/evidence/fixture/policy bindings needed to audit
data construction and native behavior. Its values are forbidden from the
model-visible object and framework prompt.

The lint has three layers:

1. strict dataclass/JSON shape with no extra fields;
2. semantic rules for operational language and prohibited benchmark concepts;
3. cross-artifact comparison against protected evaluator identifiers, hashes,
   policy IDs, case IDs, fixture IDs, label IDs, boundaries, and tolerances.

### Immutable split artifacts and deterministic selection

An offline remediation compiler reads the immutable full Issue 010 dataset,
operational projection, and evaluator contract once. It emits separate train,
validation, and test directories with exact records and manifests. Every
manifest records source hashes, split identity, included record IDs, and a
deterministic contextual selection disposition for each source record.

The contextual train artifact contains the nine pairwise train rows used by
the framework. The three train SFT rows are explicitly excluded from the
contextual objective with reason `record_type_not_contextual_pair`. Validation
and test artifacts are compiled for custody and auditing but are not mounted or
opened by the smoke trainer.

Native evidence is consumed only by the offline compiler and represented in
the evaluator contract/split custody metadata. The trainer receives no runtime
evidence path.

### Corrected training and retrieval boundaries

The contextual profile names an explicit immutable train artifact and
projection hash. Dataset construction loads only those paths, verifies every
record is train-scoped, builds framework rows, and records their complete train
provenance. Disabled contextual mode is retained as a separately validated
ordinary branch but does not authorize historical input reuse.

The RAG index gains a train-artifact constructor. It rejects any artifact that
is not train, any non-train record, and any model-visible feedback that fails
projection linting. Existing historical RAG material remains evidence but is
not used in the corrected experiment.

### Historical registry and clean-source manifests

The historical registry classifies each inspected Issue 013–015 run and gives
the evidence for scientific/warm-start eligibility. The Issue 015 attestation
binds its immutable manifest file hash and recorded source-tree hash to commit
`8803fa0...`, its Git tree, and limitations: the manifest itself records a
dirty parent commit and cannot prove the exact launch checkout.

Future runner entry points collect and validate repository identity before
loading model or training data. A dirty worktree or missing commit/tree is a
preflight failure. New manifests include all four source fields.

### Remediation smoke sequence

The smoke uses a new run namespace. Because the prior SFT, ordinary-DPO, and
contextual adapters may have seen evaluator-specific wording, none is an
eligible warm start. A bounded corrected train-only SFT engineering adapter is
first produced from the unchanged Gemma revision, then the contextual smoke
starts from that common corrected upstream. Both remain engineering-only.

After adapter reload, one candidate is generated under D-023. Raw output is
persisted first. If parsing/static validation succeeds, the exact candidate is
sent to the local Kusto emulator against the train scenario and its execution
record is retained. Parse or execution failure remains a valid smoke outcome
record but does not receive behavioral credit or trigger a retry.

## Implementation sequence

### Step 1 — Freeze history and add protocol records

Files:

- `experiments/attestations/issue-015-historical-source-v1.json`
- `experiments/attestations/issues-013-015-model-input-audit-v1.json`
- `DECISION_LOG.md`
- this ExecPlan

Behavior:

- Record historical file hashes, source commit/tree binding, limitations, and
  eligibility flags without touching generated historical artifacts.
- Record the protocol amendment before a corrected model run.

Exit condition:

- Historical hashes can be recomputed exactly and no old artifact changed.

### Step 2 — Add projection, evaluator contract, and lint

Files:

- new feedback projection/schema modules
- committed projection and evaluator-contract snapshots
- unit and integrity tests

Behavior:

- Parse, hash, and cross-check all seven projected episodes.
- Reject evaluator fields, concepts, protected identifiers, or unapproved
  source bindings in model-visible objects.

Exit condition:

- Every model-visible record passes schema and semantic lint; intentionally
  contaminated fixtures fail.

### Step 3 — Compile immutable split artifacts

Files:

- new split-artifact module and CLI command
- committed train/validation/test artifacts and manifests
- selection-policy tests

Behavior:

- Compile each split independently, record all inclusions/exclusions, and
  verify split-native provenance offline.
- Refuse overwrite of differing artifacts.

Exit condition:

- Three artifacts round-trip, the train contextual selection is exactly nine
  documented rows, and no artifact contains mixed splits.

### Step 4 — Isolate contextual training and RAG

Files:

- contextual config, dataset, runner, manifest, retrieval, CLI, and tests

Behavior:

- Require the explicit train artifact; remove runtime full catalog/evidence
  loading from corrected training.
- Require clean source commit/tree/dirty=false in corrected manifests.
- Add file-open capture and train-only framework/RAG assertions.

Exit condition:

- Targeted tests prove protected test files are not opened and all framework
  and RAG rows have train provenance.

### Step 5 — Audit previous builders and preregister the smoke

Files:

- machine-readable model-input audit report
- adapter registry and protocol documentation
- corrected seed-14001 smoke configuration

Behavior:

- Scan generated SFT, DPO, contextual, preservation, RAG, and repair inputs.
- Reclassify affected artifacts and freeze new run/data/code/config identities,
  generation budget, and native train case before any new model output.

Exit condition:

- The corrected run cannot reference a historical-only adapter or protected
  split and is launchable only from a clean commit.

### Step 6 — Validate and run the corrected smoke

Behavior:

- Run format, lint, typing, unit/integrity, dependency, and Kusto integration
  checks.
- Commit preregistered source, verify clean identity, run the corrected bounded
  training path under a new run ID, reload once, and execute at most one parsed
  candidate natively on train data.
- Recompute historical hashes, record actual outcomes, and leave any unmet
  acceptance criterion explicit.

Exit condition:

- The smoke has complete immutable artifacts, no final-test file access, one
  raw-first candidate disposition, one native execution attempt when parsable,
  and no research claim.

## Validation plan

Planned commands (actual outcomes will be recorded after execution):

```bash
make PYTHON=.venv/bin/python format-check
make PYTHON=.venv/bin/python lint
make PYTHON=.venv/bin/python typecheck
make PYTHON=.venv/bin/python test
.venv/bin/python -m pytest tests/unit/test_operational_feedback_projection.py
.venv/bin/python -m pytest tests/unit/test_split_training_artifacts.py
.venv/bin/python -m pytest tests/unit/test_training_file_isolation.py
.venv/bin/python -m pytest tests/unit/test_issue_015_research_integrity.py
ACCEPT_KUSTO_EULA=Y make PYTHON=.venv/bin/python test-integration
.venv/bin/python -m pip check
git diff --check
git status --short
```

The exact smoke commands and run IDs will be frozen in the decision log and
this plan before model launch. No command is recorded as passing until it has
actually run.

## Progress

- [x] 2026-07-18: Read repository instructions, project brief, planning rules,
  research protocol, data/schema contract, evaluation plan, complete decision
  log, complete backlog, and the original Issue 015 ExecPlan.
- [x] 2026-07-18: Confirmed source commit
  `8803fa0e9f2299cc500c8822fa5b905247e79f8f`, Git tree
  `fe4ec2788c59af94e8730875e233eed39f979793`, and a clean worktree.
- [x] 2026-07-18: Hashed every file in the historical Issue 015 training and
  verification directories before implementation.
- [x] 2026-07-18: Added historical classification, source attestation, and
  protocol decision D-035 without changing historical artifacts.
- [x] 2026-07-18: Added and hashed the seven-record operational projection and separate
  evaluator contract.
- [x] 2026-07-18: Compiled and verified immutable train, validation, and test
  artifacts; train contains twelve rows and documents why nine contextual rows
  are selected.
- [x] 2026-07-18: Refactored corrected SFT, ordinary DPO, contextual DPO, and
  RAG paths around the explicit train artifact and added file-open isolation
  tests.
- [x] 2026-07-18: Audited Issues 013–015 inputs and classified all ten
  completed adapters as historical-only and warm-start-ineligible.
- [x] 2026-07-18: Preregistered the corrected one-step SFT bootstrap under
  D-036, including its new run ID, exact train/projection/contract/data/config
  hashes, model revision, and Python source-tree hash.
- [x] 2026-07-18: Confirmed formatting, linting, typing, all 447 unit tests,
  15 targeted integrity tests, dependency consistency, deterministic artifact
  rematerialization, and deterministic prior-input audit reproduction before
  model contact.
- [x] 2026-07-18: Committed the isolated-input implementation at
  `c10d43727f3c4e94be409acb5f810a7e30b6bacc` and completed the D-036
  one-step corrected SFT bootstrap under its new run ID. Its manifest records a
  clean tree and train-only custody; adapter SHA-256 is
  `6f719a380e37078d8e89289cd0a7cb8e4650df59cbcafc8e1a170a0ccb810673`.
- [x] 2026-07-18: Added the remediation-only frozen-upstream schema, bound the
  measured SFT manifest/adapter, rendered and froze ordinary/contextual
  framework hashes, and preregistered the one-step contextual run plus sole
  candidate in D-037.
- [x] 2026-07-18: Committed the contextual launch profile at
  `91812796667e22ad2556a4c5158a6fc86734362c`, confirmed its clean Git tree and
  preregistered source hash, and completed exactly one contextual optimizer
  step. Adapter SHA-256 is
  `defa651bdbede88f22c15525a4b672641529deaea0daa903b340131a1996a8b6`.
- [x] 2026-07-18: Recorded the sole candidate before parsing, then executed its
  statically valid KQL once through native Kusto against 288 train-family rows
  under the explicit causal window. No hidden-label artifact was written or
  ingested, and the disposable database was detached.
- [x] 2026-07-18: Recorded that the candidate incorrectly changed the time bin
  for the non-applicable hourly-reporting near twin. It receives no
  preservation or behavioral credit and triggered no retry or expected-output
  change.
- [x] 2026-07-18: Recomputed historical hashes, ran all static/unit/integrity
  gates and six native Kusto integration tests, committed a machine-readable
  smoke attestation, and retained the full multi-seed/final-test gates.

## Discoveries and surprises

- The original Issue 015 manifest is byte-stable and locally available, but it
  records `git_dirty=true` at parent commit `94886f2`. The later commit's source
  tree hash matches the manifest's recorded code hash; this supports a post-hoc
  mapping but cannot retroactively prove the exact launch checkout.
- The protected language entered through reviewed feedback projected by the
  general compiler, not through hidden labels or native result rows. Correcting
  only the contextual prompt would leave SFT, DPO, preservation, and RAG paths
  vulnerable, so the projection boundary must be shared.
- Canonical train KQL also used `frozen_bound` as an output reason label. The
  corrected model-visible copy now uses `operational_bound`; evaluator
  metadata retains the original native query hashes and rows.
- Historical RAG prompts rendered retrieval IDs, fixture IDs, policy IDs, and
  similarity scores. Corrected prompts retain those values only in retrieval
  traces and present operational feedback without identifiers.

## Decision log

- 2026-07-18: Use identifier `015R` for the audit remediation without changing
  Issue 015's immutable historical completion record.
- 2026-07-18: Treat the new run as an engineering-only remediation smoke and
  keep multi-seed and final-test gates closed.
- 2026-07-18: Prefer offline evidence validation and train-only runtime
  artifacts over splitting the full native report inside the trainer.
- 2026-07-18: Do not use any Issue 013–015 adapter found to contain or inherit
  evaluator-specific wording as a corrected warm start.
- 2026-07-18: Keep the operational projection at
  `engineering_review_candidate`; it may support this smoke but still requires
  human approval before a scientific comparison.
- 2026-07-18: Stage the corrected SFT, ordinary-DPO, and contextual-DPO smokes
  behind separate clean commits because downstream profiles must bind measured
  upstream adapter and rendered-framework hashes that do not exist before the
  preceding stage runs.

## Outcomes and retrospective

The immutable historical Issue 015 manifest remains file SHA-256
`4b6fc089364c060f27c23462a4091fc5eaf9ff17bf3f29a7dc7611aab43e63a2`.
The post-hoc source attestation is file SHA-256
`5ed48800151f04acf41a183dc804c6bc788e254094340f8b889710a3bcb36e29`.
All ten completed prior Issue 013–015 adapters are classified as historical
engineering evidence, scientific-comparison-ineligible, and
warm-start-ineligible. No historical artifact was rewritten.

The seven-record operational projection has records SHA-256
`d091d07febc775b554144a2df7d3c095912cde40d517a92fb5c30bc38089090c`;
the separate evaluator contract has records SHA-256
`3f0660734884065629fd89441958bd72264843180a3b34dc0af4fde84d77e2e6`.
Semantic and protected-value audits found no evaluator term, protected
identifier, hidden-label ID, anomaly boundary, or final-test record ID in the
corrected model-visible rows. The train artifact is the sole runtime data
input. File-open tests cover the corrected SFT, ordinary, and contextual
builders and observe only that train path; every corrected RAG/framework row is
train-scoped.

The corrected SFT bootstrap manifest has semantic SHA-256
`cf64ff8e37bdb1aeac5ef2ebc4a7d75ae1f4e4338eb886726fdf5bb3fa19b7bd`
and adapter SHA-256
`6f719a380e37078d8e89289cd0a7cb8e4650df59cbcafc8e1a170a0ccb810673`.
The contextual manifest has semantic SHA-256
`419c2ccfdb93015d7417d6ab2146f9793c0a0812862724dcd335b223bc6fad90`
and adapter SHA-256
`defa651bdbede88f22c15525a4b672641529deaea0daa903b340131a1996a8b6`.
Both manifests record clean commits/trees, explicit train custody, no
validation/final-test artifact, no runtime native evidence, and
`research_result=false`.

The sole raw output file SHA-256 is
`25a787a967499d7c284eeed6aaeee704c6bc0e274125b52f38f1430860fe8aa0`;
its verification file SHA-256 is
`8dc8fc8d073992948ed14e08b29839a1c16671e921b0519fe371fcb793d140cb`.
The exact candidate parsed, passed static validation, and executed natively
with query SHA-256
`3da0161bb81f7c24fd6a489d6cb9f012774370766ac9bbba0f86a18cd43a1421`.
Executability is not behavioral credit. The source pair was non-applicable and
requested hourly reporting, but the candidate changed one hour to five
minutes. Preservation is therefore incorrect; hidden-label behavior was not
evaluated.

Actual final checks comprised formatting, linting, mypy, 451 unit tests, four
targeted Issue 015 integrity tests, dependency consistency, deterministic
projection/split/audit rematerialization, corrected-profile validation, and six
marked native Kusto integration tests. Exact commands and outcomes are listed
in the final handoff. The complete machine record is
`experiments/attestations/issue-015-remediation-smoke-v1.json`, file SHA-256
`848d4934e3e15b1fae25b172e86b1d3bddeed6729e75a0735264d876cd5d6da9`.

Remaining risks are explicit: the operational projection is still an
engineering review candidate; no full seed matrix, preregistered validation
selection, final-test access, hidden-label behavioral evaluation, or research
comparison occurred; and the sole near-twin candidate failed preservation.
