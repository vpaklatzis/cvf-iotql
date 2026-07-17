# Build Controlled KQL Mutations for the Pilot Scenarios

**Issue or milestone:** 007 — KQL mutation engine
**Status:** Completed
**Owner:** Codex
**Created:** 2026-07-17
**Last updated:** 2026-07-17

## Purpose and user-visible outcome

Provide a typed catalog of deterministic, native-KQL query mutations for the
three synthetic pilot scenarios. A caller will supply one supported source
`QueryArtifact` and a non-negative seed and receive a `MutatedQuery` containing
the mutated KQL plus its mutation code, diagnosis, source preconditions,
expected behavioral failure, and reproducible provenance hashes.

The initial catalog will implement QD-01 wrong grouping, QD-02 wrong time bin,
QD-05 missing-as-zero, QD-07 missing operating-state context, QD-09 global
threshold, and QD-10 wrong timestamp. Unit tests will prove deterministic
transformation and fail-closed preconditions. A marked Kusto test will ingest a
fresh deterministic pilot and demonstrate each intended behavioral defect by
native execution, rather than accepting query-text snapshots as evidence.

## Reopening amendment — canonical issue-006 dependency

The first implementation pass is not accepted as issue-007 completion. It was
built before issue 006 and therefore used diagnostic query constants rather
than canonical anomaly-interval fixtures. Its native test compared rows,
modes, and bins but intentionally did not classify predictions against hidden
labels.

Issue 006 is now completed in `plans/006-handwritten-kql-fixtures.md`. This
reopened pass preserves the six deterministic, oracle-supported pilot
operators while requiring each one to accept only an exact named/versioned
canonical source, record that fixture ID and normalized source hash, reject any
modified source, and prove the resulting behavior against generated private
anomaly intervals. Existing
applicable, non-applicable near-twin, and malicious-preservation records remain
part of the catalog and will be tied to canonical fixture identities where the
mutation applies.

QD-08 unsafe maintenance exclusion is explicitly deferred rather than
implemented without a valid oracle. Every current pilot row has
`MaintenanceWindowActive == false`, and no hidden maintenance-positive or
safety-critical preservation interval exists. `BACKLOG.md` and
`DECISION_LOG.md` record the human-approved follow-up dependency under
`adr-defer-qd-08-v1`. These six operators are not the complete planned mutation
taxonomy.

## Background and repository context

`BACKLOG.md` declares issue 007 dependent on issue 006. That dependency is now
satisfied by seven canonical source resources, a hash-pinned catalog, exact
native expected outputs, and private interval behavior cases. Issues 002, 004,
and 005 provide the restricted Kusto executor, deterministic three-family
scenario oracle, physically separate hidden labels, and an unedited generated
CSV ingestion path.

The original pass added four analyst-authored diagnostic sources:

- a per-device one-minute publication-rate query;
- a null-preserving expected-sequence gap query;
- a cooling-state temperature query;
- a state-conditioned temperature-threshold query.

They are superseded as mutation sources by canonical issue-006 fixtures that
emit normalized intervals. `docs/SCENARIO_CATALOG.md` supplies the defect
codes, diagnoses, risks, feedback scope, near twins, and preservation
requirements. `AGENTS.md` and decisions D-003, D-005, D-008, D-009, D-012,
D-015, and D-016 require native KQL, no query-side hidden-label access,
contextual preservation, correctness-only emulator use, explicit causal
bounds, and hash-pinned source identity.

## Scope

- Add immutable typed models for mutation codes, diagnosis, source
  preconditions, deterministic provenance, mutated queries, feedback
  principles, and contextual cases.
- Add a narrow `QueryMutation` protocol and a literal-anchor implementation
  that rejects unsupported sources, missing/duplicate anchors, unsafe source
  queries, unsafe outputs, and negative seeds.
- Hash the source query, mutated query, mutation definition/version, seed, and
  selected variant into deterministic artifact identity and provenance.
