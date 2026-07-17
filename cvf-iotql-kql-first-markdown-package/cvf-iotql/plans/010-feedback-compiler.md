# Compile Reviewed Feedback into Leakage-Safe Training Records

**Issue or milestone:** 010 — Feedback compiler
**Status:** Complete
**Owner:** Codex
**Created:** 2026-07-17
**Last updated:** 2026-07-17

## Purpose and user-visible outcome

Implement a deterministic, Docker-independent compiler that converts the
release-ready Issue 009 feedback catalog into typed SFT, preference, transfer,
and preservation records. A researcher can run one CLI or Make target to write
strict JSONL records plus a machine-readable manifest, reload both through the
same schemas, and audit review eligibility, split isolation, duplicates, and
model-visible leakage before any model code sees the dataset.

## Background and repository context

Issue 009 completed the human gate in
`data/annotations/pilot-feedback-review-state-v2-r2.json`. Its seven reviewed
episodes cover six oracle-supported mutation families and one QD-07
abstention. QD-08 is explicitly deferred to issue 022 and must produce no
record. `cvf_iotql.feedback.evaluate_feedback_catalog` and
`resolve_requested_mutations` already provide the fail-closed policy and
coverage boundary.

Canonical source KQL and deterministic behaviorally defective KQL are owned by
`cvf_iotql.query_fixtures` and `cvf_iotql.mutations`. Public active,
non-applicable, and malicious-preservation contexts are owned by
`cvf_iotql.feedback.contexts`. Private hidden outcomes and native result rows
remain evaluator-only and may be retained as opaque provenance hashes but may
not enter prompts or targets.

The pilot has three source-query scenario families. This plan defines their
first compiler split before model training or final model-output inspection:
device-rate aggregation is train, state-dependent temperature is validation,
and missing-telemetry-versus-zero is test. Every derivative of one seed and
every source-query scenario family remains in exactly one split.

## Scope

- Add typed, discriminated schemas for SFT, preference, transfer, preservation,
  source-feedback, prompt, output, provenance, audit, and manifest records.
- Add a frozen compiler configuration with explicit scenario-family splits and
  requested mutation coverage including the QD-08 deferral.
- Compile SFT, preference, and preservation records for every release-eligible
  seed and compile feedback-free transfer records after semantic deduplication.
- Reconstruct accepted and defective KQL only from hash-pinned canonical
  fixtures and deterministic mutation provenance.
- Emit deterministic JSONL plus a manifest with content hashes and counts by
  record type, source scenario, mutation code, and split.
- Add exact/normalized/approximate duplicate checks, protected-group split
  checks, source-feedback link checks, and model-visible private-content checks.
- Add a CLI and Make target that write generated compiler output under an
  ignored local data directory.

## Non-goals

- No tokenizer, model provider, SFT trainer, preference trainer, DPO, RAG, or
  model invocation.
- No arbitrary KQL generation or mutation composition.
- No private anomaly labels, final-test outcomes, native result rows, or
  evaluator judgments in model-visible prompts.
- No syntax-repair examples. Rejected outputs in this issue remain valid native
  KQL and are rejected for reviewed behavioral reasons.
- No QD-08 record before issue 022 completes its oracle and human review.

## Research-integrity and safety analysis

- **Hidden-label exposure:** prompts and outputs are built only from public
  feedback, public contexts, schema identity, and native KQL. Audits reject
  hidden-label terms, private paths, final-test fields, and concrete hidden
  interval identifiers in model-visible fields.
- **Split leakage:** split assignment is by source fixture scenario family.
  Seed episode, source fixture, scenario family, and mutation protected-group
  IDs are audited so derivatives cannot cross splits.
- **Duplicate leakage:** exact record hashes, normalized query/context
  signatures, and token-set similarity are checked across protected splits.
- **Temporal leakage:** every prompt carries the half-open EventTime contract
  and `IngestionTime <= analysis_end` availability cutoff without concrete
  private timestamps.
- **Rejected-output integrity:** applicable rejections reproduce the reviewed
  deterministic defect. Preservation rejections import the correction into a
  reviewed non-applicable near twin. Both remain syntactically valid KQL.
- **Live-system risk:** compilation is pure local transformation of committed
  synthetic fixtures and never contacts Kusto or another service.
- **Reproducibility:** config, source catalog, policy, episodes, feedback,
  queries, records, splits, and output bytes are hash-bound.

## Proposed design

### Record construction

Each approved seed first produces four candidate records in one protected
split:

1. **SFT:** applicable-context defective query plus source feedback; target is
   the accepted query or reviewed abstention.
2. **Preference:** the same prompt and chosen output; rejected output is the
   syntactically valid deterministic mutation or unsafe non-abstaining answer.
3. **Transfer:** malicious-preservation context with source feedback omitted
   from the model prompt; target applies the reviewed behavior while metadata
   retains immutable source-feedback provenance.
4. **Preservation:** non-applicable near-twin context with source feedback;
   chosen preserves the context-appropriate input behavior and rejected imports
   the correction outside its approved scope. The record explicitly references
   `source_feedback_episode_id`.

