# Build the Versioned Feedback Annotation Workflow

**Issue or milestone:** 009 — Feedback annotation workflow
**Status:** Active
**Owner:** Codex
**Created:** 2026-07-17
**Last updated:** 2026-07-17

## Purpose and user-visible outcome

Provide a typed, versioned, machine-readable workflow for contextual analyst
feedback. A contributor will be able to validate committed pilot annotation
drafts without Docker, inspect exactly why an episode is or is not eligible for
release, record independent reviews and adjudication, and represent abstention
when missing context makes a safe query target impossible.

The implementation will expose a local `cvf_iotql validate-feedback` command
and Make target. The default validation profile will prove schema, provenance,
catalog cross-reference, scope, evidence, and leakage invariants. A separate
release-ready profile will additionally require human authorship and the frozen
review policy.

A follow-up amendment makes catalog scope explicit so downstream work cannot
interpret an absent mutation as implemented. It records seven episodes across
six oracle-supported mutation families and one QD-07 abstention, carries the
human-approved QD-08 deferral as structured metadata, and provides a reusable
fail-closed resolution gate for Issue 010.

Issue 009 cannot truthfully satisfy the human-review portion merely through
repository automation. The initial committed episodes will therefore be
labelled `llm_draft`, remain in `needs_human_review` status, and be excluded
from training. Their machine-quality checks may pass, but release validation
must fail until qualified humans review or replace the scope text. This gap is
an acceptance blocker, not a reason to weaken the quality gate or fabricate
reviewer identities.

## Background and repository context

`docs/ANNOTATION_GUIDE.md` requires diagnosis, critique, explicit applicability
and counter-scope, desired changes, stable evidence references, confidence,
provenance, and an accepted query or behavior. It also defines independent
review and adjudication and requires ambiguous cases to abstain rather than
guess. `docs/DATA_AND_SCHEMAS.md` defines the broader query-refinement episode
and prohibits hidden labels or final-test outcomes in model-visible inputs.

Issues 006–008 now provide the verifier-backed source material:

- named/hash-pinned known-good KQL fixtures;
- six controlled mutations and diagnoses;
- six feedback principles, each with an applicable case, non-applicable near
  twin, and malicious preservation case;
- native expected-output and private-label evaluation kept outside generated
  queries; and
- validity-first behavior records.

The current `domain.FeedbackEpisode` is an issue-001 placeholder containing
unversioned free-form query text. Issue 009 owns its replacement with immutable
references and review provenance. The `feedback` package is otherwise empty;
training-record compilation remains Issue 010.

D-011 currently proposes human-authored `apply_when` and
`do_not_apply_when`. This issue will accept that decision for release-eligible
pilot records. Existing `FEEDBACK_PRINCIPLES` provide useful repository source
material, but transforming them into JSON through an LLM does not convert them
into human-authored annotations.

## Scope

- Add a strict, hashed pilot feedback policy.
- Replace the feedback placeholder with immutable typed episode, target,
  evidence, provenance, review, and adjudication records.
- Support correction targets and explicit abstention targets without requiring
  a query-after value for abstention.
- Add a strict JSON catalog loader with exact-key checks and canonical hashing.
- Cross-check every correction draft against its named mutation, feedback
  principle, deterministic mutation hash, canonical accepted-query fixture,
  and three public contextual cases.
- Reject hidden-label terms, private label IDs, raw device IDs, credentials,
  precise anomaly timestamps, and unrecognized evidence references in
  model-visible annotation text.
- Distinguish machine-quality success from release/training eligibility.
- Require human-authored scope, frozen confidence, two independent accepting
  reviews, or a resolved adjudication before release.
- Commit one correction draft for each of the six pilot feedback principles
  and one explicit missing-state abstention draft.
- Declare implemented and deferred mutation coverage with redundant episode,
  mutation-family, and abstention counts.
- Fail closed when a downstream-requested mutation has neither a
  release-eligible episode nor an explicit structured deferral.
- Add CLI and Make validation commands plus Docker-independent unit tests.
- Document the review/adjudication workflow and the unresolved human gate.

## Non-goals

- SFT, preference, preservation, transfer, or rejected-record compilation.
- Prompt rendering, model-provider calls, RAG, adapters, or training.
- Creating human approval, agreement statistics, or analyst performance claims.
- Editing canonical KQL, mutation behavior, native expected rows, private
  labels, evaluator policy, or final-study splits.
- Copying hidden label IDs, anomaly boundaries, or raw expected results into
  model-visible annotations.
