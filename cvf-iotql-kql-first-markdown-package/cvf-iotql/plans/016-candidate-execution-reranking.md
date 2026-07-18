# Issue 016 Candidate Execution and Label-Blind Reranking

**Issue or milestone:** 016 — Candidate execution and reranking  
**Status:** Engineering implementation complete; v3 human approval pending  
**Owner:** analyst-vpaklatzis-01 and Codex  
**Created:** 2026-07-18  
**Last updated:** 2026-07-18

## Purpose and user-visible outcome

Implement a bounded best-of-four inference path that records every raw model
response before parsing, executes every parsed non-abstaining KQL candidate
through the existing causal native evaluator, and emits a strict selection
record containing every ranking feature and the complete candidate order. The
primary selector is label-blind: it uses only structured-output validity,
static KQL validity, native execution disposition, and deterministic query
complexity tie-breakers. It never receives result rows, anomaly labels, or
behavioral credit.

Issue 016 also provides a separate engineering-only behavior-aware selector
for train or validation diagnostics. Its evidence must be supplied as an
explicit, hashed record whose source split is train or validation; test-split
evidence is rejected. The final-test inference path remains label-blind.

After the implementation is fixed, publish a new preregistration candidate
that binds the Issue 015 detached approvals and the new generation/reranking
policy. The candidate remains unauthorized until a later, separate human
approval. This task performs no scientific training, model generation,
validation-based checkpoint selection, or final-test access.

## Background and repository context

Issues 011 and 012 already provide one provider interface, strict structured
parsing, immutable raw-first recording, equal method budgets, and native
correctness execution. The baseline runner already iterates a configured
candidate count and retains parse and execution failures, but the frozen pilot
policy allows only one candidate and no selection record exists. Issue 008
defines validity and behavioral evaluation; invalid or non-executable queries
receive no behavioral credit. Issue 015H has now received detached human
approval for the exact operational projection and nine train prompts, but
those approvals expressly do not authorize scientific training or final-test
opening.

`docs/RESEARCH_PROTOCOL.md` permits validity-first ordering by parse success,
execution success, output-schema success, validation behavior, and a
simplicity/bounded-cost tie-breaker. It forbids final-test labels in candidate
selection. `docs/EVALUATION_PLAN.md` requires raw output and retrieval
disposition to be immutable before parsing or execution and forbids returning
native rows to the model or retriever.

## Scope

- Add a strict, versioned four-candidate generation policy without modifying
  the historical one-candidate policy.
- Add typed label-blind and development-only behavior-aware reranking policies.
- Extract one terminal disposition per candidate from a complete baseline run.
- Record parse, output-schema, static-validity, execution, abstention, query
  complexity, optional allowed behavior evidence, rank components, total
  ordering, and selected candidate.
- Bind selection records to the complete source run SHA-256, generation policy,
  native evaluator context, method, case, split, and candidate count.
- Add canonical serialization, immutable local recording, and round-trip
  loading for selection records.
- Reject final-test behavior evidence, mixed or incomplete candidate evidence,
  mismatched query hashes, missing candidates, unsupported policies, and
  selection records that claim labels were model-visible.
- Add deterministic mock-provider tests proving all candidates are recorded and
  executed before reranking and that invalid candidates cannot outrank valid,
  executable candidates.
- Add an optional native-Kusto integration test that uses public synthetic
  train-family queries only and remains clearly marked.
- Publish preregistration candidate v3 only after policy/config/test hashes are
  known; keep `scientific_run_authorized=false` and `final_test_opened=false`.

## Non-goals

- No model training, adapter creation, checkpoint selection, full model
  generation, final-test execution, syntax-repair loop, execution-feedback
  prompting, arbitrary KQL rewriting, or performance benchmarking.
- No query result rows, native timing, hidden interval labels, expected outputs,
  or final-test metrics in the label-blind selector.
- No change to the Issue 015 projection, prompt packet, detached approvals,
  historical manifests, adapters, smokes, or failed diagnostics.
- No claim that best-of-four improves KQL quality; this is an engineering
  mechanics gate.

## Research-integrity and safety analysis

- **Final-test custody:** The primary selector has no label/evaluator interface.
  Behavior evidence is a distinct typed input that rejects `split=test`; the
  final-test procedure must use the label-blind policy.
- **Hidden labels:** Native candidate execution exposes only validation and
  execution dispositions plus request IDs or normalized errors. It does not
  expose rows to the model or selector.
