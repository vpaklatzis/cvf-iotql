# Build the Versioned Feedback Annotation Workflow

**Issue or milestone:** 009 — Feedback annotation workflow
**Status:** Complete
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
release-ready profile will additionally require structured human attestation
and the frozen review policy without rewriting draft authorship.

A follow-up amendment makes catalog scope explicit so downstream work cannot
interpret an absent mutation as implemented. It records seven episodes across
six oracle-supported mutation families and one QD-07 abstention, carries the
human-approved QD-08 deferral as structured metadata, and provides a reusable
fail-closed resolution gate for Issue 010.

A second review amendment follows the SOC analyst's explicit rejection of
catalog
`06ff3690a7ab71f1ae97f3ac158fe7c23614e9079f6cae4e70176cb2dcfaf724`.
That rejection approves only the coverage declaration and QD-08 deferral, not
the seven episode bodies. Before another approval request, the candidate must:

- bind every episode to one immutable active context with a role, case ID, and
  context hash;
- give the QD-07 abstention a dedicated missing-or-stale-state context and an
  observable OperatingMode freshness policy;
- bind active, non-applicable, and malicious-preservation roles to immutable
  native execution evidence for accepted and defective behavior; the
  non-applicable executions are observational controls while source mutation
  still fails closed;
- incorporate the analyst's narrowed QD-01, interval-level QD-02,
  missing-evidence QD-05, available-state QD-09, and causal-time QD-10
  semantics;
- preserve the original `llm_draft` provenance, confidence, status, complete
  source catalog hash, and source episode hashes; and
- produce an exact proposed human review record containing the complete
  reviewed-catalog SHA-256, but append no acceptance before explicit approval.

The QD-10 revision is also an implementation correction: causal execution must
attribute behavior by `EventTime` while excluding rows whose `IngestionTime`
is later than `analysis_end`. A native post-availability perturbation must
prove the cutoff; prose alone is insufficient.

Issue 009 cannot truthfully satisfy the human-review portion merely through
repository automation. The initial committed episodes will therefore be
labelled `llm_draft`, remain in `needs_human_review` status, and be excluded
from training. Their machine-quality checks may pass, but release validation
must fail until qualified humans review the exact candidate. This gap is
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
- Require structured human agreement on every semantic and evidence dimension,
  human-approved confidence, two independent accepting reviews, or a resolved
  adjudication before release while preserving original draft provenance.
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
  values. Review attestations satisfy the human scope gate without relabelling
  a Codex draft as human-authored from inception. No placeholder reviewer ID
  counts as approval.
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

Under D-019, `human-authored scope` means explicit dimension-level human
attestation of the candidate scope; it does not relabel the underlying
`llm_draft` provenance.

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
- [x] 2026-07-17: Recorded the analyst's rejection of catalog `06ff3690...f724`;
  no episode was converted to human-authored or accepted and no training record
  was produced.
- [x] 2026-07-17: Added immutable active contexts, revised semantics, native
  evidence bindings, causal availability enforcement, and provenance-preserving
  review records.
- [x] 2026-07-17: Prepared the revised candidate, full hash, per-episode
  semantic diff, native evidence report, and deterministic review-record
  renderer. No acceptance record was appended at that stage.
- [x] 2026-07-17: Ran Docker-independent and native validation, corrected the
  stale EventTime-only smoke-manifest contract from independently derived
  timestamps, and recorded the initial failures and final passing rerun.
- [x] 2026-07-17: Recorded `analyst-vpaklatzis-01`'s hash-bound acceptance of
  all seven v2 episode versions at confidence `0.8` in a separate review-state
  snapshot without modifying the immutable candidate or draft provenance.
- [x] 2026-07-17: Recorded `analyst-dkoutras-01`'s independent acceptance at
  confidence `0.8` in r2, verified two distinct human reviewers, and closed all
  seven release gates without adjudication.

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
- The original causal wrapper constrained only `EventTime`; native perturbation
  review exposed that `IngestionTime <= analysis_end` was also required to
  prevent post-cutoff availability leakage.
- The dedicated missing-state database produced zero rows for the state-aware
  diagnostic query and two rows for the state-blind defective query. The
  annotation still abstains: an empty diagnostic result is not an accepted
  correction when the required state is unavailable.

## Decision log

- 2026-07-17: Separate machine quality from release eligibility. A structurally
  excellent LLM draft remains ineligible under a human-authorship policy.
- 2026-07-17: Reference public canonical fixtures, mutation codes, and context
  cases; never copy private hidden-label IDs into annotation records.
- 2026-07-17: Represent abstention as a first-class target with no corrected
  query, rather than manufacturing a target query for ambiguous context.
- 2026-07-17: Require two independent accepting human reviews or explicit
  adjudication before a reviewed draft can become release eligible.
- 2026-07-17: Treat mutation coverage as a closed union of represented codes
  and explicit deferrals. Issue 010 must reject every requested code outside
  that union and every represented code without a release-eligible episode.
