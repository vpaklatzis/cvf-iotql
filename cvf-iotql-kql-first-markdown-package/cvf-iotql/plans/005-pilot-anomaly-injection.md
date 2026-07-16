# Inject Pilot Anomalies and Keep Labels Hidden

**Issue or milestone:** 005 — Anomaly injection and hidden labels (pilot scope)
**Status:** Completed
**Owner:** Codex
**Created:** 2026-07-17
**Last updated:** 2026-07-17

## Purpose and user-visible outcome

Add deterministic anomaly mechanisms and private ground-truth labels for the
three pilot scenario families. The scenario oracle—not an LLM—will inject one
state-inconsistent temperature interval, one per-device publication-rate
interval diluted by its fleet, and one telemetry outage that remains distinct
from an explicit true-zero shutdown interval.

A generated pilot will contain at least one normal interval and one injected
anomaly in every family. Hidden labels will be written only under
`data/labels/`; neither the telemetry CSV, public manifests, query-visible
identifiers, nor the Kusto schema will expose label fields or anomaly types.

## Background and repository context

This plan depends on issue 004’s deterministic series and artifact design.
`docs/SCENARIO_CATALOG.md` defines the three pilot mechanisms and their normal
semantics. `docs/DATA_AND_SCHEMAS.md` defines half-open hidden labels and
requires physical/logical separation from `IoTTelemetry`. `AGENTS.md` requires
tests for anomaly boundaries, missing-versus-zero semantics, exact hashes, and
generate-to-ingest integration. Decision D-005 prohibits label exposure to
candidate queries.

The issue-002 backend initializes only `IoTTelemetry`, accepts a hash-verified
headerless CSV under `/kustodata/generated`, and supports disposable clean
database tests. Docker Compose mounts `data/generated/` but not `data/labels/`.

## Scope

- Inject elevated temperature only into a cooling-state interval for one
  sterilizer while retaining a fully normal peer cycle.
- Triple one established device’s publication rate during a bounded interval
  while keeping the configured fleet mean below a frozen visibility ceiling.
- Omit expected flow samples during a bounded running-state outage while
  retaining explicit `Value == 0` observations during a normal shutdown.
- Emit typed half-open `HiddenAnomalyInterval` records with opaque IDs,
  generator version, seed, severity, root cause, fixed tolerance, and expected
  detection.
- Persist canonical hidden-label JSON Lines and a private provenance manifest
  under a root disjoint from query-visible artifacts.
- Audit model fields, serialized public artifacts, visible identifier shape,
  artifact roots, and the committed Kusto schema for hidden-label leakage.
- Test normal invariants and both sides of each anomaly boundary.
- Add a marked clean-container integration test that generates a small pilot,
  initializes a disposable database, ingests its unedited CSV through the
  existing harness, and verifies exact row/device counts with a known KQL
  query.

## Non-goals

- Handwritten good/defective anomaly-detection KQL, prediction intervals, or
  evaluator metrics; those belong to issues 006 and 008.
- Claims that a scenario was detected, that a query is effective, or that any
  experiment succeeded. This issue generates oracle data only.
- Generic point-anomaly, long-term drift, or point-to-interval APIs beyond the
  mechanisms needed by the three requested pilot families. Those broader
  backlog items remain explicit follow-up work.
- Near-twin episode compilation, feedback records, split assignment, or model
  prompts.
- Emulator timing collection or performance comparisons.
- Model-provider, RAG, SFT, DPO, policy-training, adapter, or SPL code.

## Research-integrity and safety analysis

- Hidden-label exposure risk: telemetry and labels have disjoint dataclasses,
  serializers, directories, and manifests. Only the query-visible root is
  mounted into Kusto. Audits fail if hidden field names or anomaly vocabulary
  occur in public artifacts or visible IDs.
- Split leakage risk: family identity remains private metadata and no rows are
  assigned to training or test. Later splitting must group whole generated
  scenarios and templates.
- Temporal leakage risk: labels use half-open `[start, end)` intervals and
  injection decisions use nominal event slots. Ingestion time never selects
  anomaly membership. No future baseline is computed.
- Missingness risk: outage slots emit no telemetry rows while sequence numbers
  continue across the gap. True shutdown zeroes are explicit rows with a
  physical flow unit. The implementation never substitutes one for the other.
- Live-system risk: all devices, sites, values, and events are synthetic and
  local. Integration is limited to the loopback correctness emulator already
  authorized by issue 002.
- Reproducibility requirements: labels include the root seed and generator
  version; private provenance records the resolved configuration and its hash;
  label bytes are canonically ordered and hashed.

## Proposed design

The issue-004 generator creates each normal series from deterministic slots.
Issue 005 modifies only slots selected by explicit configuration:

- Temperature: a peer remains normal; the affected device retains visible
  `OperatingMode == "cooling"` while elevated values are injected over one
  private half-open interval.
- Rate: one opaque device receives a configured multiplier; unaffected peers
  retain their independently derived normal variation. Configuration
  validation proves the idealized fleet mean remains below its visibility
  ceiling, and generated-data tests include bounded noise.
- Missingness: expected slots inside the outage are skipped entirely. A
  separate shutdown interval emits literal zero-valued `flow_lpm` rows with
  `L/min`, making absence distinguishable from physical zero.

One private label is emitted for each family. Query-visible `ScenarioId` and
`DeviceId` values are deterministic hexadecimal tokens. Family and anomaly
names appear only in in-memory private metadata, hidden labels, resolved
configuration, and the private manifest.

Artifact auditing occurs both before and after writing. The marked Kusto test
uses the generated `kusto_manifest.json` with issue 002’s unchanged
`run_managed_smoke` path, so the same hash verification, schema scripts, exact
count query, causal parameters, detach behavior, and cleanup apply.

## Implementation sequence

### Step 1 — Injection and hidden-label models

Files:

- `src/cvf_iotql/domain/scenarios.py`
- `src/cvf_iotql/generation/models.py`
- `src/cvf_iotql/generation/pilot.py`

Behavior:

- Generate exactly bounded pilot anomaly intervals and trace each label to the
  root seed, generator version, scenario ID, and device ID.
- Keep anomaly membership independent of ingestion time and display IDs.

Tests:

- Label intervals are valid half-open UTC ranges.
- Values immediately before, inside, and after each injected interval obey the
  configured mechanism.
- Every family contains non-anomalous observations outside its label.

Exit condition:

- All three mechanisms are deterministic, typed, and represented by private
  labels without adding any telemetry label column.

### Step 2 — Missingness and leakage audits

Files:

- `src/cvf_iotql/generation/audit.py`
- `src/cvf_iotql/generation/artifacts.py`
- `tests/unit/test_generation_audit.py`
- `tests/unit/test_generation_artifacts.py`

Behavior:

- Serialize labels only into the private tree and reject overlapping roots.
- Verify public field sets and bytes contain no hidden label fields, anomaly
  types, boundaries, or semantic visible IDs.
- Verify outage slots are absent and true-zero slots are present.

Tests:

- Intentional label-field and identifier leaks are rejected.
- Telemetry CSV/public manifests contain no private fields or anomaly names.
- Committed Kusto table/mapping scripts contain only the 18 approved visible
  columns.

Exit condition:

- Field-level, serialized-artifact, missingness, and schema leakage checks all
  pass on the generated pilot and fail on representative unsafe inputs.

### Step 3 — Native generated-data ingestion

Files:

- `tests/kusto/test_generated_pilot_ingestion.py`
- `README.md`
- `data/README.md`

Behavior:

- Generate under the already mounted public root, load the generated Kusto
  manifest unchanged, ingest into a disposable database, and execute the known
  exact-count query.
- Keep labels in the unmounted private root and clean only integration-test
  artifacts created by the test.

Tests:

- Marked `integration` and `kusto` test against a clean harness-managed
  container.
- Default `make test` continues to collect unit tests only.

Exit condition:

- Native ingestion observes exactly the generated manifest’s rows and devices
  without editing the CSV, schema, mapping, or manifest.

## Validation plan

```bash
make PYTHON=.venv/bin/python format-check
make PYTHON=.venv/bin/python lint
make PYTHON=.venv/bin/python typecheck
make PYTHON=.venv/bin/python test
make PYTHON=.venv/bin/python validate-data
ACCEPT_KUSTO_EULA=Y make PYTHON=.venv/bin/python test-integration
git diff --check
```

Expected observable outcomes:

- Unit tests require neither Docker nor Kusto and cover units, UTC time,
  ingestion separation, state transitions, missingness, normal behavior,
  anomaly boundaries, hashes, and leakage.
- The same seed/configuration produces identical telemetry and label SHA-256
  values on repeated generation.
- The marked native test initializes only `IoTTelemetry`, ingests the generated
  CSV without edits, and returns exact infrastructure counts.
- No emulator durations are captured or described as benchmarks.

Recorded validation evidence:

- Final `make PYTHON=.venv/bin/python format-check`, `lint`, and `typecheck`
  each returned zero; Ruff reported 48 files formatted, lint reported no
  findings, and strict mypy reported no issues.
- Final `make PYTHON=.venv/bin/python test` — exit 0; all 91 Docker-independent
  unit tests passed. Generator tests cover normal state behavior, both anomaly
  boundaries, fleet dilution, explicit units, UTC event/ingestion separation,
  sequence gaps, true zero, deterministic hashes, opaque IDs, artifact roots,
  public-token leakage, and Kusto schema leakage.
