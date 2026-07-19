# Issue 016 Terminal-Validity Selector and Preregistration v4

**Issue or milestone:** 016 protocol successor / pre-experiment gate  
**Status:** Engineering implementation complete; v4 human approval pending
**Owner:** analyst-vpaklatzis-01 and Codex  
**Created:** 2026-07-19  
**Last updated:** 2026-07-19

## Purpose and user-visible outcome

Correct Issue 016 candidate selection so a valid structured abstention and a
valid executable query are both terminal-valid outcomes. If every candidate
fails, the run will expose no operational selection and will instead record a
run-level `abstain_no_terminal_valid_candidate` disposition while retaining all
candidate diagnostics. A committed, train-family-only engineering command will
exercise the exact pinned Gemma 4 12B provider with four candidates, persist
raw-first/native artifacts, reload and reproduce selection, and emit a
scientifically ineligible custody manifest.

Publish preregistration candidate v4, a complete v3-to-v4 semantic diff, and an
unfilled human-review request. Candidate v3 and every historical artifact stay
byte-identical. Candidate v4 remains unauthorized until a separate human
approval binds its exact SHA-256.

## Background and repository context

D-043 and commit `cfbfb50` implement best-of-four execution and
preregistration candidate v3. V3 ranks `safe_disposition`, static validity,
execution success, and query availability before complexity. This makes an
executable query structurally outrank an otherwise valid abstention and still
assigns an invalid diagnostic candidate as selected when every candidate
fails. The approved feedback catalog contains an abstention episode, so
non-abstention cannot be a universal preference.

The existing raw-first baseline runner, `Gemma4Provider`,
`NativeCandidateEvaluator`, local Kusto harness, strict structured parser, and
immutable run record remain the execution foundation. The pinned model profile
is `google/gemma-4-12B-it` at revision
`12ace6d648d72bd41519e140f1185f34d38c7e3d`, with the processor at the same
revision, the official chat template, 4-bit NF4/double quantization, thinking
disabled, and no adapter. The successor preflight may read one explicit train
artifact only. It may not read validation/test model inputs, final-test native
evidence, or hidden-label artifacts.

## Scope

- Add versioned terminal-validity and run-disposition semantics without
  changing the v1 selector code/config or preregistration v3 bytes.
- Define executable-query and structured-abstention terminal validity exactly.
- Remove query availability/non-abstention as a universal rank benefit.
- Scope query complexity comparisons to terminal-valid executable queries only;
  never compare query complexity against a terminal-valid abstention.
- Use candidate number ascending as the neutral tie-break between terminal-valid
  response forms.
- Retain a deterministic diagnostic order even when no candidate is valid, but
  expose no selected candidate/query and no behavioral-credit eligibility.
- Record sensitivity references for candidate 1, first terminal-valid, and the
  selected label-blind candidate from the same generated set.
- Keep behavior-aware selection development-only, train/validation-only, and
  excluded from checkpoint selection, early stopping, hyperparameter selection,
  and final-test selection.
- Add an actual base-Gemma best-of-four train-family preflight with exact stack,
  raw-first recording, native execution, reload/recompute, and complete source/
  model/framework/quantization custody.
- Publish only new v4 protocol/review artifacts and a preflight attestation.

## Non-goals

- No scientific adapter training, optimizer step, warm start, method comparison,
  validation checkpoint selection, final-test opening, hidden-label scoring, or
  behavioral correctness requirement.
- No modification, deletion, or approval of preregistration v3.
- No model-visible execution feedback, native result rows, canonical accepted
  query, evaluator tolerance, anomaly interval, correction score, or spillover
  score.
- No claim that best-of-four or reranking causes an improvement. The policy is
  common inference mechanics across methods.
- No query-versus-abstention operational preference beyond terminal validity and
  candidate number unless a future separately approved protocol adds a
  label-blind operational-constraint check.

## Research-integrity and safety analysis

