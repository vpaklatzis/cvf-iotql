# Build the Deterministic Pilot Telemetry Generator

**Issue or milestone:** 004 — Deterministic telemetry generator
**Status:** Completed
**Owner:** Codex
**Created:** 2026-07-17
**Last updated:** 2026-07-17

## Purpose and user-visible outcome

Provide a typed, standard-library-only generator for the synthetic telemetry
used by the three pilot scenario families. A researcher will be able to run a
committed CLI or Make target with a versioned TOML configuration and seed, then
receive deterministic query-visible telemetry, device context, operating-state
schedules, provenance manifests, and independently checkable SHA-256 hashes.

The generated telemetry CSV will use the committed 18-column
`IoTTelemetryCsvMapping` without a header or manual conversion. Event time and
ingestion time will be separately generated UTC timestamps, every numeric
metric will carry an explicit unit, and visible identifiers will be opaque.

## Background and repository context

`docs/DATA_AND_SCHEMAS.md` fixes the long-format `IoTTelemetry` schema, UTC time
policy, explicit-unit policy, opaque identifier policy, and provenance fields.
`docs/SCENARIO_CATALOG.md` defines the normal behavior of the three pilot
families. `docs/RESEARCH_PROTOCOL.md` makes causal replay primary and prohibits
row-level split assumptions. Decisions D-004, D-005, and D-012 require
deterministic synthetic data, hidden-label separation, and explicit analysis
cutoffs.

Issue 002 already provides `DatasetArtifact`, the exact Kusto CSV mapping, a
loopback-only emulator, local-file ingestion, and causal execution parameters.
Issue 001 created immutable domain placeholders; this issue will extend those
types with generator-owned device and configuration models while preserving
the public telemetry schema.

## Scope

- Add immutable typed device-profile, timing, per-family configuration,
  generated-scenario, generated-pilot, provenance, and artifact models.
- Load a strict, versioned, synthetic-only pilot TOML configuration.
- Generate deterministic device IDs, scenario IDs, site IDs, and line IDs that
  contain no anomaly-family vocabulary.
- Generate deterministic operating-state schedules and normal baseline curves
  for sterilizer temperature, device publication rate, and process flow.
- Add bounded deterministic noise, event-time sampling jitter, and separate
  ingestion delay/jitter using independent hash-derived streams.
- Serialize query-visible telemetry as the exact headerless 18-column Kusto
  CSV and context/state records as canonical JSON Lines.
- Compute SHA-256 hashes over exact artifact bytes and a semantic hash over the
  resolved generator configuration.
- Record generator commit state, configuration hash, seed, schema/catalog
  versions, generation timestamp, row counts, split version, and public
  content hashes in manifests.
- Add `generate-pilot` and `validate-data` CLI/Make entry points.
- Add unit tests for reproducibility, normal-process invariants, units, UTC
  timestamps, ingestion ordering, state boundaries, and serialization.

## Non-goals

- Hidden anomaly behavior and label persistence, which are owned by the
  coupled issue-005 plan.
- KQL detection queries, mutations, evaluator metrics, interval scoring, or
  experiment results.
- Random row-level splits or a final train/validation/test assignment.
- Kusto schema changes beyond consuming the committed `IoTTelemetry` mapping.
- Cloud Kusto, live telemetry, credentials, production controls, or emulator
  performance measurements.
- LLM providers, prompting, RAG, SFT, DPO, policy optimization, adapters,
  training, or SPL.

## Research-integrity and safety analysis

- Hidden-label exposure risk: issue 004 writes only query-visible records;
  issue 005 writes labels under a disjoint root that Docker does not mount.
  Public manifests will not contain anomaly types, boundaries, label paths, or
  label hashes.
- Split leakage risk: artifacts record a split-version placeholder but no
  dataset split is assigned here. Later grouped splitting must operate on
  scenario/template identity, never individual rows.
- Temporal leakage risk: event and ingestion timestamps remain distinct;
  generation does not compute retrospective baselines. The Kusto artifact
  contains a reproducible cutoff fixture for the existing causal wrapper.
- Live-system risk: the generator accepts only local TOML and writes only
  synthetic local artifacts. It has no endpoint, credential, actuation, or
  network interface.
- Reproducibility requirements: all content-affecting inputs are represented in
  the resolved typed configuration. Independent SHA-256-derived streams avoid
  dependence on iteration order, process hash randomization, or wall-clock
  time. Generation timestamps are provenance and are excluded from telemetry
  and label content hashes.
- Claims discipline: row counts and hashes are infrastructure observations,
  not experimental outcomes or performance metrics.

## Proposed design

`configs/scenarios/pilot.toml` will contain one root seed, a fixed UTC start,
version identities, common timing parameters, and explicit parameters for each
pilot family. Strict parsing rejects missing, unknown, wrongly typed, unsafe,
or internally inconsistent values.

A deterministic sampler will map `(seed, stream name, record coordinates)` to
SHA-256 bytes. Those bytes derive opaque IDs, bounded noise, sampling jitter,
and ingestion jitter. Every value is therefore addressable independently: a
new iteration order cannot silently shift later random draws.

