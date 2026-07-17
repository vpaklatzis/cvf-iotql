# Build Canonical Handwritten KQL Fixtures

**Issue or milestone:** 006 — Handwritten KQL fixtures
**Status:** Completed
**Owner:** Codex
**Created:** 2026-07-17
**Last updated:** 2026-07-17

## Purpose and user-visible outcome

Provide a versioned, executable native-KQL oracle for each of the three pilot
scenario families. A researcher can inspect named known-good and
known-defective query fixtures, execute them against the deterministic pilot,
and compare exact native output rows plus hidden interval classifications with
committed machine-readable expectations.

The good fixture for each family will emit the normalized pilot columns
`DeviceId`, `AnomalyStart`, `AnomalyEnd`, `Score`, and `Reason`. Native Kusto
integration tests will prove that each good fixture detects its intended hidden
anomaly while preserving named normal cases, and that each defective fixture
violates exactly its declared behavior under frozen fixture tolerances.

## Background and repository context

`BACKLOG.md` makes issue 006 depend on the local Kusto harness (issue 002) and
the deterministic scenario oracle plus private labels (issues 004–005). Those
capabilities are present in the worktree. The default pilot is generated from
`configs/scenarios/pilot.toml`; its query-visible CSV is ingestible without
editing, while each scenario's `HiddenAnomalyInterval` remains in memory and
under the disjoint `data/labels/` artifact root.

Issue 007 was implemented prematurely with four diagnostic query constants.
Its native assertions compare row counts, modes, and bins but do not normalize
predictions into intervals or consult labels. This plan supplies the canonical
dependency first. Issue 007 will subsequently be reopened and restricted to
these fixtures.

Relevant constraints come from `AGENTS.md`, decisions D-003, D-005, D-006,
D-009, and D-012, and `docs/DATA_AND_SCHEMAS.md`,
`docs/SCENARIO_CATALOG.md`, and `docs/EVALUATION_PLAN.md`: use native KQL,
explicit causal bounds, half-open UTC intervals, physically separate labels,
and the emulator only for correctness. This issue does not implement the
general interval evaluator planned for issue 008.

## Scope

- Add an installable query-fixture package with committed `.kql` files,
  versioned fixture IDs, roles, scenario-family metadata, diagnoses, and
  pinned normalized source hashes.
- Add at least one canonical known-good and one canonical known-defective
  native query for each pilot family.
- Require good queries to return normalized anomaly intervals with a stable
  output schema.
- Add a strict machine-readable expectation file tied to the default pilot
  configuration hash, query hashes, analysis bounds, exact native rows, hidden
  anomaly label IDs, and named normal/preservation intervals.
- Load and validate expectations with typed standard-library code.
- Execute every issue-006 query in one disposable local Kusto database and
  compare native rows exactly.
- Classify fixture predictions against private generated labels and private
  normal/preservation cases using only the frozen fixture rule needed by these
  tests.
- Document fixture IDs, semantics, and research limitations.

## Non-goals

- General interval matching, point or interval metrics, Correction Gain,
  Spillover Harm, causal perturbation audits, or immutable experiment records;
  those remain issue 008.
- Automatic query generation, query repair, a KQL parser, arbitrary query
  rewriting, or mutation composition.
- Maintenance-window generation or QD-08. Issue 007 covers six
  oracle-supported pilot operators; QD-08 is human-approved as explicitly
  deferred to issue 022 under `adr-defer-qd-08-v1` because valid scenario
  support does not yet exist.
- Model providers, prompting, RAG, SFT, DPO, preference training, adapters,
  SPL, or any model code.
- Cloud Kusto, credentials, private telemetry, live systems, actuation, or
  emulator performance measurements.

## Research-integrity and safety analysis

- Hidden-label exposure risk: `.kql` files may reference only the
  query-visible `IoTTelemetry` schema. Label IDs and private behavior intervals
  live only in an expectation fixture outside the directory mounted into the
  emulator. Tests perform matching in Python after query execution.
- Split leakage risk: fixture, dataset, scenario, and query versions are
  explicit. No train/validation/test split or model record is created.
- Temporal leakage risk: every native execution supplies UTC
  `analysis_start` and `analysis_end`; canonical queries analyze `EventTime`.
  The existing backend shadows `IoTTelemetry` with a causally bounded view.