- Replace diagnostic source ownership with exact canonical issue-006 fixture
  references and normalized hashes; keep query text free of labels, generator
  internals, management commands, and external access.
- Implement:
  - QD-01 by removing `DeviceId` from the supported rate grouping;
  - QD-02 by replacing the one-minute rate bin with a deterministic coarse
    bin that dilutes the short attack;
  - QD-05 by coercing an absent joined observation to zero before a null-gap
    test;
  - QD-07 by removing the cooling-state predicate from a temperature query;
  - QD-09 by replacing state-conditioned upper bounds with one global bound;
  - QD-10 by substituting `IngestionTime` for `EventTime` in the supported rate
    time bin.
- Add one typed feedback principle per mutation, each with an applicable case,
  a one-condition non-applicable near twin, and a malicious preservation case.
- Associate every applicable and malicious-preservation case with its named
  canonical source fixture and retain one explicit non-applicable near twin per
  mutation.
- Render an implemented-catalog Markdown block from the code catalog and test
  exact synchronization with `docs/SCENARIO_CATALOG.md`.
- Add parameterized positive/negative unit tests for every mutation and native
  behavior tests that compare normalized predictions with generated hidden
  anomaly intervals and named normal cases.

## Non-goals

- Changing issue 006's frozen default-pilot native outputs or private behavior
  expectations.
- Issue 008 interval matching, precision/recall, Correction Gain, Spillover
  Harm, or any other research metric.
- A general KQL parser, arbitrary query rewriting, syntax repair, or a
  backend-neutral query representation.
- Applying multiple mutations to one query, mutation composition, or mutation
  search/ranking in this issue.
- Unsafe maintenance exclusion (QD-08). It is explicitly deferred to a new
  backlog item because the current pilot has no maintenance-positive oracle;
  D-017 records why this cannot be behaviorally approved in issue 007.
- Model prompts, feedback compilation, RAG, SFT, DPO, model providers,
  training, adapters, SPL, or experiment results.
- Cloud Kusto, credentials, live telemetry, actuation, or emulator performance
  measurement.

## Research-integrity and safety analysis

- Hidden-label exposure risk: source queries, mutation definitions, provenance,
  and contextual catalog text contain no label IDs, anomaly types, root causes,
  or `data/labels` paths. Both source and output queries pass the KQL policy
  validator. Native tests read generated labels only in Python after execution;
  labels remain outside Kusto and are never joined into a candidate query.
- Split leakage risk: each mutation records a source-query artifact ID and
  mutation code so later splits can group by both. This issue assigns no train,
  validation, or test split and creates no model records.
- Temporal leakage risk: native behavior checks use the existing causal wrapper
  with explicit UTC `analysis_start` and `analysis_end`. QD-10 deliberately
  changes analytical binning to ingestion time while the harness still bounds
  the underlying table by event time.
- Overgeneralization risk: every correction principle has typed applicable,
  near-twin, and malicious-preservation cases. These are catalog metadata, not
  claims that a learned model preserves them.
- Live-system risk: all behavior data comes from the deterministic synthetic
  generator and only the loopback correctness emulator is used.
- Reproducibility requirements: mutation outputs contain no wall-clock field.
  Source/output hashes, seed, mutation version, operator ID, and deterministic
  variant are recorded. The same source and seed must produce equal records.
- Claims discipline: exact result differences establish fixture behavior only;
  they are not evaluator metrics, model results, security-effectiveness claims,
  or performance benchmarks.

## Proposed design

`mutations.models` defines the public contracts. `SourcePreconditions` will
combine an exact canonical fixture ID and normalized source SHA-256 with
required literal fragments and human-readable semantic requirements.
`MutationProvenance` records mutation version, operator ID, seed, variant ID,
source fixture ID, normalized source SHA-256, and normalized output SHA-256.
`MutatedQuery` bundles a new native `QueryArtifact` with all metadata required
by the request.

`LiteralKqlMutation` will be deliberately conservative. It will:

1. reject negative seeds and unsupported backends/schema profiles;
2. run the existing static KQL policy validator on the source;
3. require the named canonical fixture ID, exact normalized source hash, and
   each literal anchor exactly once;
4. select a replacement variant by SHA-256 over mutation code, source hash,
   and seed;
5. replace only the declared literal anchors;
6. validate the resulting KQL again;
7. return deterministic IDs and provenance.

No regex-based broad rewrites or hidden fallback behavior will be used. A
query that only resembles a supported template but does not satisfy every
precondition is inapplicable and `apply` raises a normalized mutation error.

The native behavior matrix will generate one pilot with an intentionally long,
still deterministic ingestion delay so QD-10 moves the predicted interval
beyond its hidden-label tolerance. The other five defects use unchanged pilot
semantics:

| Mutation | Source behavior | Required mutated failure |
|---|---|---|
| QD-01 | Canonical rate interval matches the affected label | Fleet mean returns no interval and misses the label |
| QD-02 | Canonical one-minute interval matches the affected label | Coarse bin dilutes the burst and misses the label |
| QD-05 | Canonical gap interval matches the outage label | Zero coercion returns no interval and misses the label |
| QD-07 | Cooling-only interval detects the attack and avoids normal sterilizing | Removed state context detects the attack but overlaps the normal case |
| QD-09 | State-threshold interval detects the attack and avoids normal sterilizing | Global threshold detects the attack but overlaps the normal case |
| QD-10 | Event-time interval matches the label | Delayed ingestion-time interval lies outside frozen label tolerance |

Assertions will compare exact normalized query-output changes and binary hidden
case classifications. They will not join labels into Kusto, calculate metrics,
or implement issue 008's reusable evaluator.

## Implementation sequence

### Step 1 — Public mutation contracts and source fixtures

Files:

- `src/cvf_iotql/mutations/models.py`
- `src/cvf_iotql/mutations/fixtures.py`
- `src/cvf_iotql/mutations/engine.py`

Behavior:

- Expose typed deterministic mutation records and conservative source
  applicability.
- Resolve canonical issue-006 fixtures and require their normalized source
  hashes.

Tests:

- Model validation, source-query policy validation, seed validation, exact
  anchor-count failures, modified-source hash rejection, and hidden-label
  rejection.

Exit condition:

- A safe supported source can be transformed reproducibly and an unsupported
  or unsafe source fails before producing a mutated artifact.

### Step 2 — Six operators and contextual principle catalog

Files:

- `src/cvf_iotql/mutations/aggregation.py`
- `src/cvf_iotql/mutations/temporal.py`
- `src/cvf_iotql/mutations/missing_data.py`
- `src/cvf_iotql/mutations/context.py`
- `src/cvf_iotql/mutations/catalog.py`
- `src/cvf_iotql/mutations/__init__.py`

Behavior:

- Register exactly the six oracle-supported pilot mutation definitions.
- Register exactly one applicable, one near-twin, and one malicious
  preservation case for every correction principle.
- Associate the applicable source identity with a named/versioned canonical
  fixture and retain QD-08 only as an approved documented deferral.
- Provide deterministic lookup and Markdown rendering.

Tests:

- Parameterized positive applicability, negative applicability, exact metadata,
  same-seed equality, different-seed provenance, catalog uniqueness, and case
  completeness for all six operators.

Exit condition:

- Every catalog entry returns all required fields and every principle has the
  three required contextual cases.

### Step 3 — Native behavior and synchronized documentation

Files:

- `tests/unit/test_mutations.py`
- `tests/unit/test_mutation_catalog.py`
- `tests/kusto/test_mutation_behavior.py`
- `docs/SCENARIO_CATALOG.md`
- `README.md`

Behavior:

- Execute all source/mutated pairs against one disposable generated pilot
  database with explicit causal bounds.
- Compare normalized predictions with private generated anomaly intervals and
  named normal cases for all six intended defects.
- Keep the implemented docs table byte-for-byte synchronized with the renderer.

Tests:

- Default unit tests remain independent of Docker/Kusto.
- The native test is marked `integration` and `kusto` and cleans the generated
  files, database, container, and harness volume it owns.

Exit condition:

- Every mutation has a positive native hidden-behavior failure demonstration,
  an explicit non-applicable near twin, a negative precondition test, and
  synchronized catalog documentation.

## Validation plan

```bash
make PYTHON=.venv/bin/python format
make PYTHON=.venv/bin/python format-check
make PYTHON=.venv/bin/python lint
make PYTHON=.venv/bin/python typecheck
make PYTHON=.venv/bin/python test
make PYTHON=.venv/bin/python validate-data
ACCEPT_KUSTO_EULA=Y make PYTHON=.venv/bin/python test-integration
git diff --check
```

Additional read-only audits will verify that every source and mutated query
passes static policy validation, no query contains hidden-label vocabulary, and
the harness leaves no container or volume after native execution.

Expected observable outcomes:

- Static checks and all unit tests return zero without Docker or Kusto.
- All six mutations are deterministic for the same source/seed and reject at
  least one unsupported source.
- The exact rendered catalog block equals the committed documentation block.
- Native source/mutated result differences match the behavior matrix above.
- Query strings and native requests contain no hidden-label fields or paths.
- No emulator duration is recorded or interpreted as a benchmark.

Historical first-pass validation evidence (insufficient for current
completion):

- The first `make PYTHON=.venv/bin/python format` after engine implementation
  returned zero and formatted five new source files. Ruff lint and strict mypy
  then both returned zero, and importing the catalog reported exactly six
  mutations.
- After unit tests were added, `make ... format` returned zero and formatted
  one test file. `format-check`, `lint`, and `typecheck` all returned zero, and
  all 137 unit tests passed. No unit test contacted Docker or Kusto.
- Parameterized unit coverage applies every mutation to its positive source
  and tests same-seed equality, different-seed provenance identity,
  unsupported source identity, missing source structure, hidden-label policy
  rejection, and negative seed rejection for all six mutations.
- Catalog tests observed six unique mutation codes/operators, six feedback
  principles, and 18 unique contextual cases: exactly one applicable, one
  non-applicable near twin, and one malicious-preservation case per principle.
- The exact Markdown between the implemented-catalog markers in
  `docs/SCENARIO_CATALOG.md` matched
  `render_mutation_catalog_markdown()` byte-for-byte.
- The first authorized native invocation,
  `ACCEPT_KUSTO_EULA=Y .venv/bin/python -m pytest -m integration
  tests/kusto/test_mutation_behavior.py -vv`, returned zero. The new behavior
  test passed on its first native execution; no KQL syntax or response-shape
  correction was required.
- Native behavior observations from that passing test were:
  - QD-01: six per-device burst rows became zero fleet-average rows.
  - QD-02: six one-minute burst rows became zero coarse-window rows.
  - QD-05: missing sequence numbers 14–17 became zero null-gap rows after zero
    coercion.
  - QD-07: four cooling-only rows expanded to include normal heating or
    sterilizing rows when state context was removed.
  - QD-09: four state-conditioned cooling rows expanded to include normal
    heating or sterilizing rows under the global bound.
  - QD-10: all six rate rows remained present, but their returned bins shifted
    later when grouped by delayed IngestionTime instead of EventTime.
- Full authorized
  `ACCEPT_KUSTO_EULA=Y make PYTHON=.venv/bin/python test-integration` returned
  zero; all three marked Kusto tests passed, including the original committed
  smoke fixture, generated-pilot ingestion, and six-mutation behavior matrix.
- Final `make PYTHON=.venv/bin/python format-check` — exit 0; 59 files already
  formatted.
- Final `make PYTHON=.venv/bin/python lint` — exit 0; all checks passed.
- Final `make PYTHON=.venv/bin/python typecheck` — exit 0; strict mypy found no
  issues in 59 source/test files.
- Final `make PYTHON=.venv/bin/python test` — exit 0; 137 unit tests passed on
  Python 3.13.12.
