# Issue 015 Operational-Prompt Review Successor

**Issue or milestone:** 015H / pre-experiment prompt-contract remediation  
**Status:** Closed; exact successor approvals recorded and custody-validated  
**Owner:** analyst-vpaklatzis-01 and Codex  
**Created:** 2026-07-18  
**Last updated:** 2026-07-18

## Purpose and user-visible outcome

Create a successor prompt compiler and human-review packet that removes
construction-role leakage from the nine frozen train-framework prompts while
preserving the protocol's feedback-free transfer condition. The successor will
make prompt contracts explicit, render neutral operational tasks, prove exact
feedback projection binding where feedback is required, and publish a
machine-readable split/principle coverage matrix without changing split
membership.

The existing operational projection and
`issue-015-operational-projection-review-packet-v1.json` remain immutable. A
new sidecar records that the old packet is a rejected historical review
candidate. No model training, validation selection, protected final-test read,
or scientific evaluation is authorized by this plan.

## Background and repository context

D-035 through D-040 classify every Issue 013–015, remediation, and gate-closure
adapter as historical- or engineering-only. The v1 packet correctly preserved
the approved seven-record operational projection, but its train prompt section
rendered raw scenario-family values such as
`hourly_batch_reporting_near_twin`. Six rows include operational analyst
feedback; three compiled-transfer rows intentionally omit it. Treating all
nine rows as feedback-conditioned would erase the experimental distinction
between immediate/current-feedback behavior and learned feedback transfer.

The frozen Issue 010 split maps `device_rate_fleet_aggregation` to train,
`state_dependent_temperature` to validation, and
`missing_telemetry_vs_zero` to test. This task will not open validation or test
artifacts. Their immutable identities and split coverage are taken only from
the already committed split manifest or custody attestations.

## Scope

- Introduce typed `feedback_conditioned` and `feedback_free_transfer` prompt
  contracts as evaluator-only metadata.
- Render a human-readable `operational_task` and constraints instead of an
  internal scenario-family or case-role identifier.
- Require all five approved operational-feedback fields and exact projection
  binding for feedback-conditioned rows.
- Require feedback absence and neutral, sufficient operational context for
  feedback-free transfer rows.
- Extend semantic and structural lint to reject IDs, hashes, split labels,
  evaluator language, and construction-role metadata in model-visible text.
- Reject identical model-visible prompts with incompatible targets.
- Publish an immutable projection-only review artifact and a separate
  successor prompt-rendering review packet with all nine prompts, bindings,
  lint evidence, split coverage, and the explicit transfer exemption outside
  model text.
- Regenerate only the train-scoped compiled artifact and derived framework
  hashes under new versioned paths.
- Publish a new preregistration candidate and semantic diffs from the prior
  train artifact, prompt packet, and preregistration candidate.
- Synchronize decisions and protocol documentation without modifying frozen
  split membership or historical evidence.

## Non-goals

- No scientific or engineering adapter training, generation, validation-based
  selection, final-test evaluation, or hidden-label behavior scoring.
- No opening or rehashing of validation/test model-input artifacts or
  final-test native evidence.
- No changes to the approved operational projection, evaluator contract,
  feedback catalog, prior packet, preregistration v1, adapter, smoke, or result
  artifact.
- No addition of QD-05, QD-07, or QD-09 to train solely to make prompt coverage
  appear complete.
- No construction-role text in transfer prompts and no feedback injection into
  the transfer condition.

## Research-integrity and safety analysis

- **Experimental condition integrity:** Transfer rows remain feedback-free.
  Contract metadata is stored only beside the prompt for audit and is excluded
  from the serialized model request.
- **Evaluator/model boundary:** The prompt renderer accepts only operational
  task content, public query context, causal-time constraints, and—when the
  contract requires it—the exact approved projection fields. Internal source,
  split, role, mutation, fixture, evidence, and target metadata remain outside
  the rendered prompt.
- **Frozen split custody:** Coverage is reconstructed from the frozen split
  policy and committed public metadata. Training materialization receives the
  existing train artifact explicitly. Validation and test artifacts are not
  opened.
- **Historical preservation:** Existing packet and projection digests are
  checked before and after generation. New artifacts use successor IDs and
  paths; no existing run ID is reused.
- **Claims discipline:** The output is a review candidate and compiler audit,
  not evidence of model quality. All prior checkpoints remain ineligible for
  scientific comparison and warm starts.

## Proposed design

### Row-type-specific prompt contracts

Every successor train record carries one of two evaluator-only contracts:

- `feedback_conditioned`: the prompt must contain exact `diagnosis`,
  `critique`, `apply_when`, `do_not_apply_when`, and `desired_changes` values
  bound to the record's immutable operational-projection source.
- `feedback_free_transfer`: the prompt must contain no `analyst_feedback` or
  constituent feedback field. It must still contain a neutral operational task
  statement, query, schema, observable constraints, and causal-time contract.