- **Hidden-label and evaluator custody:** The primary selector receives only
  structured parse/output shape, abstention shape, static validation,
  execution disposition, and query complexity among query candidates. Native
  rows and behavioral evaluator outputs remain unavailable.
- **Split custody:** The actual provider command takes one committed train-only
  framework row explicitly. It rejects non-train rows and records every opened
  model-input path. Validation and final-test artifacts are not mounted or
  opened.
- **Temporal custody:** Native execution retains explicit half-open EventTime
  attribution and IngestionTime availability cutoff through the existing
  evaluator. The selector sees only execution disposition.
- **All-failure safety:** Invalid KQL remains diagnostic evidence but cannot
  become an operational selection. Behavioral credit eligibility is false.
- **Reproducibility:** The actual preflight records model, processor/tokenizer,
  chat template, framework versions, quantization, generation policy, source
  commit/tree/source hash, raw/run/selection hashes, and recomputation identity.
- **Claims discipline:** Provider output is not a result metric. No correct
  behavioral outcome is required or claimed, and execution time is not a
  performance benchmark.

## Proposed design

### Terminal-validity model

Each candidate feature records one `terminal_kind`:

- `executable_query` when parse/output schema succeed, `abstain=false`, a query
  is present, static validation succeeds, and native execution succeeds;
- `valid_abstention` when parse/output schema succeed, `abstain=true`, the
  reason is non-empty, and no query is present;
- `invalid` otherwise.

`terminal_valid` is true only for the first two kinds. The strict structured
output schema already enforces reason/query shape, but the selector records and
revalidates those facts independently.

The primary total order is: terminal validity, then query-only static/execution
diagnostics for invalid/query candidates, then query complexity only within
terminal-valid executable candidates of the same response form, then candidate
number ascending. A valid abstention and valid query therefore tie on universal
features and resolve by candidate number. Diagnostic ordering below the valid
boundary remains deterministic but is not an operational selection.

### Run selection and sensitivity

`run_disposition` is `selected_terminal_valid_candidate` when at least one
terminal-valid candidate exists and
`abstain_no_terminal_valid_candidate` otherwise. Selection fields are optional.
All-failure records set selected candidate/query fields to null and
`behavioral_credit_eligible=false` while preserving `diagnostic_ordered_candidate_numbers`.

Sensitivity references are identities, not extra generations or alternative
primary results: candidate 1 (ordinal zero), first terminal-valid by generation
order, and the primary selected candidate. Null is retained when the relevant
candidate does not exist.

### Actual provider preflight

A narrow command loads the exact base model/processor and one train-only
framework row, then invokes a successor raw-first runner with the corrected
four-candidate policy and native evaluator. It writes raw outputs, the run
manifest, and selection record under a unique ignored output root. It reloads all files,
recomputes selection from the loaded run, compares canonical bytes, and emits a
manifest binding every artifact and environment identity. The run and manifest
remain engineering-only, scientifically ineligible, and warm-start-ineligible.

## Implementation sequence

### Step 1 — Freeze historical custody and add successor schemas

Files:

- `src/cvf_iotql/baselines/terminal_reranking.py`
- successor generation/reranking configs under `configs/`
- new unit tests

Behavior:

- Verify and record v3/history hashes before edits.
- Add version-2 selector policy and selection-record schemas with terminal
  validity, nullable selection, run disposition, credit eligibility, and
  sensitivity references.
- Leave v1 loader/records and configs valid for historical artifacts.

Exit condition: all terminal-validity and all-failure unit cases pass, and v3
still validates byte-for-byte under its historical v1 policy.

### Step 2 — Add provider/native preflight orchestration

Files:

- a narrow module and script for Issue 016 provider preflight
- Makefile target
- provider/artifact integrity tests
- marked Kusto test

Behavior:

- Require a clean committed source identity and explicit train row.
- Persist every provider output before parse/native execution.
- Reload/recompute all artifacts and record stack/custody hashes.

Exit condition: deterministic doubles prove lifecycle and leakage failures;
the native test proves terminal semantics without hidden labels.

### Step 3 — Commit source and run actual Gemma/Kusto preflight