- Final `make PYTHON=.venv/bin/python validate-data` — exit 0; the generator
  retained 368 rows and three labels with telemetry SHA-256
  `b8f95858a3c5425ff06f3f68dbdc991628f7fa135663bae8a436481c1c0f67b8`
  and label SHA-256
  `a5f30854958f1dca0dc132c68abad569078335888487c15f2c00ce44e6b20aa9`.
- `.venv/bin/python -m pip check` and `git diff --check` both returned zero.
- Final Docker container and volume listings contained no CVF-IoTQL harness
  state after native execution.

Reopened-pass validation evidence:

- `make PYTHON=.venv/bin/python format` — exit 0; 66 files were already
  formatted after five revised mutation/test files had been formatted during
  implementation.
- `make PYTHON=.venv/bin/python format-check` — exit 0; 66 files formatted.
- `make PYTHON=.venv/bin/python lint` — exit 0.
- `make PYTHON=.venv/bin/python typecheck` — exit 0; strict mypy reported no
  issues in 66 files.
- `make PYTHON=.venv/bin/python test` — exit 0; all 157 unit tests passed on
  Python 3.13.12. The revised mutation suite covers exact canonical IDs and
  hashes, retained-anchor source modifications, unsupported named near twins,
  hidden-label policy rejection, negative seeds, deterministic equality, and
  unsupported mutation composition for all six operators.
- Catalog tests observed six unique diagnoses, six canonical source
  associations, and 18 unique cases: one applicable, one non-applicable near
  twin, and one malicious-preservation case per operator. The rendered Markdown
  block exactly matched `docs/SCENARIO_CATALOG.md`.
- The first revised targeted native invocation,
  `ACCEPT_KUSTO_EULA=Y .venv/bin/python -m pytest -m integration
  tests/kusto/test_mutation_behavior.py -vv`, passed. A strengthened rerun that
  also executed every rejected near-twin source and asserted exact row counts
  and timestamp displacement passed as well.
- Revised native query-output observations were:
  - QD-01, QD-02, and QD-05 changed one canonical interval row to zero rows.
  - QD-07 and QD-09 changed one canonical interval row to two device rows.
  - QD-10 retained one row but moved both interval boundaries exactly ten
    minutes later under the deterministic late-ingestion configuration.
- Revised private behavior observations were:
  - QD-01, QD-02, QD-05, and QD-10 missed their associated hidden anomaly
    interval while continuing not to alert the named normal case.
  - QD-07 and QD-09 retained the hidden cooling anomaly but also overlapped the
    named normal sterilizing interval.
  - Every non-applicable near twin was rejected before mutation; native
    execution of its preserved source returned the same one row and retained
    the source label/normal classifications.
- `ACCEPT_KUSTO_EULA=Y make PYTHON=.venv/bin/python test-integration` — exit 0;
  all four Kusto tests passed: issue-006 canonical queries, clean-container
  smoke, generated-pilot ingestion, and revised mutation behavior.
- `make PYTHON=.venv/bin/python validate-data` — exit 0; the default pilot
  remained 368 rows and three labels with telemetry SHA-256
  `b8f95858a3c5425ff06f3f68dbdc991628f7fa135663bae8a436481c1c0f67b8`
  and label SHA-256
  `a5f30854958f1dca0dc132c68abad569078335888487c15f2c00ce44e6b20aa9`.
- `.venv/bin/python -m pip check` — exit 0.
- Label-vocabulary and temporary-integration-directory audits returned no
  matches. Final repository Kusto container and volume listings were empty.

## Progress

- [x] 2026-07-17: Read the governing repository, research, schema, evaluation,
  scenario, annotation, and engineering guidance.
- [x] 2026-07-17: Inspected the issue-006/007 dependency, empty mutation package,
  query domain model, static validator, deterministic generator, and Kusto
  integration path.
- [x] 2026-07-17: Confirmed no issue-006 or issue-007 ExecPlan/source fixture
  exists and created this plan before implementation.