- Oracle risk: expected rows will be committed only after observed native
  execution is independently checked against deterministic generator labels.
  Golden outputs will not be edited merely to conceal a bad query.
- Normal/preservation risk: each family has a named private interval that a
  good query must not alert, in addition to the intended anomaly it must
  retain.
- Live-system risk: input is the deterministic synthetic pilot and the only
  endpoint is the loopback emulator.
- Reproducibility: fixture versions, normalized KQL hashes, generator
  configuration hash, analysis bounds, result columns, exact rows, label IDs,
  and frozen matching semantics are machine-readable.
- Claims discipline: passing tests establish correctness only for the pinned
  small synthetic fixture and emulator image. They are not benchmark timings,
  model outcomes, or production-security claims.

## Proposed design

`cvf_iotql.query_fixtures` will load `.kql` resources through
`importlib.resources`. A conservative normalizer converts line endings to LF,
removes trailing horizontal whitespace, removes outer blank lines, and adds
one terminal newline. It does not parse or reorder KQL. A JSON catalog pins
each fixture ID, integer version, role (`known_good` or `known_defective`),
scenario family, optional diagnosis, filename, and normalized SHA-256. Catalog
loading fails if a file hash, ID, role, or schema profile drifts.

The initial canonical set is:

| Family | Good behavior | Defective behavior |
|---|---|---|
| State-dependent temperature | state-scoped cooling interval | missing state context emits normal-cycle alerts |
| Per-device rate | one-minute device interval | fleet mean misses the affected device interval |
| Missing telemetry versus zero | absent expected sequences form an outage interval | zero coercion erases the missing interval |

A second state-aware temperature good fixture may be included so QD-09 can
later mutate a genuine state-conditioned threshold without combining defects.

The evaluation-only JSON fixture under `tests/fixtures/evaluation/` will not be
mounted by `docker-compose.yml`. It records exact native rows per query and a
set of private behavior cases. Each behavior case names its role
(`intended_anomaly`, `normal`, or `malicious_preservation`), device and
half-open interval, expected alert state, and optional generated label ID.
Each query expectation declares the case IDs it is expected to violate; good
queries declare none. The test computes only binary overlap classifications
for these frozen cases and asserts the exact declared mismatch set. It does not
calculate or expose research metrics.

## Implementation sequence

### Step 1 — Versioned fixture package and canonical KQL

Files:

- `src/cvf_iotql/query_fixtures/__init__.py`
- `src/cvf_iotql/query_fixtures/models.py`
- `src/cvf_iotql/query_fixtures/normalization.py`
- `src/cvf_iotql/query_fixtures/catalog.py`
- `src/cvf_iotql/query_fixtures/catalog.json`
- `src/cvf_iotql/query_fixtures/kql/*.kql`
- `pyproject.toml`

Behavior:

- Load only pinned, named, versioned canonical native-KQL resources.
- Reject malformed catalog records, duplicate IDs, hash drift, and unsafe KQL.
- Expose good/defective fixtures without exposing any hidden label.

Tests:

- Catalog completeness, role coverage per family, hash normalization,
  deterministic loading, static policy validation, and modified-source hash
  rejection.

Exit condition:

- Every pilot family has a loadable known-good and known-defective fixture and
  every `.kql` resource matches its pinned normalized hash.

### Step 2 — Typed machine-readable native expectations

Files:

- `src/cvf_iotql/query_fixtures/expectations.py`
- `tests/fixtures/evaluation/issue-006-pilot-v1.json`
- `tests/unit/test_query_fixtures.py`

Behavior:

- Strictly parse dataset identity, causal bounds, output columns, exact native
  rows, private behavior cases, label associations, and expected defect
  mismatches.
- Reject unknown fixture/case references, timestamp errors, duplicate IDs,
  hash drift, malformed rows, and hidden cases without valid semantics.

Tests:

- Valid fixture round trip plus representative malformed, stale-hash, and
  missing-label-association cases.

Exit condition:

- The expected-output oracle is deterministic and independently validates
  against the canonical fixture catalog and generated pilot labels.

### Step 3 — Native Kusto output and hidden-behavior proof

Files:

- `tests/kusto/test_canonical_query_fixtures.py`
- `docs/SCENARIO_CATALOG.md`
- `README.md`
- `DECISION_LOG.md`

Behavior:

- Generate the pinned synthetic pilot, ingest only visible telemetry, execute
  all canonical queries under explicit causal bounds, and compare exact native
  columns and rows.
