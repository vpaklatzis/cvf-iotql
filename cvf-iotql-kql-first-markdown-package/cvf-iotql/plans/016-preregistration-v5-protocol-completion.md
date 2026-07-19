# Issue 016 Preregistration Candidate v5 Protocol Completion

**Issue or milestone:** 016 — Candidate execution and reranking protocol successor
**Status:** Completed
**Owner:** analyst-vpaklatzis-01 and Codex
**Created:** 2026-07-19
**Last updated:** 2026-07-19

## Purpose and user-visible outcome

Publish a narrow preregistration candidate v5 that completes the all-failed
run contract, behavior-aware-selector prohibitions, candidate custody
diagnostics, and reproducibility scope without changing the accepted Issue 016
selector implementation or any frozen scientific setting. Produce a detached
successor attestation by deriving candidate statistics from the immutable
Gemma preflight outputs. Candidate v5 remains unauthorized pending exact human
review; this work performs no model training, real-model replay, validation
selection, or final-test access.

## Historical custody boundary

The following committed artifacts are immutable inputs and must remain
byte-identical:

- preregistration v4 file SHA-256
  `992894e88b699f7fb5e6bdcd32bb25e7e5969e572c64355a885f8149632ab035`;
- v3-to-v4 diff SHA-256
  `99f3a45feb3f479624477da56caf06558d68535dd194a1b8fdb523a47a4a0be6`;
- v4 review request SHA-256
  `0258c0ccaf6e0c8e4476e5a439439c797640d9df0231994c82917dfeec0e32d6`;
- original preflight attestation SHA-256
  `8f1f9861844351866e6da3db0a93e7a76148a9722a97371853cdf1bedd7b7e03`;
- preflight custody SHA-256
  `37528b279ae554c9e4a348fb1cbd929e8d9a36b3456d2c825031fff4f49e07fc`;
- preflight run manifest SHA-256
  `e17606a7eca18eb111757751992913a053f2e79dd57f72f4d8199f0576e3348a`;
- terminal selection SHA-256
  `3e317ca2235b93c192bb080f5dbbfcb89b8fb812a596c309ad579ce27452f795`.

The v4 builder binds hashes of the existing terminal selector, evaluator,
Gemma provider, parsing, preflight, and v4 builder modules. V5 therefore uses
additive versioned modules and does not edit any v4-bound source file.

## Scope

- Add a typed, versioned candidate-diagnostics schema and deterministic
  derivation from complete run and terminal-selection records.
- Add a strict behavior-aware-selector use policy and runtime guard covering
  seed reporting, final-test repair/replacement, and all previously prohibited
  scientific uses.
- Materialize a successor engineering-only preflight-statistics attestation
  solely from preserved raw, run, selection, custody, and v1 attestation
  artifacts.
- Publish deterministic v5 protocol, complete v4-to-v5 semantic diff, and an
  unfilled detached review request.
- Bind exact stored-artifact replay requirements while explicitly declining a
  byte-identical real-model regeneration guarantee.
- Update protocol, data/schema, decision, backlog, and engineering docs.

## Non-goals

- No scientific training, checkpoint selection, validation selection,
  real-model generation or replay, final-test opening, behavioral scoring,
  protocol approval, or performance claim.
- No change to model/tokenizer revisions, grouped splits, prompt/projection
  artifacts, methods/objectives, metrics, seeds, generation budget,
  terminal-validity logic, label-blind order, checkpoint selection, or
  final-test ceremony.
- No mutation of any historical preregistration, diff, review, preflight,
  output, adapter, or smoke artifact.

## Design

### Candidate diagnostics

The schema records configured/provider/parsed/query/terminal/invalid counts;
duplicate raw and query digest groups; and candidate 1, first terminal-valid,
and primary-selected identities. Each candidate identity binds candidate
number, seed, request ID, immutable raw hash when available, query hash when
available, terminal kind, and environment identity. Validation recomputes all
counts and groups from the complete preserved records and rejects mismatches.
The diagnostics are descriptive custody metadata only and cannot enter model
prompts or the selector.

### Behavior-aware use policy