- [x] 2026-07-17: Implemented typed mutation contracts, source fixtures, and
  fail-closed deterministic engine.
- [x] 2026-07-17: Implemented six mutations and the contextual case catalog.
- [x] 2026-07-17: Added positive/negative unit tests, native behavior tests,
  and synchronized documentation.
- [x] 2026-07-17: Ran static, unit, data, and native validation; audited label
  leakage and cleanup; and recorded actual evidence.
- [x] 2026-07-17: Reopened issue 007 after completing canonical issue-006
  fixtures and private expected behavior.
- [x] 2026-07-17: Replaced every diagnostic source reference with an exact canonical fixture
  ID and normalized source hash.
- [x] 2026-07-17: Proved modified canonical source text fails closed for every mutation.
- [x] 2026-07-17: Executed all six mutated interval queries and classified results against
  hidden labels plus normal/preservation cases.
- [x] 2026-07-17: Recorded the human-approved QD-08 deferral in `BACKLOG.md`
  and `DECISION_LOG.md` under `adr-defer-qd-08-v1`.
- [x] 2026-07-17: Re-ran static, unit, data, native, leakage, and cleanup validation and
  closed the amended plan.

## Discoveries and surprises

- Issue 007’s declared issue-006 dependency is not satisfied in the current
  worktree. The user requested issue 007 directly, so this plan introduces only
  diagnostic source queries sufficient to validate mutations and leaves full
  issue-006 completion explicit as a remaining dependency.
- Reopening supersedes the preceding discovery: issue 006 is now complete, and
  the diagnostic source constants must no longer be accepted by mutation
  operators.
- The pilot’s default ingestion delay is too short to move one-minute bins.
  The native QD-10 test will use a typed configuration replacement with a
  longer deterministic delay; event-time telemetry and every other scenario
  parameter remain synthetic and deterministic.
- QD-01 must preserve the source aggregation operator while removing only the
  `DeviceId` grouping. Using `avg(Value)` means that exact change naturally
  hides the one-device rate burst in the fleet mean without combining two
  mutation defects.
- All four diagnostic KQL sources and all six mutated forms executed natively
  without syntax changes. The null-preserving left join used for QD-05 was
  supported by the pinned emulator as written.
- The behavior matrix can demonstrate QD-10 only when ingestion delay crosses
  the one-minute boundary. A typed test-only timing replacement produced this
  condition without changing event times, anomaly injection, public schema, or
  the committed default dataset.
- A ten-minute deterministic ingestion delay was needed for revised QD-10
  behavior to lie beyond the generated label's one-minute tolerance. The
  source event-time query still matched the private label exactly.
- The same canonical KQL can represent a non-applicable contextual near twin
  only through its named context record at this milestone; no model or context
  router exists. The engine therefore fails closed on the near-twin fixture ID,
  and native execution proves its source output is preserved.

## Decision log

- 2026-07-17: Use exact literal anchors plus allowlisted source artifact IDs
  instead of regex rewriting or a partial KQL parser. This is auditable,
  fail-closed, and appropriate for controlled fixtures; arbitrary KQL remains
  unsupported.
- 2026-07-17: Record a seed even for operators with one valid replacement
  variant. The seed participates in deterministic artifact identity and
  provenance; operators with multiple behaviorally equivalent variants select
  one by SHA-256.
- 2026-07-17: Demonstrate behavior with native query results but do not compare
  against labels or calculate interval metrics. That preserves the boundary
  between issue 007 and issue 008.
- 2026-07-17 reopening: compare binary fixture behavior with generated private
  intervals after native execution, without implementing metrics. Row-only
  evidence is no longer sufficient for issue-007 completion.
- 2026-07-17: Represent applicability, near-twin, and malicious-preservation
  examples as typed catalog records with observable conditions and expected
  behavior. They are benchmark design inputs, not model-generated supervision
  or measured preservation outcomes.
- 2026-07-17 reopening: retain literal anchors but bind them to the issue-006
  fixture ID and normalized source hash. Arbitrary KQL and composition remain
  unsupported without adding a parser.