- **Raw-first evidence:** Existing raw recorders complete before parsing and
  native execution. Selection runs only after every configured candidate has a
  terminal recorded attempt.
- **Equal budgets:** All compared methods use the same four candidate seeds,
  retry/repair limits, token ceiling, sampling policy, and native timeout.
- **No benchmark timing:** Complexity uses static query text counts only. No
  emulator or wall-clock timing is recorded as a ranking feature.
- **Failed candidates:** Parse, provider, static-validation, execution, and
  abstention dispositions remain visible in the source run and selection
  feature table.

## Proposed design

### Generation policy

Create `pilot-candidate-rerank-generation-v1` with four candidates, no provider
retries, no syntax repairs, 768 maximum output tokens, thinking disabled, a
30-second correctness timeout, and seeded low-temperature sampling
(`temperature=0.2`, `top_p=0.95`). Candidate seeds remain
`generation_seed + candidate_number`. Four is the smallest bounded default
chosen here that provides more than a pairwise choice while keeping native
engineering execution modest; it is a preregistration candidate value, not yet
an approved scientific setting.

### Label-blind ranking

Rank lexicographically, descending unless noted:

1. parsed structured output;
2. output-schema success;
3. static KQL validity;
4. native execution success;
5. non-abstaining executable query availability;
6. fewer pipe operators, non-empty lines, then characters;
7. lower candidate number.

All rank components are emitted per candidate. The selected candidate may
still be invalid when every candidate fails; its invalid disposition remains
visible and Issue 008 assigns it no behavioral credit.

### Behavior-aware development variant

The optional variant inserts a frozen behavior score after validity/execution
and before complexity. Each score must bind an evaluation record ID and
SHA-256, source split, metric policy, and query SHA-256. Only train and
validation sources are accepted. Scores for all candidates are required, and
test evidence is rejected. This variant is engineering-only and is not the
final-test selector in preregistration candidate v3.

### Selection custody

The selection record includes the source run canonical SHA-256, policy/config
hashes, ordered candidates, selected candidate, all feature rows, allowed
behavior-evidence references, and explicit false flags for final-test label
use, hidden-label model visibility, result-row model visibility, scientific
eligibility, and performance claims.

## Implementation sequence

### Step 1 — Close the Issue 015 review gate

Validate the two detached approval sidecars against the exact projection and
prompt packet hashes. Preserve both reviewed files. Update the 015H plan,
backlog, protocol status, and decision log while keeping scientific
authorization false.

### Step 2 — Add policies and typed selection records

Add the best-of-four generation config, strict reranking config loader, feature,
evidence, decision, and reference models, and canonical serialization.

### Step 3 — Execute and rerank candidates

Compose the existing raw-first baseline runner with the native evaluator and
new selector. Require all configured candidates and terminal attempts before
selection. Add immutable local selection recording.

### Step 4 — Test integrity and native behavior

Cover positive mixed-validity ordering, all-invalid ordering, deterministic
ties, behavior evidence from train/validation, rejected test evidence, query
hash mismatches, raw-before-execute ordering, serialization, and duplicate
write refusal. Add and, where available, run the marked native-Kusto test.

### Step 5 — Regenerate preregistration

Create protocol candidate v3 from v2 without editing v2. Bind both detached
Issue 015 approvals, the Issue 016 generation/reranking policies, source code
and config hashes, candidate count, order, and label-custody rules. Remove the
completed Issue 015 human-review blockers and replace them with an explicit
final-preregistration human-approval blocker. Keep scientific training and
final-test access false.

### Step 6 — Synchronize and validate

Update `BACKLOG.md`, `DECISION_LOG.md`, research/engineering documentation, and
this plan. Run focused tests, formatting, lint, type checking, unit tests,
deterministic config/manifest checks, approval validation, preregistration
validation, and a complete worktree audit. Report any unavailable native
integration prerequisite without claiming it passed.

## Progress

- [x] Read Issue 016 and relevant candidate-selection protocol sections.
- [x] Record and validate both detached Issue 015 human approvals.
- [x] Create this ExecPlan before Issue 016 implementation.
- [x] Close 015H status documentation without authorizing science.
- [x] Implement typed generation/reranking policies and records.
- [x] Implement label-blind and train/validation-only behavior-aware selection.
- [x] Add immutable selection recording and orchestration.
- [x] Add unit and marked integration tests.
- [x] Publish preregistration candidate v3 after Issue 016 hashes are frozen.
- [x] Run and record relevant validation.

## Surprises and discoveries