Each generated scenario will contain immutable tuples of device profiles,
half-open state intervals, and telemetry events. Issue 005 adds a separate
hidden-label tuple. The aggregate pilot sorts records by stable keys before
serialization.

The writer will create two sibling artifact trees:

```text
data/generated/<dataset-id>/
  iot_telemetry.csv
  device_context.jsonl
  operating_states.jsonl
  manifest.json
  kusto_manifest.json

data/labels/<dataset-id>/
  hidden_labels.jsonl
  resolved_config.json
  manifest.json
```

The public Kusto manifest will follow the existing smoke-fixture contract and
point to `/kustodata/generated/<dataset-id>/iot_telemetry.csv`. The private
tree is never mounted by `docker-compose.yml`. The full resolved configuration
is private because it includes anomaly-injection boundaries owned by issue
005. Public manifests expose only its hash.

## Implementation sequence

### Step 1 — Typed configuration and deterministic primitives

Files:

- `configs/scenarios/pilot.toml`
- `src/cvf_iotql/domain/telemetry.py`
- `src/cvf_iotql/generation/models.py`
- `src/cvf_iotql/generation/config.py`
- `src/cvf_iotql/generation/determinism.py`

Behavior:

- Parse and validate every generation parameter into immutable typed records.
- Derive stable fractions, bounded integers, noise, and opaque identifiers
  from named SHA-256 streams.
- Reject non-UTC starts, invalid intervals, impossible fleet dilution, and
  ingestion/sampling jitter that can cross sampling slots.

Tests:

- Valid and invalid configuration cases.
- Deterministic primitive stability and stream separation.
- Device, timestamp, unit, and identifier model invariants.

Exit condition:

- The committed config loads without side effects and semantically identical
  inputs produce the same configuration hash.

### Step 2 — Normal state schedules and telemetry

Files:

- `src/cvf_iotql/generation/operating_states.py`
- `src/cvf_iotql/generation/pilot.py`

Behavior:

- Generate the sterilizer state cycle, stable fleet publication baselines,
  and running/shutdown flow states.
- Produce separate EventTime and IngestionTime values and preserve sequence
  positions even when issue 005 removes expected samples.

Tests:

- Temperature follows state-dependent normal ranges.
- Normal publication rates stay within configured device variation and noise.
- Shutdown samples are explicit physical zero while running samples are
  positive.
- State schedules are contiguous, half-open, and cover their scenario.

Exit condition:

- Every family has documented normal intervals and all telemetry passes typed
  time/unit validation.

### Step 3 — Canonical artifact writer and CLI

Files:

- `src/cvf_iotql/generation/artifacts.py`
- `src/cvf_iotql/generation/audit.py`
- `src/cvf_iotql/generation/__init__.py`
- `src/cvf_iotql/cli.py`
- `Makefile`
- `README.md`
- `data/README.md`
- `configs/README.md`

Behavior:

- Serialize stable bytes, compute hashes, reject overlapping public/private
  roots, and expose a `DatasetArtifact` accepted by the Kusto backend.
- Generate and validate pilot data through documented CLI and Make commands.

Tests:

- Byte-for-byte reproducibility and exact content hashes.
- Exact 18-field CSV rows in committed mapping order.
- CLI success/failure behavior and public/private root enforcement.

Exit condition:

- A small pilot dataset can be generated locally with no dependency or manual
  conversion and has a Kusto-compatible manifest.

## Validation plan

```bash
make PYTHON=.venv/bin/python format
make PYTHON=.venv/bin/python format-check
make PYTHON=.venv/bin/python lint
make PYTHON=.venv/bin/python typecheck
make PYTHON=.venv/bin/python test
make PYTHON=.venv/bin/python validate-data
make PYTHON=.venv/bin/python generate-pilot
git diff --check
```

Expected observable outcomes:

- Static and unit checks return zero without Docker or Kusto.
- `validate-data` independently generates the same configuration twice and
  confirms equal telemetry and hidden-label hashes while running leakage and
  schema audits.
- `generate-pilot` reports actual local row counts, paths, and hashes and
  creates physically separate public and private trees.
- Re-reading the generated CSV confirms every row has 18 fields and its hash
  matches both manifests.

Recorded validation evidence:

- The first `make PYTHON=.venv/bin/python format` returned zero and formatted
  seven source files. A later run after tests were added formatted four test
  files.
- The first parallel implementation check returned zero for `format-check`,
  strict mypy, and `validate-data`. Ruff lint returned nonzero for two unused
  imports and one function-call default; those implementation defects were
  corrected directly. That initial `validate-data` run observed 368 telemetry
  rows, three labels, telemetry SHA-256
  `b8f95858a3c5425ff06f3f68dbdc991628f7fa135663bae8a436481c1c0f67b8`,
  and label SHA-256
  `a5f30854958f1dca0dc132c68abad569078335888487c15f2c00ce44e6b20aa9`.