- 2026-07-17 reopening: human reviewer `analyst-vpaklatzis-01` approved D-017
  (`adr-defer-qd-08-v1`) and backlog issue 022 for QD-08 at
  `2026-07-17T06:58:47Z`. All current maintenance flags are false, so
  implementing an exclusion now would be behaviorally inert and lack the
  required malicious preservation oracle.

## Outcomes and retrospective

The text below records the historical first pass. Its former completion claim
and remaining-issue-006 statement were superseded by the reopening amendment
and the reopened-pass outcome below.

Delivered immutable mutation metadata/provenance models, a fail-closed
literal-anchor engine, four analyst-authored diagnostic native-KQL sources,
six oracle-supported pilot operators, six contextual feedback principles,
18 applicable/near-twin/preservation cases, exact catalog rendering, 46 new
unit-test cases, and one marked native behavior workflow covering all six
defects.

Every mutation result contains its QD code, diagnosis, typed source
preconditions, expected behavioral failure, operator and mutation version,
seed, selected variant, source artifact ID, and source/output SHA-256 hashes.
The seed affects deterministic variant selection and artifact identity; there
is no wall-clock field or process-random state.

The implementation uses native KQL throughout and does not introduce a query
IR or parser. Unsupported source IDs, structural drift, unsafe source text,
unsafe outputs, and invalid seeds fail before a result is returned. All source
and mutated queries pass the existing policy validator and contain no hidden
label field, path, ID, boundary, type, or root cause. The native test writes
private labels through the generator's normal separation path. Kusto never
reads or joins them; Python classifies returned intervals against the in-memory
private labels only after native execution.

The observed differences are controlled fixture behavior, not benchmark
metrics or model results. The integration test performs only the frozen binary
interval classification required here; no reusable issue-008 evaluator,
aggregate metric, performance timing, model provider, training code, or
experiment claim was added.

Remaining limitations and follow-up work:

- Issue 006 is complete for the three pilot families. Any future scenario
  family still requires its own versioned canonical fixtures, frozen native
  outputs, and private interval oracle before it can support mutation work.
- Literal mutation anchors intentionally reject arbitrary or reformatted KQL.
  Future source templates require explicit registration and native behavior
  tests; a broader parser should be justified separately.
- Mutation composition and multi-defect queries are not implemented.
- Contextual cases are benchmark-design records. They do not demonstrate that
  a model applies feedback correctly or preserves malicious detections.
- Issue 008 must add interval normalization, causal post-cutoff audits, and
  behavior metrics before any correction or spillover outcome can be claimed.
- Validation exercised Python 3.13.12 and the pinned local x86_64 emulator
  image; a later CI issue should cover the declared Python 3.11+ range.

### Reopened-pass outcome

Issue 007 now depends only on completed issue-006 canonical sources. All six
preserved operators return their diagnosis, source preconditions, expected
behavioral failure, deterministic seed/variant identity, canonical fixture ID,
normalized source SHA-256, and normalized mutated-query SHA-256. Any unsupported
fixture ID, normalized source modification, missing/duplicate anchor, unsafe
query, invalid seed, or attempted composition fails closed.

Native output changes and private classifications were proven separately. The
three dilution/zero-coercion defects returned no interval and missed their
labels; the two temperature context defects retained the malicious interval
but introduced a normal-state alert; wrong timestamp shifted the interval by
ten minutes and missed the event-time label. Every named non-applicable twin
was rejected and its unmodified native source output preserved.

QD-08 is explicitly deferred under the human-approved D-017 decision and issue
022, not silently omitted or implemented. Issue 007 therefore covers six
oracle-supported pilot operators, not the complete planned mutation taxonomy.
Arbitrary KQL rewriting, mutation composition, a general parser, context
routing, and issue-008 metrics remain unsupported. No model, training, RAG,
SFT, DPO, SPL, credential, cloud endpoint, or emulator performance claim was
added.