The compiler derives the contract from the compiled record type and fails
closed on an unknown combination. Contract values are represented in artifact
and reviewer metadata but never passed to the model renderer.

### Neutral operational tasks

The successor prompt schema replaces rendered `scenario_family` with an
`operational_task` object or string intended for a human operator. Internal
scenario identities remain source metadata only. The known transfer contexts
use neutral tasks equivalent to `hourly_batch_reporting`,
`fleet_capacity_reporting`, and `ingestion_pipeline_health`; no value includes
`near_twin`, `preservation`, `applicable`, or another construction role.

### Structured lint and target consistency

Lint operates on typed prompt payload structure before serialized-text checks.
It verifies the allowlisted model-visible key tree, contract-specific feedback
shape, exact projection hash/field binding, neutral task/constraint presence,
and absence of evaluator metadata. A semantic pass rejects protected concepts
and role-bearing phrases in all model-visible strings. A dataset-level pass
groups identical canonical prompts and fails if their chosen/rejected targets
are incompatible.

### Review and coverage artifacts

The projection-only review artifact binds the unchanged projection and exposes
its seven approved model-visible records independently of prompt rendering.
The prompt packet binds that projection review, the successor train artifact,
all nine rendered prompts, reviewer-only contract/source metadata, semantic
lint findings, and a split/principle coverage matrix. The matrix distinguishes
principles represented in each frozen split from those compiled into the nine
train rows and states whether the pilot supports within-principle transfer,
cross-principle generalization, or both.

## Implementation sequence

### Step 1 — Add prompt contracts and neutral task rendering

Modify the split-artifact/compiler schemas with backward-compatible loading for
historical v1 inputs. Materialize a successor train artifact under a new
dataset/version path, deriving only from the explicit v1 train artifact and
unchanged operational projection.

Exit condition: six rows render exact approved operational feedback, three
transfer rows render no feedback, and no prompt renders scenario or contract
metadata.

### Step 2 — Extend integrity lint and tests

Add contract-aware structural lint, role leakage detection, exact projection
binding, neutral-transfer sufficiency, split-coverage validation, and
duplicate-prompt target consistency checks. Add positive and intentionally
contaminated unit fixtures for every required failure mode.

Exit condition: all seven requested lint behaviors are covered by tests and
fail closed.

### Step 3 — Build successor review artifacts

Create the projection-only review artifact, rejected-v1 status sidecar,
successor prompt packet, coverage matrix, and semantic diff. Builders must be
deterministic and check rather than rewrite existing artifacts unless an
explicit materialization flag targets a new path.

Exit condition: the packet contains exactly nine prompts—six
feedback-conditioned and three feedback-free transfer—and the old packet and
projection hashes are unchanged.

### Step 4 — Regenerate downstream protocol candidates

Publish successor train/framework hashes and preregistration candidate v2.
Carry forward already attested validation/test hashes without opening those
artifacts. Keep scientific authorization false and name all outstanding human
approvals.

Exit condition: v2 protocol validates, binds the successor artifacts, and
retains the frozen methods, metrics, budgets, split policy, and final-test
opening procedure.

### Step 5 — Synchronize records and validate

Update `DECISION_LOG.md`, `BACKLOG.md`, research/engineering documentation, and
this plan. Run focused tests, the complete unit suite, formatting/lint/type
checks, deterministic artifact checks, protected-open auditing, and the
repository clean-worktree check. Native Kusto is not required because no query
or evaluator behavior changes in this task.

Exit condition: actual command outcomes and artifact hashes are recorded; no
protected split or hidden-label artifact was opened; the worktree is clean
after a dedicated commit.

## Progress

- [x] Read repository instructions and governing research/data/evaluation
  protocols.
- [x] Audit the current packet: six feedback-conditioned rows, three
  intentionally feedback-free transfer rows, and three role-bearing scenario
  names.
- [x] Create this ExecPlan before implementation.
- [x] Implement successor schemas, renderer, compiler, and lint.
- [x] Add focused contamination and coverage tests.
- [x] Generate versioned train, projection-review, prompt-review, diff, and
  preregistration artifacts.
- [x] Synchronize decisions and documentation.
- [x] Run formatting, lint, typing, unit, deterministic-build, preregistration,
  immutable-history, and syscall-level protected-open checks.
- [x] Commit the completed change and verify a clean post-commit worktree.
- [x] Record detached human approvals for the exact projection and prompt
  candidates without modifying either reviewed artifact.
- [x] Validate both approval sidecars, reviewer identity, timestamp, reviewed
  hashes, payload hashes, scope, and non-authorization of science/final-test
  access.

## Surprises and discoveries

- The v1 packet's six analyst-feedback objects already match the operational
  projection. The defect is prompt-contract ambiguity and rendered
  construction-role metadata, not altered feedback semantics.