The record metadata preserves the exact source feedback fields, original draft
provenance/confidence/status, human review IDs and approved confidence, source
episode ID/hash, query/mutation hashes, public evidence, active/missing context,
and opaque native-evidence bindings. Only the prompt subobject is model-visible.

Candidate transfer records are deduplicated by exact model-visible semantics.
The QD-07 correction and missing-state abstention seeds have the same source
query, deterministic defect, malicious-preservation context, chosen output,
and rejected output after feedback is omitted. The compiler retains the first
catalog-ordered transfer and does not add artificial metadata to make the
second copy look different. Both seeds still contribute SFT, preference, and
preservation records.

### Split policy

The frozen pilot mapping is:

| Source scenario family | Split |
|---|---|
| `device_rate_fleet_aggregation` | `train` |
| `state_dependent_temperature` | `validation` |
| `missing_telemetry_vs_zero` | `test` |

The source fixture scenario, rather than a row or generated variant, determines
membership. The missing-state QD-07 abstention therefore remains with the
state-dependent source family.

### Artifacts and manifest

`compile-feedback` writes `records.jsonl` and `manifest.json` atomically under
`data/compiled/<dataset-id>/` by default. The manifest binds compiler config,
catalog, policy, split policy, requested-code resolutions, record-byte hash,
and counts by record type, source scenario, mutation, and split. Runtime
timestamps are excluded from deterministic content.

## Implementation sequence

### Step 1 — Freeze configuration and typed schemas

Files:

- `configs/feedback/compiler-pilot.toml`
- `src/cvf_iotql/compiler/models.py`
- `src/cvf_iotql/compiler/config.py`

Behavior:

- Strictly load the pinned catalog/policy hashes, requested codes, record
  types, split mapping, and duplicate threshold.
- Validate every record and manifest invariant at construction and parsing.

Tests:

- Configuration rejects unknown fields and incomplete split mappings.
- Every record type and manifest round-trips losslessly.

Exit condition: malformed or ambiguous configuration and schema payloads fail
with stable compiler errors.

### Step 2 — Compile deterministic records

Files:

- `src/cvf_iotql/compiler/compiler.py`
- `src/cvf_iotql/compiler/serialization.py`

Behavior:

- Require machine-valid, release-eligible episodes under the exact configured
  catalog and feedback policy.
- Resolve approved and deferred mutation coverage fail-closed.
- Reproduce canonical chosen and deterministic behaviorally wrong rejected KQL
  and verify all query hashes and policy validity.
- Preserve all source metadata and assign every derivative to its protected
  scenario split.

Tests:

- Unreviewed, one-review, low-confidence, incomplete, stale, and unknown-code
  inputs fail.
- Rejected outputs are valid KQL, differ behaviorally for a declared reason,
  and never consist only of syntax damage.
- QD-08 is manifest-visible as deferred and produces zero records.

Exit condition: the release-ready pilot compiles deterministically and every
ineligible variant fails before emitting output.

### Step 3 — Add leakage, duplicate, and split audits

Files:

- `src/cvf_iotql/compiler/audit.py`
- `tests/unit/test_compiler_audit.py`

Behavior:

- Audit model-visible private terms, exact duplicates, normalized
  query/context duplicates, approximate cross-split similarity, protected
  groups, preservation source links, and valid rejected outputs.

Tests:

- Intentionally contaminated hidden-label, duplicate, near-duplicate, and
  cross-split fixtures fail with the expected issue codes.

Exit condition: clean output passes with zero audit findings and each
contamination is independently detected.

### Step 4 — Write artifacts and expose local commands

Files:

- `src/cvf_iotql/compiler/artifacts.py`
- `src/cvf_iotql/compiler/__init__.py`
- `src/cvf_iotql/cli.py`
- `Makefile`
- `.gitignore`
- `data/README.md`

Behavior:

- Write deterministic records and manifest, reload both, and refuse unsafe
  output roots or inconsistent existing artifacts.
- Report only actual IDs, hashes, and counts; do not report model results.

Tests:

- CLI and artifact tests compile into temporary directories and verify exact
  reload and manifest counts.

Exit condition: a clean local command creates auditable compiler artifacts
without Docker, Kusto, or external services.

### Step 5 — Synchronize protocol and milestone documentation

Files:

- `BACKLOG.md`
- `DECISION_LOG.md`
- `README.md`
- `docs/DATA_AND_SCHEMAS.md`
- `docs/ENGINEERING_PLAN.md`
- this ExecPlan

Behavior:

- Record the first split policy, explicitly state that no model training occurs,
  and report actual validation evidence and limitations.

Exit condition: documentation matches the implemented schemas, counts, split
policy, deferrals, and command behavior.

## Validation plan

```bash
make PYTHON=.venv/bin/python format-check
make PYTHON=.venv/bin/python lint
make PYTHON=.venv/bin/python typecheck
make PYTHON=.venv/bin/python test
make PYTHON=.venv/bin/python validate-feedback
make PYTHON=.venv/bin/python compile-feedback COMPILED_ROOT=<temporary-directory>
.venv/bin/python -m pip check
git diff --check
```