Behavior:

- Commit the implementation so the provider run can bind a clean source commit.
- Start or connect to loopback Kusto, initialize a disposable synthetic
  train-family database, and invoke base Gemma four times with exact seeds and
  budget.
- Preserve all candidate failures and honest selected/no-selection outcome.

Exit condition: the actual run completes, reload/recomputation matches, and a
machine-readable attestation binds its ignored artifacts. If it fails, preserve
the failure and report the exact smallest next step rather than fabricating a
completed run.

### Step 4 — Build preregistration v4

Files:

- `experiments/preregistration/pilot-scientific-protocol-candidate-v4.json`
- complete v3-to-v4 diff and unfilled review request
- v4 builder/validator and tests

Behavior:

- Bind terminal semantics, all-failure abstention, complexity scope,
  behavior-aware prohibitions, actual stack/preflight hashes, common inference
  interpretation, and unchanged final-test procedure.
- Keep authorization false with one exact-v4 human-approval blocker.

Exit condition: write/check bytes match and protected-artifact opens are empty.

### Step 5 — Synchronize, validate, and commit

Files:

- `BACKLOG.md`, `DECISION_LOG.md`, protocol/engineering docs, this plan

Behavior:

- Record v3 as preserved and unapproved, v4 as pending, actual preflight
  disposition, and no reranking causal claim.
- Run all formatting, linting, typing, unit, provider, integrity, native Kusto,
  deterministic artifact, historical custody, and worktree checks.

Exit condition: all actual outcomes are recorded, final test remains unopened,
no scientific adapter exists, and the worktree is clean after commit.

## Validation plan

```bash
.venv/bin/python -m pytest -q tests/unit/test_candidate_reranking.py
.venv/bin/python -m pytest -q tests/unit/test_issue016_gemma_preflight.py
.venv/bin/python -m pytest -q tests/unit/test_issue_016_preregistration_v4.py
ACCEPT_KUSTO_EULA=Y .venv/bin/python -m pytest -q tests/kusto/test_candidate_reranking.py
ACCEPT_KUSTO_EULA=Y .venv/bin/python scripts/run_issue_016_terminal_gemma_preflight.py --config configs/evaluation/issue_016_gemma_terminal_preflight_v1.json --kusto-config configs/backends/kusto.toml --run-id issue-016-v4-gemma-terminal-preflight-v1
.venv/bin/python scripts/build_issue_016_preregistration_v4.py --check
.venv/bin/python scripts/validate_issue_016_preregistration_v4.py
.venv/bin/python -m ruff format --check src tests scripts
.venv/bin/python -m ruff check src tests scripts
.venv/bin/python -m mypy
.venv/bin/python -m pytest -q
git diff --check
git status --short
```

Expected observable outcomes are terminal-valid abstention parity, null
selection on every all-failure family, full diagnostic retention, exact
reload/recomputation, no protected opens, deterministic v4 bytes, and an empty
final worktree. These are planned outcomes until commands are actually run.

## Progress

- [x] 2026-07-19: Verified clean baseline at commit `cfbfb50` and inspected
  Issue 016, protocol, Gemma provider, GPU, and local dependency prerequisites.
- [x] 2026-07-19: Created this successor ExecPlan before implementation edits.
- [x] 2026-07-19: Implemented versioned terminal-validity, neutral mixed-form
  selection, nullable all-failure disposition, diagnostic retention, and
  three fixed sensitivity references without modifying v1.
- [x] 2026-07-19: Added raw-first train-prompt preflight orchestration, exact
  stack/config bindings, a rate-family-only native fixture, and unit/native
  tests. Focused old/new selector tests passed (`21 passed`); successor unit
  and preflight tests passed (`15 passed`); all non-integration tests passed
  (`510 passed`); the new native fixture test passed (`1 passed`).
- [x] 2026-07-19: Ran the actual base-Gemma/Kusto preflight from clean commit
  `06be01996db3eb369fd7832b4b8ac14a232666b1`. Four raw responses were
  recorded and reloaded before parsing/execution; all four parsed and executed
  the same query hash. Candidate 1 was selected without behavioral scoring.