- `make PYTHON=.venv/bin/python validate-data` — exit 0; repeated generation
  produced 368 telemetry rows and three hidden labels with identical telemetry
  SHA-256
  `b8f95858a3c5425ff06f3f68dbdc991628f7fa135663bae8a436481c1c0f67b8`
  and label SHA-256
  `a5f30854958f1dca0dc132c68abad569078335888487c15f2c00ce44e6b20aa9`.
- Authorized
  `ACCEPT_KUSTO_EULA=Y make PYTHON=.venv/bin/python test-integration` — exit 0;
  both marked Kusto tests passed. The new test generated an isolated pilot,
  used its manifest and CSV without edits, initialized only `IoTTelemetry`,
  hash-verified ingestion, and exercised exact total and causal count queries
  through the issue-002 smoke workflow.
- The retained local generation reported 368 rows, 15 devices, and three
  labels. Independent line counts observed 368 telemetry rows and three label
  records, while every telemetry row had exactly 18 fields.
- A recursive forbidden-token search over the complete public dataset tree
  returned no matches for label fields, anomaly types, or root-cause terms.
  The same fields and types are present in the physically separate private
  label file.
- `docker ps --all --filter name=cvf-iotql-kusto` and
  `docker volume ls --filter name=cvf-iotql` both returned empty result sets
  after native validation, confirming harness cleanup.
- `git diff --check` — exit 0 for tracked changes.

## Progress

- [x] 2026-07-17: Read required data, scenario, research, and repository
  instructions and inspected the existing Kusto schema/mount boundary.
- [x] 2026-07-17: Confirmed no issue-005 ExecPlan existed and created this plan
  before implementation.
- [x] 2026-07-17: Implemented the three deterministic pilot anomaly
  mechanisms and typed hidden labels.
- [x] 2026-07-17: Implemented private persistence and leakage audits.
- [x] 2026-07-17: Added and ran unit and native generated-data ingestion tests.
- [x] 2026-07-17: Reviewed public artifacts and the Kusto schema and recorded
  measured evidence.

## Discoveries and surprises

- The existing Docker Compose service already enforces the desired physical
  boundary: `data/generated/` is mounted read-only, and `data/labels/` is not
  mounted at all.
- The current Kusto schema has no nullable missingness marker. Representing an
  outage as absent expected rows is both semantically correct and compatible
  with the unchanged long-format schema; `SequenceNumber` preserves evidence
  of skipped expected samples.
- The generated pilot’s exact public counts are 368 telemetry rows across 15
  opaque devices. Those counts describe this fixture only and are not an
  experimental metric or benchmark.

## Decision log

- 2026-07-17: Emit one private interval label per requested pilot family. This
  is the smallest oracle surface that establishes all three semantics without
  fabricating query detections or evaluator results.
- 2026-07-17: Treat missingness as omission at generation time, not `Value=0`,
  null, or a query-visible anomaly flag. Explicit shutdown zero remains a
  normal physical observation.
- 2026-07-17: Keep family names and resolved anomaly settings in the private
  tree. Metric and asset vocabulary remains visible because it is legitimate
  query context, while all generated identifiers remain opaque.
- 2026-07-17: Reuse issue 002’s manifest loader and smoke workflow for native
  compatibility rather than adding a second ingestion implementation.

## Outcomes and retrospective

Delivered all three requested pilot mechanisms and one private half-open label
for each: elevated temperature during visible cooling state, one device’s
tripled publication rate diluted by 11 unaffected peers, and a four-slot
running-state telemetry outage distinct from four explicit shutdown zeroes.
Every family also retains normal observations before and after its injection;
the temperature family includes a fully normal peer device.

Labels contain the root seed, generator version, scenario/device identity,
fixed tolerance, severity, expected-detection flag, and root cause. They are
serialized only under `data/labels/` with the resolved anomaly configuration.
The public tree and unchanged Kusto schema contain none of those fields; all
visible IDs are deterministic hexadecimal tokens.

The new marked integration test proves only native schema/ingestion/query
correctness: it ingested the unedited generated file and verified exact counts
and causal bounds. It does not claim that an anomaly query detects the labels,
and no emulator timing was collected or interpreted as a benchmark.

Remaining limitations and follow-up work:

- Generic point anomaly, long-term drift, and point-to-interval utilities from
  the broader backlog wording were outside the user-requested three-family
  pilot scope and remain unimplemented.
- Handwritten known-good and defective KQL belongs to issue 006; no detection
  success is claimed here.
- Interval evaluation, post-cutoff perturbation audits, and split leakage
  checks belong to issue 008 and later dataset-splitting work.
- Hidden labels are separated by repository path and Docker mount policy, not
  an operating-system access-control boundary. The emulator is correctness
  only and has no production security controls.