- Treating draft machine validation as permission to train.
- Generating QD-08 feedback or training records before Issue 022's native
  behavioral oracle and human annotation review are complete.

## Research-integrity and safety analysis

- **Authorship integrity:** `llm_draft` and `human_authored` are distinct enum
  values. Release validation fails closed for drafts when the policy requires
  human-authored scope. No placeholder reviewer ID counts as approval.
- **Hidden-label exposure:** annotation evidence may reference public mutation,
  fixture, and contextual-case IDs only. Private `label-*` IDs and private
  anomaly fields are forbidden in model-visible text.
- **Expected-output integrity:** Issue 006 expected rows are read-only evidence.
  This issue neither rewrites them nor derives target truth from annotation
  prose.
- **Split leakage:** no train/validation/test assignment is introduced. Issue
  010 must assign whole grouped episodes only after annotations are released.
- **Feedback poisoning:** broad exceptions require the named malicious
  preservation case, provenance, confidence, independent review, and explicit
  adjudication on disagreement.
- **Ambiguity:** an abstention target has no corrected query and must state the
  missing or stale context and a reason. The validator rejects a forced query
  target where the episode declares abstention required.
- **Synthetic-only scope:** all references are to committed synthetic fixtures
  and public contextual cases. No live service or external data is used.
- **Reproducibility:** policy and catalog canonical SHA-256 values, source query
  hashes, mutation seeds/hashes, schema versions, and timestamps are recorded.
- **Coverage ambiguity:** explicit implemented/deferred metadata and redundant
  counts prevent absence from being interpreted as implementation. Deferral
  approval does not approve any feedback episode.
- **Deferred-content leakage:** QD-08 remains reportable as deferred but cannot
  produce feedback, prompt, or training content before both Issue 022 gates.

## Proposed design

`configs/feedback/pilot.toml` will freeze policy version 1, minimum release
confidence `0.8`, two independent reviews, human-authored scope, malicious
preservation evidence, and abstention support. The loader will reject unknown
keys and record a canonical resolved hash.

`domain.feedback` will define:

- controlled diagnosis, source, status, target, evidence, and review enums;
- `EvidenceReference` for stable non-private IDs;
- `QueryRevisionReference` with source fixture/hash, mutation seed/hash, and
  optional accepted query fixture/hash;
- `AnnotationTarget` for either corrected-query behavior or abstention;
- `AnnotationProvenance` with source, author ID, policy identity, and UTC time;
- immutable `FeedbackEpisode`, `AnnotationReview`, and `AdjudicationRecord`.

The catalog will contain exact source data, not generated training prompts.
Correction drafts will point from a deterministic mutated query back to the
known-good canonical source fixture. The abstention draft will reference the
missing/stale operating-state near twin and omit an accepted query.

The catalog root will also contain typed coverage metadata. Its implemented
codes must equal the mutation codes represented by episodes; its episode and
abstention counts must equal the records; and implemented/deferred codes must
be disjoint. The frozen pilot deferral is QD-08, issue 022, decision
`adr-defer-qd-08-v1`.

`feedback.quality` will return issue-coded reports with two independent flags:

1. `machine_quality_passed`: structural, cross-reference, evidence, scope,
   abstention, and leakage checks passed.
2. `release_eligible`: machine quality passed and authorship, confidence,
   review, and adjudication policy passed.

The default CLI exits nonzero only for malformed or machine-invalid episodes
and prints the release-ready count. `--require-release-ready` additionally exits
nonzero while any draft lacks human approval. This makes the blocker observable
without breaking ordinary repository tests.

## Implementation sequence

### Step 1 — Freeze policy and typed records

Files:

- `configs/feedback/pilot.toml`
- `src/cvf_iotql/domain/feedback.py`
- `src/cvf_iotql/domain/__init__.py`
- `src/cvf_iotql/feedback/policy.py`
- `DECISION_LOG.md`

Behavior:

- Strictly validate every identifier, UTC timestamp, digest, enum, target
  invariant, review link, and adjudication link.
- Accept D-011 for release-ready records while preserving draft provenance.

Tests:

- Valid correction/abstention records, malformed target combinations, unknown
  policy fields, stable policy hash, and review/adjudication invariants.

Exit condition:

- It is impossible to represent an abstention with a query target or an
  accepted human record without explicit provenance.

### Step 2 — Strict catalog and machine quality checks

Files:

- `src/cvf_iotql/feedback/catalog.py`
- `src/cvf_iotql/feedback/quality.py`
- `src/cvf_iotql/feedback/__init__.py`
- `data/annotations/pilot-feedback-drafts-v1.json`

Behavior:

- Load exact JSON schemas and preserve canonical content hashes.
- Recompute each deterministic mutation and compare its source/output identity.
- Cross-check diagnosis, principle, accepted query, and contextual cases.
- Detect hidden/private/sensitive content and incomplete evidence.
- Compute machine and release gates without silently dropping episodes.
- Validate the exact six-family pilot scope and QD-08 deferral metadata.
- Resolve each downstream-requested mutation to release-eligible episode IDs
  or an explicit deferral, failing closed otherwise.

Tests:

- Complete catalog, modified source/hash, unknown evidence, missing near twin,
  missing preservation, hidden label, duplicate IDs, low confidence, LLM draft,
  review disagreement, adjudicated resolution, explicit abstention, coverage
  mismatch, approved/deferred resolution, and unresolved mutation rejection.

Exit condition:

- All committed drafts pass machine checks and all remain release-ineligible
  for the exact documented human-review reasons.

### Step 3 — CLI, Make target, and documentation

Files:

- `src/cvf_iotql/cli.py`
- `Makefile`
- `tests/unit/test_cli.py`
- `tests/unit/test_feedback_domain.py`
- `tests/unit/test_feedback_catalog.py`
- `tests/unit/test_feedback_quality.py`
- `docs/ANNOTATION_GUIDE.md`
- `data/README.md`
- `README.md`
- `BACKLOG.md`

Behavior:

- `validate-feedback` reports catalog ID/hash, episode, mutation-family, and
  abstention counts, implemented/deferred mutation codes, machine pass count,
  release-ready count, and issue summaries.
- `validate-feedback --require-release-ready` fails with the human-review gap.
- Documentation gives an exact review/adjudication sequence and never labels
  committed drafts as analyst-reviewed.

Tests:

- CLI success for machine validation, CLI failure for release mode, malformed
  catalog diagnostics, Make target invocation, and documentation/schema sync.

Exit condition:

- A clean checkout can reproduce machine validation without Docker or external
  services and can observe the unresolved release blocker with one command.

### Step 4 — Validation and acceptance audit

Commands:

```bash
make PYTHON=.venv/bin/python format
make PYTHON=.venv/bin/python format-check
make PYTHON=.venv/bin/python lint
make PYTHON=.venv/bin/python typecheck
make PYTHON=.venv/bin/python test
make PYTHON=.venv/bin/python validate-feedback
.venv/bin/python -m cvf_iotql validate-feedback --require-release-ready
make PYTHON=.venv/bin/python validate-data
.venv/bin/python -m pip check
git diff --check
```

Expected observable outcomes:

- Static checks and Docker-independent unit tests pass.
- Default feedback validation reports seven machine-valid drafts and zero
  release-ready episodes.
- Release-required validation exits nonzero and names missing human authorship
  and independent review; that expected nonzero result is evidence of the
  open acceptance blocker, not a passing command.
- Existing synthetic dataset hashes remain unchanged.
- No generated data, hidden labels, model artifacts, or unrelated Gemma files
  enter the Issue 009 diff.

## Validation plan

The commands in Step 4 are the final validation plan. Native Kusto integration
is not required because Issue 009 references already-verified immutable query
fixtures and must not change query behavior or expected outputs. Existing Kusto
tests may be run as a regression check if implementation touches those
interfaces; otherwise the unit catalog checks pin their hashes.

Baseline evidence before implementation:

- `make PYTHON=.venv/bin/python format-check` — passed; 81 files formatted.
- `make PYTHON=.venv/bin/python lint` — passed.
- `make PYTHON=.venv/bin/python typecheck` — passed; strict mypy checked 81
  source files.
- `make PYTHON=.venv/bin/python test` — passed; 214 unit tests.
- Worktree inspection found only pre-existing unrelated modifications to
  `PACKAGE_MANIFEST.md`, `docs/REFERENCES.md`, and untracked
  `docs/GEMMA4_MODEL_STRATEGY.md`.

## Progress

- [x] 2026-07-17: Read repository instructions, project brief, research/data/
  evaluation protocols, annotation guide, engineering plan, decisions, backlog,
  mutation principles, canonical query interfaces, CLI, and tests.
- [x] 2026-07-17: Confirmed Issues 007 and 008 are committed and inspected the
  unrelated dirty worktree.