- The first check after adding tests kept all 91 unit tests passing but found
  two lint issues in one successive-pair assertion, one import-order issue,
  and strict-mypy errors in two dynamically reconstructed test dataclasses and
  two repeated optional UTC-offset calls. The tests were made statically typed
  without changing generator expectations.
- Final `make PYTHON=.venv/bin/python format-check` — exit 0; 48 files already
  formatted.
- Final `make PYTHON=.venv/bin/python lint` — exit 0; all checks passed.
- Final `make PYTHON=.venv/bin/python typecheck` — exit 0; strict mypy found no
  issues in 48 source/test files.
- Final `make PYTHON=.venv/bin/python test` — exit 0; 91 unit tests passed on
  Python 3.13.12. Pytest collected only `tests/unit`, with no Docker or Kusto
  requirement.
- Final `make PYTHON=.venv/bin/python validate-data` — exit 0; independently
  regenerated the pilot twice and reproduced the same 368 rows, three labels,
  and telemetry/label hashes listed above.
- `make PYTHON=.venv/bin/python generate-pilot` — exit 0; wrote
  `dataset-2b5ee96a6838ade5` with 368 telemetry rows, 15 devices, three hidden
  labels, and physically separate public/private directories.
- Independent `sha256sum` matched both reported hashes. `wc -l` observed 368
  telemetry rows, 15 context records, 25 operating-state intervals, and three
  hidden-label records. An independent CSV field-count check observed zero
  rows with a field count other than 18.
- `.venv/bin/python -m pip check` — exit 0; no broken requirements.
- `git diff --check` — exit 0 after removing one changed README line’s trailing
  Markdown whitespace.

## Progress

- [x] 2026-07-17: Read the required repository, schema, scenario, and research
  guidance and inspected the existing issue-001/002 interfaces.
- [x] 2026-07-17: Confirmed no issue-004 ExecPlan existed and created this plan
  before implementation.
- [x] 2026-07-17: Implemented typed configuration, device/generator models, and deterministic
  primitives.
- [x] 2026-07-17: Implemented normal state schedules and telemetry series.
- [x] 2026-07-17: Implemented canonical artifacts, hashes, CLI, and Make
  commands.
- [x] 2026-07-17: Ran validation, inspected serialized artifacts, and recorded
  actual evidence.

## Discoveries and surprises

- Issue 003 is represented by typed placeholders but does not yet implement its
  full JSON round-trip acceptance criteria. The generator will extend the
  necessary device/time/unit types without claiming all of issue 003 or adding
  unrelated feedback/query serialization.
- The issue-002 Kusto harness already mounts `data/generated/` read-only and
  allowlists `/kustodata/generated`, while deliberately omitting
  `data/labels/`. The generator can therefore integrate without a Compose or
  Kusto schema change.
- The initial code checks exposed only local style/test-typing issues; the
  generated content and all unit behavior tests passed on their first run. The
  failed check evidence is retained above instead of being replaced by final
  results.

## Decision log

- 2026-07-17: Use addressable SHA-256-derived streams instead of a shared
  pseudo-random draw sequence. This makes records reproducible despite loop
  reordering and requires no dependency.
- 2026-07-17: Hash canonical serialized bytes, not Python object
  representations. This makes the evidence independently checkable with
  ordinary SHA-256 tools.
- 2026-07-17: Keep the full resolved scenario configuration private because it
  contains anomaly boundaries. Public artifacts record only the semantic
  configuration hash and non-label provenance.
- 2026-07-17: Keep the Kusto table unchanged. Missing samples are represented
  by absent rows, not nullable placeholders or an anomaly column.

## Outcomes and retrospective

Delivered a strict committed pilot configuration; typed device, timing,
per-family configuration, generated-scenario, provenance, and artifact models;
addressable SHA-256 deterministic streams; contiguous operating-state
schedules; separate event and ingestion timestamps; explicit metric units;
canonical CSV/JSON Lines serializers; public/private manifests; content
hashes; leakage/schema audits; and `generate-pilot`/`validate-data` CLI and Make
commands.

The same committed seed and semantic configuration reproduced identical
telemetry and hidden-label hashes across in-memory generation, temporary audit
writes, and the retained ignored local pilot. Runtime timestamps and Git dirty
state changed only manifests, not content hashes. The generated CSV matched the
existing 18-column Kusto mapping without conversion.

No external Python dependency, credential, cloud endpoint, model code,
training code, query mutation, evaluator metric, or experiment result was
added. Counts and hashes recorded here are artifact-validation observations,
not research outcomes.

Remaining limitations and risks:

- The committed pilot config is one small synthetic template and one root seed;
  it is not evidence of external validity or scenario diversity.
- No train/validation/test split is assigned. Later work must group complete
  scenarios/templates rather than rows.
- `DeviceContext` and operating-state JSON Lines are emitted but only
  `IoTTelemetry` is initialized and ingested by the current Kusto harness.
- Generator-coordinate or serialization changes intentionally alter hashes and
  therefore require an explicit generator/dataset version change.
- Validation ran on Python 3.13.12; a later CI issue should exercise the full
  declared Python 3.11+ range.