- 2026-07-17: Record QD-08 as a human-approved deferral to issue 022, not an
  implemented mutation or feedback episode. Generate no QD-08 feedback or
  training content before native oracle validation and human annotation review.
- 2026-07-17: Preserve the v1 catalog as immutable source provenance and make
  schema-v2 the canonical review candidate. Store human decisions only in
  catalog-level attestations bound to the complete review-basis hash and every
  episode hash.
- 2026-07-17: Treat non-applicable native executions as observational controls;
  the mutation engine continues to reject unsupported near-twin source
  identities before rewriting.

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
  `needs_human_review`. Public evidence is restricted to mutation,
  canonical-query, and contextual case IDs; no private label ID, anomaly
  boundary, raw device ID, or query text is stored in the annotations.
- D-011 is accepted. Machine quality and release eligibility are independent:
  automated checks and generated authorship can never count as human review.
  Conflicting reviews require an independent adjudicator bound to all exact
  review and episode hashes.

Review-candidate and first-review amendment outcomes:

- The rejected v1 catalog remains unchanged at SHA-256
  `06ff3690a7ab71f1ae97f3ac158fe7c23614e9079f6cae4e70176cb2dcfaf724`.
  The canonical v2 review candidate SHA-256 is
  `45fb2f72c764e484044d2d34fba7a3fe4ea33f5d620bd9ae06b5e77d5bb26115`.
- Every v2 episode stores the source v1 episode ID/hash, original
  `llm_draft` provenance, original `0.4` confidence, and original
  `needs_human_review` status. Human-approved confidence and semantic
  agreements belong only to a separate analyst review record.
- `pilot-feedback-native-evidence-v1` has SHA-256
  `5ad5ccb35ee2f6ef59bf6b0b4802a35b13398ac1ba79a25eec79ebcf071b5d68`.
  It contains 14 native executions and 20 case bindings, including a dedicated
  missing-state QD-07 pair. It explicitly records `IoTTelemetry` as the only
  query-visible table and `hidden_labels_ingested=false`.
- The native availability audit kept the causal result hash unchanged after
  adding rows whose EventTime was inside the window but IngestionTime was
  after `analysis_end`; the retrospective control changed. No execution timing
  is recorded or interpreted as a benchmark.
- The immutable v2 candidate contains zero analyst reviews, zero legacy
  reviews, and zero adjudications. Separate review state
  `pilot-feedback-review-state-v2-r1` has canonical SHA-256
  `77242ceaca2d6dd1d8a336482f52a0ec4a0a751aaa8333ce57230c63fa862d81`
  and one accepting analyst review with seven confidence-`0.8` attestations.
  It has no legacy reviews or adjudications and changes no episode field.
  Review state `pilot-feedback-review-state-v2-r2` appends the independent
  `analyst-dkoutras-01` acceptance and has canonical SHA-256
  `0ce3657197f783b35a04564cad1a59be384b63ff00f875ae655d955e53933ffd`.
  All seven episodes are release-eligible for Issue 010 compilation, no
  adjudication was needed, and the candidate and r1 snapshot remain unchanged.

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

Review-candidate amendment validation evidence actually run on 2026-07-17:

- `ACCEPT_KUSTO_EULA=Y .venv/bin/python
  scripts/capture_feedback_native_evidence.py` — passed and reproduced the
  committed 34,397-byte report exactly. The report contains 14 native
  executions, 20 contextual evidence bindings, and a passing availability
  perturbation audit.
- The first `ACCEPT_KUSTO_EULA=Y make PYTHON=.venv/bin/python
  test-integration` run exposed two stale Issue 002 smoke expectations: the
  committed CSV expected 3 causal rows but independently contains 2 rows under
  the new two-timestamp predicate; the generated manifest expected 195 but
  independently derives 181. The other 3 native tests passed.
- The smoke manifest was versioned to schema 2 and now declares both
  `[analysis_start, analysis_end)` and `IngestionTime <= analysis_end`. Static
  fixture and generated counts are derived from those predicates, not copied
  from the failing native output.
- The second `ACCEPT_KUSTO_EULA=Y make PYTHON=.venv/bin/python
  test-integration` run passed all 5 native tests.
- `make PYTHON=.venv/bin/python format-check` — passed; 94 Python files were
  already formatted.
- `make PYTHON=.venv/bin/python lint` — passed; all checks passed across
  `src`, `tests`, and `scripts`.
- `make PYTHON=.venv/bin/python typecheck` — passed; strict mypy checked 91
  source files.
- `make PYTHON=.venv/bin/python test` — passed; all 250 Docker-independent unit
  tests passed.
- `make PYTHON=.venv/bin/python validate-feedback` — passed; 7 episodes, 6
  mutation families, 1 abstention, 7 machine-quality passes, 0 release-ready,
  and QD-08 explicitly deferred. The complete catalog SHA-256 was
  `45fb2f72c764e484044d2d34fba7a3fe4ea33f5d620bd9ae06b5e77d5bb26115`.