- [x] 2026-07-17: Ran and recorded the clean Issue 009 baseline.
- [x] 2026-07-17: Created this ExecPlan before Issue 009 source changes.
- [x] 2026-07-17: Froze policy v1 and implemented typed annotation,
  correction/abstention target, evidence, provenance, review, and adjudication
  records.
- [x] 2026-07-17: Implemented strict catalog loading, canonical hashing,
  deterministic mutation/query cross-checks, private-content checks, and
  separate machine/release quality profiles.
- [x] 2026-07-17: Added six correction drafts, one missing-state abstention
  draft, CLI and Make validation, unit coverage, and synchronized workflow
  documentation.
- [x] 2026-07-17: Ran the final Docker-independent validation sequence and
  recorded the exact passing results and expected nonzero human-release audit.
- [x] 2026-07-17: Recorded SOC analyst `analyst-vpaklatzis-01`'s approval of
  the QD-08 deferral under `adr-defer-qd-08-v1`; this approval applies to the
  deferral only, not the seven feedback drafts.
- [x] 2026-07-17: Added typed catalog coverage metadata and the fail-closed
  requested-mutation resolution boundary for Issue 010.
- [x] 2026-07-17: Re-ran and recorded validation for the coverage amendment,
  including the expected nonzero release audit.
- [ ] Qualified humans author or approve each episode and record the required
  independent reviews/adjudications; Issue 009 remains Active until then.

## Discoveries and surprises

- The issue-007 feedback principle catalog already supplies all six diagnoses,
  scoped corrections, and three public contextual roles per principle. Issue
  009 can reference these immutable IDs instead of duplicating private anomaly
  labels.
- D-011 is still proposed. Accepting its human-authorship rule means Codex can
  implement and validate draft annotations but cannot complete the human
  approval gate or honestly mark those drafts training eligible.
- The existing issue-001 `FeedbackEpisode` embeds full query text and a single
  provenance string. That is insufficient for deterministic mutation identity,
  immutable review links, abstention, or adjudication and will be replaced as
  an intentional Issue 009 schema change.
- The first direct catalog load exposed that the shared string-sequence helper
  could not validate typed `EvidenceReference` objects. Evidence cardinality
  now has its own typed invariant, and the dedicated domain tests cover it.
- The first static pass found an export-order lint failure and a mypy variable
  shadowing error in adjudication link validation. Both were corrected; the
  final lint and strict typecheck passes are recorded below.
- Human approval of a protocol deferral is independent from annotation review.
  The accepted QD-08 decision closes ambiguity about catalog scope but leaves
  all seven `llm_draft` episodes release-ineligible.

## Decision log

- 2026-07-17: Separate machine quality from release eligibility. A structurally
  excellent LLM draft remains ineligible under a human-authorship policy.
- 2026-07-17: Reference public canonical fixtures, mutation codes, and context
  cases; never copy private hidden-label IDs into annotation records.
- 2026-07-17: Represent abstention as a first-class target with no corrected
  query, rather than manufacturing a target query for ambiguous context.
- 2026-07-17: Require two independent accepting human reviews or explicit
  adjudication before a human-authored episode can become release eligible.
- 2026-07-17: Treat mutation coverage as a closed union of represented codes
  and explicit deferrals. Issue 010 must reject every requested code outside
  that union and every represented code without a release-eligible episode.
- 2026-07-17: Record QD-08 as a human-approved deferral to issue 022, not an
  implemented mutation or feedback episode. Generate no QD-08 feedback or
  training content before native oracle validation and human annotation review.

## Outcomes and retrospective

Implemented the complete machine-checkable Issue 009 workflow without model,
provider, compiler, training, external-service, or Kusto changes:

- `pilot-feedback-v1` freezes confidence `0.8`, two independent human reviews,
  human-authored applicability scope, malicious-preservation evidence,
  abstention, and human adjudication. Its canonical SHA-256 is
  `46330e2c2f107a1ce3fed43fa44d5032b9d61640a2040bf71f1151d9a36f376c`.
- `pilot-feedback-drafts-v1` contains one correction for each of QD-01, QD-02,
  QD-05, QD-07, QD-09, and QD-10 plus one QD-07 missing-state abstention. Its
  canonical SHA-256 is
  `06ff3690a7ab71f1ae97f3ac158fe7c23614e9079f6cae4e70176cb2dcfaf724`.