A separate machine-readable policy permits only train/validation engineering
diagnostics and rejects final-test candidate selection, scientific checkpoint
selection, early stopping, hyperparameter selection, reported-seed selection,
seed suppression, final-test repair, final-test replacement, and post-hoc
candidate substitution. All preregistered seeds must be reported.

### Reproducibility scope

V5 requires byte-exact reload of stored raw artifacts and exact recomputation
of selection from those artifacts. Provider seed arguments, candidate number,
request ID, environment identity, and immutable hashes are recorded. GPU/model
regeneration may be nondeterministic, cannot replace original provider
outputs, and is not an approval criterion. Deterministic provider-double tests
continue to verify seed forwarding.

## Implementation sequence

1. Snapshot all historical artifact hashes and v4-bound source paths.
2. Add this ExecPlan before implementation.
3. Add candidate-diagnostics and selector-use-policy schemas with strict
   validation and runtime tests.
4. Derive and materialize the successor preflight-statistics attestation from
   preserved artifacts without invoking a provider or opening protected data.
5. Build v5 by copying validated v4 and changing only the protocol-completion
   fields requested for this successor.
6. Generate the complete semantic diff and unfilled review request.
7. Synchronize documentation and deterministic Make targets.
8. Run focused, schema, integrity, formatting, linting, typing, unit, and
   deterministic artifact checks; verify historical hashes and a clean
   committed worktree.

## Progress

- [x] Read repository instructions, plans, protocol, schemas, evaluation plan,
  backlog, and decision log.
- [x] Snapshot immutable v4 and preflight hashes.
- [x] Identify and preserve every v4-bound implementation file.
- [x] Create this ExecPlan before implementation.
- [x] Implement diagnostics and prohibited-use runtime contracts.
- [x] Materialize successor preflight-statistics attestation.
- [x] Generate and validate v5, semantic diff, and review request.
- [x] Synchronize documentation.
- [x] Run all relevant validation and commit the completed successor.
- [x] Record the exact human approval in a detached v1 sidecar without editing
  any reviewed artifact.
- [x] Add fail-closed content and Git-custody validation plus negative tests.
- [x] Commit the detached approval and rerun the validator in committed mode.

## Decisions

- Use additive versioned modules because editing a v4-bound module would make
  the committed v4 builder non-reproducible.
- Treat candidate numbers as zero-based internally, while the sensitivity
  identity named `candidate_1` means candidate number zero, matching existing
  Issue 016 records.
- Derive preflight statistics only from immutable stored artifacts. Do not
  invoke Gemma to populate or confirm statistics.
- Preserve the v4 final-test opening procedure exactly because v5 is limited to
  run-schema and protocol-completeness changes.
- Validate the approval through an additive script rather than changing the
  v5-bound `Makefile`; changing that file would invalidate the reviewed v5
  source-hash contract.
- Treat content-only validation as non-authorizing. Scientific training becomes
  authorized only after the exact sidecar is committed at `HEAD`, descends from
  the reviewed source commit, and the worktree is clean.

## Validation evidence

Commands actually run from the repository root on 2026-07-19:

- `.venv/bin/python -m pytest -q tests/unit/test_candidate_diagnostics.py
  tests/unit/test_selector_custody.py
  tests/unit/test_issue016_preflight_statistics.py
  tests/unit/test_issue_016_preregistration_v5.py
  tests/unit/test_terminal_candidate_reranking.py
  tests/unit/test_issue016_gemma_preflight.py
  tests/unit/test_issue_016_preregistration_v4.py` — passed; 59 focused tests
  before the final protected-open test was added. The v5-only file then passed
  nine tests, and the complete suite below includes the final test set.
- `make PYTHON=.venv/bin/python format-check` — passed; 243 files formatted.
- `make PYTHON=.venv/bin/python lint` — passed.
- `make PYTHON=.venv/bin/python typecheck` — passed; no issues in 219 source
  files.