- `.venv/bin/python -m cvf_iotql validate-feedback
  --require-release-ready` — exited 1 as required, reporting 7 findings each
  for absent human-approved confidence, missing human scope attestation, and
  missing independent reviews.
- Regenerating the candidate with
  `scripts/build_feedback_review_candidate.py` produced no diff.
- `.venv/bin/python -m pip check` and `git diff --check` both passed.
- Final cleanup audit observed zero Compose services and only `.gitkeep` under
  `data/generated/` and `data/labels/`.

First-review amendment validation evidence actually run on 2026-07-17:

- `.venv/bin/python -m pytest -q tests/unit/test_feedback_catalog.py
  tests/unit/test_feedback_quality.py tests/unit/test_cli.py` — passed; 34
  focused tests.
- `make PYTHON=.venv/bin/python format` — completed; 2 files reformatted and
  92 files unchanged.
- The first full lint run found one unused test import and one import-order
  finding. Both were corrected; the final
  `make PYTHON=.venv/bin/python lint` run passed.
- `make PYTHON=.venv/bin/python format-check` — passed; all 94 Python files
  were already formatted.
- `make PYTHON=.venv/bin/python typecheck` — passed; strict mypy checked 91
  source files.
- `make PYTHON=.venv/bin/python test` — passed; all 252 Docker-independent
  unit tests passed.
- `make PYTHON=.venv/bin/python validate-feedback` — passed; 7 machine-quality
  passes, 1 analyst review, 0 release-ready episodes, and canonical review-state
  SHA-256
  `77242ceaca2d6dd1d8a336482f52a0ec4a0a751aaa8333ce57230c63fa862d81`.
- `.venv/bin/python -m cvf_iotql validate-feedback
  --require-release-ready` — exited `1` as expected and reported only
  `independent_reviews_missing=7`; human-scope and confidence findings were
  absent.
- `scripts/build_feedback_review_candidate.py` reproduced the immutable
  candidate exactly. The stored review matched
  `scripts/render_feedback_analyst_review.py`, and removing all review arrays
  from the review state reproduced the candidate object exactly.
- `.venv/bin/python -m pip check` and `git diff --check` both passed.

Independent-review closure validation actually run on 2026-07-17:

- `scripts/render_feedback_analyst_review.py` rendered
  `review-analyst-dkoutras-01-pilot-feedback-v2-v1` with timestamp
  `2026-07-17T09:47:05Z`, confidence `0.8`, and seven exact episode
  attestations. The stored record matched the renderer output.
- Removing the second review from r2 reproduced r1 exactly; both snapshots
  retain candidate review-basis SHA-256
  `45fb2f72c764e484044d2d34fba7a3fe4ea33f5d620bd9ae06b5e77d5bb26115`.
- `.venv/bin/python -m pytest -q tests/unit/test_feedback_catalog.py
  tests/unit/test_feedback_quality.py tests/unit/test_cli.py` — passed; 35
  focused tests.
- `make PYTHON=.venv/bin/python format` — completed; 1 file reformatted and 93
  files unchanged. Final `format-check` passed for all 94 Python files.
- `make PYTHON=.venv/bin/python lint` — passed; all checks passed.
- `make PYTHON=.venv/bin/python typecheck` — passed; strict mypy checked 91
  source files.
- `make PYTHON=.venv/bin/python test` — passed; all 253 Docker-independent
  unit tests passed.
- `make PYTHON=.venv/bin/python validate-feedback` and
  `.venv/bin/python -m cvf_iotql validate-feedback
  --require-release-ready` both exited `0`; each reported 7 machine-quality
  passes, 2 analyst reviews, and 7 release-ready episodes at r2 canonical
  SHA-256
  `0ce3657197f783b35a04564cad1a59be384b63ff00f875ae655d955e53933ffd`.
- Fail-closed scope resolution returned approved episodes for QD-01, QD-02,
  QD-05, QD-07, QD-09, and QD-10 and retained QD-08 as explicitly deferred.
- `.venv/bin/python -m pip check` and `git diff --check` both passed.

During the original coverage amendment, no native Kusto command was run
because that amendment changed no query, expected native output, backend,
evaluator, or ingestion interface. The review-candidate amendment above did
run native Kusto because it corrected causal availability semantics and added
immutable execution evidence. The first-review amendment did not rerun Kusto
because it changed only review metadata, default validation selection, tests,
and documentation; all native evidence hashes remained frozen. The second
review amendment likewise did not rerun Kusto because it changes no query,
native result, evidence binding, evaluator, or ingestion behavior.

The coverage-amendment worktree contains only tracked source, tests, catalog,
plan, and documentation changes. No generated telemetry, hidden-label artifact,
emulator state, credential, temporary file, or expected-output fixture appears
in the change set.

Issue 009 has no remaining acceptance blocker. Two independent humans accepted
the same candidate and episode hashes at confidence `0.8`; machine validation
and release validation both pass for all seven episodes. Issue 010 may now
compile the approved scope through the fail-closed resolver, while QD-08
remains deferred and prohibited until issue 022 completes.