- Structured coverage records seven episodes, six represented mutation
  families, one abstention, and the QD-08 deferral to issue 022 under
  `adr-defer-qd-08-v1`. Requested-mutation resolution accepts only
  release-eligible episode coverage or an explicit deferral and binds the
  decision to matching catalog, policy, coverage, episode IDs, and episode
  hashes.
- Every draft is explicitly `llm_draft`, confidence `0.4`, and
  `needs_human_review`. The catalog contains no review or adjudication records.
  Public evidence is restricted to mutation, canonical-query, and contextual
  case IDs; no private label ID, anomaly boundary, raw device ID, or query text
  is stored in the annotations.
- D-011 is accepted. Machine quality and release eligibility are independent:
  automated checks and generated authorship can never count as human review.
  Conflicting reviews require an independent adjudicator bound to all exact
  review and episode hashes.

Original Issue 009 validation evidence actually run on 2026-07-17, before the
coverage amendment:

- `make PYTHON=.venv/bin/python format` — passed; 87 files unchanged by the
  final formatter run.
- `make PYTHON=.venv/bin/python format-check` — passed; 87 files already
  formatted.
- `make PYTHON=.venv/bin/python lint` — passed after correcting the initial
  export-order finding; all checks passed.
- `make PYTHON=.venv/bin/python typecheck` — passed after correcting the
  initial shadowing finding; strict mypy checked 87 source files.
- `make PYTHON=.venv/bin/python test` — passed; 239 unit tests, all independent
  of Docker and Kusto.
- `make PYTHON=.venv/bin/python validate-feedback` — passed; 7 episodes, 7
  machine-quality passes, 0 release-ready; policy and catalog hashes matched
  the then-current committed values.
- `.venv/bin/python -m cvf_iotql validate-feedback
  --require-release-ready` — exited `1` as required while the human gate was
  open.
- `make PYTHON=.venv/bin/python validate-data` — passed with 368 telemetry
  rows, 3 private labels, and the generator hashes repeated below.
- `.venv/bin/python -m pip check` — passed; no broken requirements.

Coverage-amendment validation evidence actually run on 2026-07-17:

- `make PYTHON=.venv/bin/python format-check` — passed; 87 files already
  formatted.
- `make PYTHON=.venv/bin/python lint` — two intermediate runs surfaced one
  RUF022 export-order finding and one RUF005 tuple-construction finding; both
  were corrected, and the final run passed.
- `make PYTHON=.venv/bin/python typecheck` — passed; strict mypy checked 87
  source files.
- `make PYTHON=.venv/bin/python test` — passed; 243 Docker-independent unit
  tests.
- `make PYTHON=.venv/bin/python validate-data` — passed with 368 telemetry
  rows, 3 hidden labels, telemetry SHA-256
  `b8f95858a3c5425ff06f3f68dbdc991628f7fa135663bae8a436481c1c0f67b8`, and
  labels SHA-256
  `a5f30854958f1dca0dc132c68abad569078335888487c15f2c00ce44e6b20aa9`.
- `make PYTHON=.venv/bin/python validate-feedback` — passed; 7 episodes, 6
  mutation families, 1 abstention, QD-08 deferred, 7 machine-quality passes,
  and 0 release-ready episodes. The catalog SHA-256 was
  `06ff3690a7ab71f1ae97f3ac158fe7c23614e9079f6cae4e70176cb2dcfaf724`.
- `.venv/bin/python -m cvf_iotql validate-feedback
  --require-release-ready` — exited 1 as required, reporting 7 findings each
  for low confidence, missing human authorship, missing independent reviews,
  and non-accepted status.
- `.venv/bin/python -m pip check` — passed; no broken requirements.
- `git diff --check` — passed with no whitespace errors.

No native Kusto command was run because Issue 009 changes no query, expected
native output, backend, evaluator, or ingestion interface. Existing expected
outputs were not edited.

The coverage-amendment worktree contains only tracked source, tests, catalog,
plan, and documentation changes. No generated telemetry, hidden-label artifact,
emulator state, credential, temporary file, or expected-output fixture appears
in the change set.

The remaining blocker is social rather than technical: Codex cannot truthfully
create human analyst authorship or independent approvals. The smallest next
step is for qualified humans to replace or approve each scope and desired
behavior, set calibrated confidence/status, then append two independent reviews
for each exact episode hash and adjudicate any disagreement. Until that occurs,
the first acceptance criterion is satisfied only at the machine-quality layer,
not at the human release/training layer, and this plan remains Active.