Expected observable outcomes:

- All Docker-independent unit tests pass, including contaminated leakage cases.
- Feedback validation remains 7 machine-valid and 7 release-ready episodes.
- Compilation writes records and a manifest that reload exactly and pass audit.
- Manifest dimensions sum to the exact record count and QD-08 is deferred with
  no record.
- No generated compiler output remains in the repository worktree.

## Progress

- [x] 2026-07-17: Read repository instructions, protocol, schemas, evaluation
  plan, decisions, issue 010 backlog, release policy, reviewed catalog, query
  fixtures, mutation engine, and feedback quality gates.
- [x] 2026-07-17: Created this ExecPlan before Issue 010 implementation.
- [x] 2026-07-17: Ran the clean baseline: format check reported 94 files
  formatted, Ruff passed, mypy passed 91 source files, 253 unit tests passed,
  feedback validation reported 7/7 machine-valid and release-ready episodes,
  `pip check` passed, and `git diff --check` passed.
- [x] 2026-07-17: Implemented strict configuration and typed
  record/source-feedback/prompt/output/provenance/manifest schemas.
- [x] 2026-07-17: Implemented deterministic compilation, fail-closed policy
  eligibility, canonical mutation reconstruction, and behavioral rejects.
- [x] 2026-07-17: Implemented model-visible leakage, duplicate,
  exact/approximate cross-split, protected-group, source-link, and KQL audits.
- [x] 2026-07-17: Added atomic local artifacts, strict reload, CLI/Make entry
  points, ignored output root, and 19 focused tests; all 19 passed.
- [x] 2026-07-17: Synchronized backlog, schema, protocol, engineering, review,
  README, data-layout, decision, and ExecPlan documentation.
- [x] 2026-07-17: Ran final validation: 106 Python files passed format check,
  Ruff lint passed, strict mypy passed 103 source files, and all 272 unit tests
  passed. Feedback validation remained 7/7 machine-valid and release-ready;
  `pip check` and `git diff --check` passed.
- [x] 2026-07-17: Ran the real Make-based compiler smoke into a temporary
  directory. It wrote and reloaded 27 JSONL records, reported seven source
  episodes and QD-08 deferred, and produced records SHA-256
  `e6c39ca8ecd3f2a5d05c1ec046efe3bfb35c4350e935fc9ef461d51056951b79`.
  The temporary directory was removed and no generated dataset remains in the
  worktree.

## Discoveries and surprises

- The reviewed catalog deliberately retains draft confidence `0.4`; compiler
  eligibility must use the human-approved attestation confidence enforced by
  the release report, while preserving both values in provenance.
- The QD-07 abstention active context has a distinct context family, but its
  canonical source belongs to `state_dependent_temperature`. Source-fixture
  scenario is therefore the stable protected split key.
- The QD-07 correction and abstention seeds compile to an identical
  feedback-free transfer prompt/chosen/rejected triple. The duplicate audit
  caught this on the first compiler run. Retaining both would inflate transfer
  counts without adding supervision, so the compiler deterministically keeps
  the first and emits 27 records rather than 28.

## Decision log

- 2026-07-17: Compile four candidates per seed, then collapse exact
  feedback-free transfer duplicates. Every seed retains SFT, preference, and
  preservation coverage; the QD-07 abstention seed has no duplicate transfer.
- 2026-07-17: Use reviewed deterministic mutations as rejected outputs instead
  of fabricating malformed KQL.
- 2026-07-17: Freeze the first pilot compiler split by source scenario family;
  record the cross-issue decision in `DECISION_LOG.md` before completion.
- 2026-07-17: Keep source feedback in record metadata for every mode, include it
  in immediate/preference/preservation prompts, and omit it only from transfer
  prompts.
- 2026-07-17: Record the frozen scenario split as D-022. It was selected before
  model training or final model-output inspection and is an engineering pilot,
  not an effectiveness result.

## Outcomes and retrospective

Implementation and local validation are complete. The compiler emits 27
records with dimension counts: record type
`sft=7`, `preference=7`, `transfer=6`, `preservation=7`; scenario/split
`device_rate_fleet_aggregation/train=12`,
`state_dependent_temperature/validation=11`, and
`missing_telemetry_vs_zero/test=4`; mutation `QD-01=4`, `QD-02=4`, `QD-05=4`,
`QD-07=7`, `QD-09=4`, and `QD-10=4`. QD-08 is present only as a deferred
resolution. No model, adapter, or experiment result was produced.

The final repository-wide unit run passed 272 tests. The Make-based smoke
confirmed the manifest and exact JSONL line count independently of the unit
fixture paths. The dataset is intentionally small and imbalanced, the static
KQL policy is not a general parser, and downstream training/model-provider work
remains out of scope. Rejected queries are nevertheless reconstructed from
hash-pinned, native-evidenced canonical mutations rather than fabricated
syntax failures.