- [x] 2026-07-19: Generated and deterministically validated candidate v4, its
  complete 71-change semantic diff, and an unfilled review request. The
  validator opened no protected artifact and left science unauthorized.
- [x] 2026-07-19: Synchronized D-044, the backlog, and protocol/engineering
  documentation. Repository-wide formatting, linting, and typing passed; all
  non-integration tests passed (`520 passed`), focused provider/selector/v4
  checks passed (`26 passed`), and the complete Kusto suite passed (`8
  passed`). Both v3 and v4 deterministic build/validation commands passed with
  no protected artifact opens. The successor artifacts and documentation were
  committed, and the final worktree audit was clean.

## Discoveries and surprises

- The RTX 5090 and optional model stack are available locally; an actual 12B
  base-model generation preflight is technically feasible rather than a
  documentation-only gate.
- Candidate v3 and D-043 explicitly encode query availability as a positive
  rank component, confirming that a versioned protocol successor is required
  rather than an in-place documentation correction.
- A set-level rule is required to avoid non-transitive pairwise comparisons:
  mixed query/abstention terminal-valid sets use candidate number for the
  whole valid set, while query complexity is used only when every
  terminal-valid candidate is a query.

## Decision log

- Preserve all v1 selector code/config behavior needed to validate historical
  v3 and add schema/policy version 2 for the corrected protocol.
- Use neutral candidate-number ordering between valid response forms; do not
  invent an operational heuristic after observing model output.
- Use the lexicographically first approved feedback-conditioned train row
  (`compiled-preference-43a3f8523d679864f165`) for the preflight. This choice
  is committed before generation and cannot depend on observed model output.
- Commit selector/preflight source before the actual provider run so the run
  can bind a clean source commit and tree.

## Outcomes and retrospective

The terminal-valid selector now treats executable KQL and well-formed
abstention as equally valid response forms. All-failure runs produce no
operational candidate/query while preserving complete diagnostics. The actual
preflight attestation file/payload hashes are
`8f1f9861844351866e6da3db0a93e7a76148a9722a97371853cdf1bedd7b7e03` /
`4a015171425666e4ff57d1502e011949c2feecac2014ea3df9f8a94d4021059e`.

Candidate v4 file/payload hashes are
`992894e88b699f7fb5e6bdcd32bb25e7e5969e572c64355a885f8149632ab035` /
`38ae90ea5ca8c13327429f7be97560b6bcf6f5a6b1556672d58eac573fe0cbde`.
The complete diff file/payload hashes are
`99f3a45feb3f479624477da56caf06558d68535dd194a1b8fdb523a47a4a0be6` /
`2f6a5b9654c043e53697d786b9e03426995176d2e452f7f733120002542f3e7c`;
the review-request file/payload hashes are
`0258c0ccaf6e0c8e4476e5a439439c797640d9df0231994c82917dfeec0e32d6` /
`589bcff3e8ec3d75bd365e0bdfa6a0eac26729a728f529bf68762ac890d47b48`.

The preflight is engineering-only and does not establish behavioral
correctness or research performance. Preregistration v4 human approval and the
later two-person final-test ceremony remain separate gates.

Actual validation commands completed in this work unit:

- `make PYTHON=.venv/bin/python format-check` — passed, 231 files formatted;
- `make PYTHON=.venv/bin/python lint` — passed;
- `make PYTHON=.venv/bin/python typecheck` — passed, 211 source files;
- `.venv/bin/pytest -q -m 'not integration'` — `520 passed`;
- focused provider/selector/v4 tests — `26 passed`;
- `ACCEPT_KUSTO_EULA=Y make PYTHON=.venv/bin/python test-integration` —
  `8 passed`;
- v4 build/check and validator — passed with file/payload SHA-256 values above
  and no protected opens;
- historical v3 build/check and validator — passed with unchanged hashes and
  no protected opens.