- The three rows without feedback are all compiled-transfer rows, matching the
  protocol's intended transfer condition. Their omission must be documented as
  an exemption, not repaired by injecting feedback.
- Existing semantic-lint output records successful checks but does not encode
  the new row-contract invariants or detect `near_twin` in a rendered scenario
  value.

## Decision log

- Preserve the operational projection unchanged; no semantic correction is
  currently justified.
- Create a successor artifact lineage instead of changing the v1 packet or
  train artifact in place.
- Keep prompt-contract and source-binding metadata evaluator-only.
- Derive split coverage from frozen committed custody metadata and never open
  validation/test artifacts in this task.
- Close 015H only through detached approvals; do not change either immutable
  candidate's `pending_human_review` status in place.

## Validation evidence

Commands actually run from the repository root on 2026-07-18:

- `make PYTHON=.venv/bin/python format-check` — final run passed; 212 files
  already formatted. The first run correctly reported five new files requiring
  formatting before they were formatted.
- `make PYTHON=.venv/bin/python lint` — final run passed. The first run exposed
  one misplaced test assertion/import-order issue, which was corrected.
- `make PYTHON=.venv/bin/python typecheck` — final run passed across 198 source
  files. The first run exposed optional legacy scenario typing and new-test
  annotations, which were corrected without changing artifact semantics.
- `make PYTHON=.venv/bin/python test` and
  `.venv/bin/python -m pytest -q` — passed; 476 unit tests passed in 5.37
  seconds on the concise confirmation run.
- `.venv/bin/python scripts/build_issue_015_prompt_review_successor.py
  --check` — passed against every committed successor byte; reported six
  feedback-conditioned and three feedback-free transfer prompts, no training,
  no protected split opens, and scientific authorization false.
- `.venv/bin/python scripts/validate_issue_015_prompt_preregistration.py` —
  passed; protocol v2 remained a blocked candidate with no protected artifact
  opened by the validator.
- `sha256sum` over the operational projection and rejected v1 packet — matched
  `e104b61e...dddab` and `9654de1f...f83155` respectively.
- `strace -f -e trace=openat ... build_issue_015_prompt_review_successor.py
  --check`, followed by a search for validation/test model inputs, final-test
  paths, evaluation fixtures, and `data/labels/` — the protected-path search
  returned no matches. The positive control recorded opens only for the v1/v2
  train artifacts and unchanged operational projection.

No Kusto integration test was run because this change does not modify KQL,
telemetry, native execution, evaluator behavior, or expected outputs. No model
training or generation command was run.

Detached approval closure, actually run on 2026-07-18:

- `.venv/bin/python scripts/validate_issue_015_human_review_approvals.py` —
  passed. The projection approval file SHA-256 is
  `a5aa00e2bd65ffa4f94fb0e036cd9c08e4b2d22d91156b9133940dfc7dc99055`;
  the prompt approval file SHA-256 is
  `03028bbbd63f57e6d1a0be267435937d6c6aae8b54286cb746591d160227bf08`.
  The validator reported no protected split opens and no scientific-training
  or final-test authorization.
- `.venv/bin/python -m pytest -q
  tests/unit/test_issue_015_human_review_approvals.py` — passed; four tests.

Both approvals bind reviewer `analyst-vpaklatzis-01`, role `SOC Analyst`, and
UTC timestamp `2026-07-18T19:14:16Z`. Reviewer confidence is explicitly
recorded as not stated rather than inferred.

## Outcomes and remaining risks

The v2 train artifact contains twelve records and selects the same nine
framework rows as v1. Among the selected rows, six are feedback-conditioned and
three are feedback-free transfer. All nine remove rendered scenario-family
metadata, retain unchanged query and causal-time semantics, and use neutral
operational tasks. The semantic diff records zero analyst-feedback, query, or
causal-contract changes. The operational projection and v1 packet remain
byte-identical; the latter is rejected only through a separate sidecar.

The frozen split has three train principles (QD-01, QD-02, QD-10), two
validation principles (QD-07, QD-09), and one test principle (QD-05). It
therefore supports a held-out cross-principle generalization measurement, not a
held-out within-principle transfer measurement. This small three-family design
remains an important scientific limitation.

The exact projection-only review candidate SHA-256
`641eb558411a0a406bb71e990149ba5d6201e5bafb9f08eba32e7d5279145489`
and prompt-rendering packet SHA-256
`5d8c7dfff3f752c098c6eabfcac64f4de2758b4f555356567c9c8c47bea46feb`
are now approved through detached, versioned records. This closes 015H; it
does not authorize scientific training, final-test access, a model output, or
a performance claim. Because Issue 016 changes candidate count and selection,
the remaining scientific gate moves to human approval of the exact
post-Issue-016 preregistration candidate, not authorization under superseded
candidate v2.