- Match returned prediction intervals to hidden generated labels and private
  normal/preservation intervals after execution.
- Prove all good fixtures classify every case correctly and each defective
  fixture exhibits exactly its declared failure.
- Remove generated test artifacts, disposable database state, and any
  container/volume owned by the test.

Tests:

- One marked `integration`/`kusto` workflow plus the default Docker-independent
  unit suite.

Exit condition:

- Native observations equal the committed expectation file and hidden behavior
  differs only where each defective fixture declares it should.

### Step 4 — Validation and plan closure

Files:

- `plans/006-handwritten-kql-fixtures.md`

Behavior:

- Record actual output rows, hidden classifications, command outcomes,
  failures, and remaining risks. Mark complete only after native evidence is
  available.

Exit condition:

- Required static, unit, data, native, leakage, and cleanup checks pass or all
  remaining failures are reported without claiming completion.

## Validation plan

```bash
make PYTHON=.venv/bin/python format
make PYTHON=.venv/bin/python format-check
make PYTHON=.venv/bin/python lint
make PYTHON=.venv/bin/python typecheck
make PYTHON=.venv/bin/python test
make PYTHON=.venv/bin/python validate-data
ACCEPT_KUSTO_EULA=Y .venv/bin/python -m pytest -m integration tests/kusto/test_canonical_query_fixtures.py -vv
ACCEPT_KUSTO_EULA=Y make PYTHON=.venv/bin/python test-integration
.venv/bin/python -m pip check
git diff --check
```

Additional audits will verify that canonical query text contains no hidden
label vocabulary or private path, `docker-compose.yml` does not mount the
evaluation fixture or `data/labels/`, and no repository emulator container or
volume remains after native execution.

Expected observable outcomes:

- Static and unit checks return zero without contacting Docker or Kusto.
- Each family has versioned good and defective source files with pinned hashes.
- Good native outputs exactly match their machine-readable rows and overlap
  every required hidden anomaly interval while avoiding normal/preservation
  intervals.
- Defective native outputs exactly match their machine-readable rows and
  violate only their declared hidden behavior cases.
- No emulator timing is recorded or interpreted as a benchmark.

Recorded validation evidence:

- An exploratory native run was performed before the golden output file was
  committed. It observed the normalized five-column schema for all seven
  queries. The two temperature good fixtures each returned the affected device
  over `[10:19, 10:23)`; the missing-state defect returned two rows beginning
  at `10:09`. The rate good fixture returned the affected device over
  `[10:08, 10:14)` while the fleet defect returned no rows. The missingness
  good fixture returned the affected device over `[10:13, 10:17)` while the
  zero-coercion defect returned no rows.
- `make PYTHON=.venv/bin/python format` — exit 0; 66 files were already
  formatted after two earlier new-source formatting corrections.
- `make PYTHON=.venv/bin/python format-check` — exit 0; 66 files formatted.
- `make PYTHON=.venv/bin/python lint` — exit 0.
- `make PYTHON=.venv/bin/python typecheck` — exit 0; strict mypy reported no
  issues in 66 files.
- `make PYTHON=.venv/bin/python test` — exit 0; all 144 Docker-independent unit
  tests passed on Python 3.13.12, including seven issue-006 fixture tests.
- `make PYTHON=.venv/bin/python validate-data` — exit 0; 368 visible rows and
  three private labels retained telemetry hash
  `b8f95858a3c5425ff06f3f68dbdc991628f7fa135663bae8a436481c1c0f67b8`
  and label hash
  `a5f30854958f1dca0dc132c68abad569078335888487c15f2c00ce44e6b20aa9`.
- The first targeted native command,
  `ACCEPT_KUSTO_EULA=Y .venv/bin/python -m pytest -m integration
  tests/kusto/test_canonical_query_fixtures.py -vv`, passed one test. It
  compared exact columns/rows and private interval classifications for every
  canonical query.
- `ACCEPT_KUSTO_EULA=Y make PYTHON=.venv/bin/python test-integration` — exit 0;
  all four marked Kusto tests passed, including the new issue-006 workflow.
- Hidden-vocabulary and unmounted-private-path `rg` audits returned exit 1 with
  no matches as intended. The generated issue-006 integration directories were
  absent after cleanup.