- `make PYTHON=.venv/bin/python test` — passed; 555 unit tests.
- `.venv/bin/python -m pytest -q` — passed; 555 tests in 5.57 seconds.
- `make PYTHON=.venv/bin/python check-issue-016-preflight-statistics` and
  `validate-issue-016-preflight-statistics` — passed; file/payload SHA-256
  `3b45979d5b02dbdfa541e67c62c6184ddf43f0cddc2fd9d1a068fbe58d7a3b24` /
  `23896013389989bae7e80738ea3d3c04383a6c5673c8701c3134ac2b568160f9`,
  no provider invocation, no replay, and no protected opens.
- `make PYTHON=.venv/bin/python check-issue-016-preregistration` and
  `validate-issue-016-preregistration` — passed; v5 file/payload SHA-256
  `353e3d0bb501e2cad696e06f13bef03b12ea5136738e76e63202f54e2ba7d1c5` /
  `5353aeb07be4ab11dbad064fcc1b49933dda773a5a78d344fd90241b980f7973`,
  `scientific_run_authorized=false`, `final_test_opened=false`, and no
  protected opens.
- `make PYTHON=.venv/bin/python check-issue-016-preregistration-v4` and
  `validate-issue-016-preregistration-v4` — passed; historical v4, diff, and
  review request reproduced exactly.
- `sha256sum` over v4, its diff/review request, original preflight
  attestation/custody/run/selection, successor attestation, v5 artifacts, and
  selector custody config — every observed digest matched its bound value.
- A direct v4/v5 comparison asserted unchanged model, split, feedback,
  prompts, training, evaluation, seeds, generation, checkpoint selection,
  early stopping, historical checkpoint, final-test ceremony, and claim-scope
  objects. It also reconfirmed four candidates, seeds 16001–16004,
  temperature 0.2, top-p 0.95, 768 output tokens, zero retries, and zero
  repairs.

No Kusto command, model-provider command, real-model replay, model training,
validation selection, or final-test evaluation was run for this protocol-only
successor.

Detached-approval work on 2026-07-19 additionally ran:

- `.venv/bin/python scripts/validate_issue_016_preregistration_approval.py
  --allow-uncommitted` — passed content and source-commit custody validation;
  reported `approval_record_committed=false`,
  `scientific_training_authorized=false`, final-test access false, and no
  protected opens.
- `.venv/bin/python -m pytest -q
  tests/unit/test_issue_016_preregistration_approval.py` — passed; six tests.
- focused Ruff lint and format checks over the approval module, CLI, and tests
  — passed after formatting.
- `make PYTHON=.venv/bin/python format-check`, `lint`, `typecheck`, and `test`
  — passed; format covered 246 files, mypy covered 221 source files, and pytest
  collected 561 unit tests.
- `make PYTHON=.venv/bin/python check-issue-016-preregistration`,
  `validate-issue-016-preregistration`,
  `check-issue-016-preflight-statistics`, and
  `validate-issue-016-preflight-statistics` — passed with the reviewed v5,
  diff, request, and successor-attestation hashes unchanged and no protected
  opens.
- `.venv/bin/python scripts/validate_issue_016_preregistration_approval.py`
  after committing the sidecar — passed; reported
  `approval_record_committed=true`, `scientific_training_authorized=true`,
  `final_test_access_authorized=false`, and `protected_artifact_opens=[]`.

## Remaining risks

- The engineering preflight used one train-family prompt and produced four
  distinct raw hashes but one unique parsed query hash. This is custody
  evidence, not a quality or diversity result.
- No real-model replay is planned; GPU/model regeneration is not expected to
  be byte-deterministic and cannot replace the immutable outputs.
- Final-test opening remains a separate two-person ceremony after scientific
  training and frozen checkpoint selection.

## Outcome

Candidate v5, its complete 20-change semantic diff, unfilled review request,
selector-use policy, typed candidate diagnostics, and successor preflight
statistics are deterministic and committed. The original preflight records
four distinct raw responses and one unique parsed query. This is engineering
custody evidence only. The exact human approval is now represented by a
detached sidecar that is committed and validated against the reviewed source
commit/tree. The scientific-training gate is open under the exact v5 protocol.
Final-test access remains a later independent two-person ceremony.