- The Issue 011/012 runner already generates and natively executes every
  configured candidate; Issue 016 can preserve that raw-first path and add a
  detached selection layer rather than rewrite provider orchestration.
- The historical v1 baseline config deliberately freezes one candidate. A new
  policy ID and file are required; modifying that config would invalidate
  historical manifests.

## Decision log

- Preserve all prior one-candidate policies and artifacts unchanged.
- Use a separate label-blind primary policy and an optional development-only
  behavior-aware policy rather than allowing labels as optional fields in one
  ambiguous selector.
- Keep final-test candidate selection label-blind even though Issue 016 exposes
  a train/validation behavior-aware engineering variant.
- Regenerate preregistration only after implementation hashes are available.
- Use the label-blind policy for final-test inference. Keep the behavior-aware
  selector as a train/validation-only engineering diagnostic and never make it
  an optional final-test code path.

## Validation evidence

Commands actually run from the repository root on 2026-07-18:

- `.venv/bin/python scripts/validate_issue_015_human_review_approvals.py` —
  passed; both exact approvals validated, no protected split was opened, and
  scientific/final-test authorization remained false.
- `.venv/bin/python -m pytest -q
  tests/unit/test_issue_015_human_review_approvals.py` — passed; four tests.
- `.venv/bin/python -m pytest -q tests/unit/test_candidate_reranking.py
  tests/unit/test_issue_015_human_review_approvals.py
  tests/unit/test_baseline_config.py tests/unit/test_baseline_runner.py
  tests/unit/test_baseline_suite.py` — passed; 39 tests.
- `.venv/bin/python -m mypy` over the Issue 016 implementation, builder,
  unit test, and Kusto test files — passed; no issues in eight source files.
- `ACCEPT_KUSTO_EULA=Y .venv/bin/python -m pytest -q
  tests/kusto/test_candidate_reranking.py` — passed; one native test. The test
  initialized and ingested a disposable database from the committed synthetic
  fixture, retained one parse failure and one static validation failure,
  executed both read-only candidates, and selected the simpler executable
  candidate without exposing rows or labels.
- `.venv/bin/python scripts/build_issue_016_preregistration.py --write` —
  wrote three new immutable artifacts, reported four candidates, no model
  generation/training, no final-test opens, and scientific authorization false.
- `.venv/bin/python scripts/build_issue_016_preregistration.py --check` —
  reproduced all three exact artifact bytes.
- `.venv/bin/python scripts/validate_issue_016_preregistration.py` — passed;
  protocol v3 remained an unauthorized candidate with one human-approval
  blocker and no protected artifact opened by the validator.
- `.venv/bin/python -m pytest -q
  tests/unit/test_issue_016_preregistration.py` — passed; four tests.

- `.venv/bin/python -m ruff format --check src tests scripts` — passed; 221
  files already formatted.
- `.venv/bin/python -m ruff check src tests scripts` — passed.
- `.venv/bin/python -m mypy` — passed; no issues in 204 source files.
- `.venv/bin/python -m pytest -q` — passed; 495 unit tests in 5.40 seconds.

## Outcomes and remaining risks

Issue 016 now has strict machine-readable best-of-four run and selection
records. The primary selector is label-blind; the behavior-aware variant is
typed, hash-bound, train/validation-only, and final-test-ineligible. Invalid,
non-executable, abstaining, and parse-failed candidates remain visible, and an
all-failed run cannot claim execution success or behavioral credit. The marked
native test proves evaluator integration on committed synthetic telemetry; it
is not a model-quality or performance result.

Preregistration candidate v3 file SHA-256 is
`cf43d4083b99717414c5b61bca0f7c76e17b5c406941aa42c126c54fa6ef009c`;
its canonical payload SHA-256 is
`b5032e17d5aebd0ebaed3dea4a36706f13021a3156a5b09b9a9de4cd1cd2cd30`.
The v2-to-v3 semantic diff SHA-256 is
`db724229d50ce067230c6a8c8533e3168c990c967e39f216ec9feced135624a5`,
and the pending review-request SHA-256 is
`d05ca62272a68ec7b34cc9e45c5058cc8aa5f69ec60bcbf5f429404016100840`.

The final scientific gate remains human approval of the exact v3 file hash.
Candidate count, sampling, and reranking can materially change inference
behavior, and static simplicity can prefer a semantically weak executable
query. No candidate-specific rule is added to mask that risk. No full model
generation, multi-seed training, validation selection, scientific comparison,
or final-test opening is permitted before approval.