- `.venv/bin/python -m pip check` — exit 0.
- Scoped `git diff --check -- . ':(exclude)docs/REFERENCES.md'` — exit 0. The
  unscoped command exposed trailing Markdown spaces in the pre-existing,
  unrelated Gemma reference edit; that user-owned edit was not changed or
  included in issue 006.
- The manually started emulator service was stopped. Its repository-named
  Docker volume was removed, and final container listing was empty.

## Progress

- [x] 2026-07-17: Re-read governing plans, schemas, research protocol,
  evaluation rules, scenario catalog, Kusto setup, and annotation guidance.
- [x] 2026-07-17: Audited the complete pre-issue-006 worktree and confirmed
  issue 007 currently depends on non-canonical diagnostic queries.
- [x] 2026-07-17: Created this ExecPlan before issue-006 source changes.
- [x] 2026-07-17: Implemented and unit-tested the versioned canonical fixture
  catalog.
- [x] 2026-07-17: Recorded machine-readable expected native outputs and hidden
  case links after exploratory native execution.
- [x] 2026-07-17: Ran native Kusto proof for good, defective, normal, and preservation
  behavior.
- [x] 2026-07-17: Reviewed leakage boundaries, updated documentation, cleaned
  emulator state, and closed the plan.

## Discoveries and surprises

- The worktree has one historical `project bootstrap` commit and all Issues
  001–007 implementation is uncommitted. Commit partitioning is deferred until
  Issues 006 and 007 are fully validated, as requested.
- The existing issue-007 query constants return diagnostic points or missing
  sequence rows, not normalized anomaly intervals, and their integration test
  deliberately never reads hidden labels. They cannot serve as issue-006
  fixtures without revision.
- The generator's event jitter remains within each one-minute nominal slot, so
  minute-binned interval boundaries can be compared deterministically with the
  hidden half-open labels.
- The native engine accepted all seven canonical queries without a syntax or
  response-shape correction. The missingness fixture's `datetime_add` interval
  construction returned the exact generator label boundaries.
- The unscoped whitespace audit is affected by an unrelated uncommitted
  `docs/REFERENCES.md` edit. The issue-006 worktree passes the same audit when
  that file is excluded; commit partitioning will keep it outside issue 006.

## Decision log

- 2026-07-17: Store canonical KQL as package resources plus a hash-pinned JSON
  catalog. Embedded constants alone would make source review and independent
  hash verification less direct.
- 2026-07-17: Keep machine-readable expected outputs under an evaluation-only
  test fixture path that is not mounted into Kusto. This gives tests stable
  label associations while preserving physical separation from query-visible
  telemetry.
- 2026-07-17: Use a fixture-specific binary interval overlap check only in
  tests. A reusable evaluator and all metrics remain issue 008.
- 2026-07-17: Add a second good temperature fixture if needed for QD-09 rather
  than making one mutation combine missing-state and global-threshold defects.

## Outcomes and retrospective

Delivered seven named, versioned, hash-pinned canonical native-KQL resources:
four known-good formulations and three known-defective queries across all
pilot families. A strict machine-readable oracle pins the default generator
configuration, causal bounds, exact native columns and rows, nine private
behavior cases, and their generated hidden-label associations. Neither query
text nor the query-visible Kusto mount contains those labels.

Native behavior separated output and label semantics as intended:

- State-dependent temperature: both good formulations returned only the
  affected cooling interval. The missing-state defect still detected that
  label but also overlapped normal sterilizing behavior.
- Device-rate aggregation: the good query returned the affected device and
  exact label interval. The fleet defect returned no rows, missed the intended
  and malicious-preservation cases, and continued to avoid the unaffected
  normal device.
- Missingness: the good query returned the exact absent-sample interval and did
  not alert normal running behavior. The zero-coercion defect returned no rows,
  missing both intended and preservation cases while leaving the normal case
  non-alerting.

This completes issue 006's fixture acceptance criteria. Remaining limitations:

- Thresholds, sequence length, source IDs, output rows, and behavior cases are
  intentionally pinned to `pilot-synthetic-v1`; they are not generalized
  production policies.
- The test-only binary overlap check is not issue 008's interval evaluator and
  reports no metrics.
- The canonical catalog does not parse KQL. Source drift requires an explicit
  hash/version update and renewed native review.
- Emulator correctness was exercised on Python 3.13.12 and the pinned x86_64
  image only. No execution timing was retained or compared.
