# Build the Reproducible Kusto Emulator Harness

**Issue or milestone:** 002 — Kusto emulator harness
**Status:** Completed
**Owner:** Codex
**Created:** 2026-07-16
**Last updated:** 2026-07-16

## Purpose and user-visible outcome

Provide a local-only native KQL correctness harness for synthetic fixtures. A
researcher who has reviewed the Microsoft emulator license will be able to set
`ACCEPT_KUSTO_EULA=Y` and run `make smoke-kusto`. That command will either use
an already healthy local emulator or start the committed Docker Compose
service, create a disposable database, initialize `IoTTelemetry` from committed
KQL scripts, ingest a committed synthetic CSV through a mounted local path,
execute exact count queries, exercise causal bounds, detach the disposable
database, and stop any container it started.

The default unit-test command remains independent of Docker and Kusto.

## Background and repository context

Issue 002 depends on the completed issue-001 bootstrap in
`plans/001-repository-bootstrap.md`. `AGENTS.md` and decisions D-001, D-003,
D-005, D-006, D-009, and D-012 require native KQL, physically separate hidden
labels, causal cutoffs, and correctness-only emulator use. The target backend
boundary is described in `docs/ENGINEERING_PLAN.md`; the query-visible table is
specified in `docs/DATA_AND_SCHEMAS.md`; emulator prerequisites and management
commands are documented in `docs/KUSTO_SETUP.md`.

The user referred to an existing issue-002 ExecPlan, but repository inspection
found only `plans/001-repository-bootstrap.md`. This plan is therefore created
before issue-002 implementation rather than inventing the contents of a missing
document.

Official Microsoft documentation was rechecked on 2026-07-16:

- The emulator is an x86 Linux container requiring SSE4.2/AVX2, 2 GB minimum
  memory, explicit `ACCEPT_EULA=Y`, and an HTTP endpoint on container port 8080.
- Health is checked with `.show cluster` through `/v1/rest/mgmt`.
- Queries may use `/v1/rest/query`; successful v1 responses contain named
  tables with column and row arrays.
- The emulator has no authentication, TLS, managed ingestion, or production
  security controls. Local ingestion commands are supported.
- Local files mounted under `/kustodata` can be ingested with
  `.ingest into table ... (@"/kustodata/...")`.
- Emulator benchmarking is prohibited and its performance profile differs from
  Azure Data Explorer.

Relevant official pages:

- <https://learn.microsoft.com/en-us/azure/data-explorer/kusto-emulator-install>
- <https://learn.microsoft.com/en-us/azure/data-explorer/kusto-emulator-overview>
- <https://learn.microsoft.com/en-us/kusto/api/rest/request>
- <https://learn.microsoft.com/en-us/kusto/api/rest/response>
- <https://learn.microsoft.com/en-us/kusto/api/rest/request-properties>
- <https://learn.microsoft.com/en-us/kusto/management/mappings>

## Scope

- Define typed, SDK-neutral backend request/result/error records and a
  `QueryBackend` protocol.
- Implement a Kusto v1 HTTP client with dependency-injected transport,
  per-request client and server timeouts, response parsing, partial-failure
  detection, and normalized error categories.
- Implement native KQL validation and a `KustoBackend` for health, database and
  table initialization, mapped local-file ingestion, read-only query execution,
  causal replay bounds, and disposable-database detachment.
- Add a strict local-only Kusto configuration and Docker prerequisite checks.
- Add Docker Compose lifecycle commands bound to `127.0.0.1` by default.
- Commit the `IoTTelemetry` table and CSV mapping management scripts.
- Commit a small, clearly synthetic query-visible CSV fixture and a manifest
  with independently checkable counts and a content hash.
- Add `kusto-health`, `kusto-up`, `kusto-down`, `test-integration`, and
  `smoke-kusto` Make targets and matching CLI commands.
- Add unit tests with fake transports and process runners, plus a clearly
  marked Kusto integration test that uses the same smoke workflow.
- Update local setup and repository documentation with exact prerequisites,
  safety limits, and failure behavior.

## Non-goals

- Azure Data Explorer, cloud authentication, credentials, IoT Hub, Event Hubs,
  managed ingestion, production security, or performance benchmarking.
- Scenario generation, anomaly injection, hidden-label ingestion, query
  mutation, evaluation metrics, or experiment reporting.
- KQL repair, model providers, prompts, RAG, SFT, DPO, adapters, training, or
  SPL.
- General management-command execution for generated or user-supplied KQL.
- Proving full causal noninterference; issue 008 owns post-cutoff perturbation
  audits and evaluator-level leakage checks.
- Claiming that a smoke fixture is an experiment or effectiveness result.

## Research-integrity and safety analysis

- Hidden-label exposure risk: Compose mounts only `tests/fixtures/kusto` and
  `data/generated` into the emulator. `data/labels` is neither mounted nor
  referenced. Initialization creates only `IoTTelemetry` and its mapping.
- Split leakage risk: no train, validation, or test split is created. The smoke
  fixture is infrastructure-only and explicitly synthetic.
- Temporal leakage risk: causal execution binds UTC `analysis_start` and
  `analysis_end` values and shadows `IoTTelemetry` with a bounded view. Static
  checks prohibit redefining that view or declaring conflicting parameters.
  This is a harness control, not the later evaluator audit.
- Live-system risk: configuration accepts only loopback HTTP endpoints. Query
  request properties disable external data, external tables, remote entities,
  sandbox execution, and writes. The emulator has no credentials.
- Management risk: lifecycle and schema code executes only fixed commands or
  templates whose database/table/mapping/path values pass strict allowlists.
  Candidate queries are never sent to the management endpoint.
- Emulator limitations: output will describe checks as correctness tests only.
  No elapsed times or comparative timings will be recorded or reported.
- Reproducibility: Compose configuration, schema commands, fixture manifest,
  exact expected counts, request limits, and image reference are committed.
  The resolved image digest can only be recorded after an authorized pull.
- License boundary: startup fails before image pull or container creation unless
  the caller explicitly exports `ACCEPT_KUSTO_EULA=Y`. The agent will not set
  that value on the user's behalf.

## Proposed design

### Semantic backend boundary

`src/cvf_iotql/backends/base.py` will define immutable `HealthStatus`,
`DatasetArtifact`, `IngestionResult`, `ValidationResult`, and `QueryResult`
records, a normalized `BackendError`, and a structural `QueryBackend` protocol.
SDK- or HTTP-specific objects will not escape the KQL adapter.

### Local configuration

`configs/backends/kusto.toml` will hold a versioned loopback endpoint, default
database prefix, request/startup limits, Compose path, schema-script directory,
and smoke-fixture manifest path. Its loader rejects HTTPS, non-loopback hosts,
credentials, unknown fields, unsafe relative paths, invalid database names, and
nonpositive limits.

### HTTP and query safety

The standard-library transport will POST JSON to `/v1/rest/mgmt` and
`/v1/rest/query`. Every request receives a generated client request ID and an
explicit socket timeout. Query requests additionally include a server timeout,
strong consistency, read-only hardline, and options disabling external data,
external tables, remote entities, impersonation, and sandboxed execution.

Static validation rejects empty input, management commands, hidden-label
references, external or remote access, parameter declarations, and attempts to
rebind `IoTTelemetry`. Causal execution requires both or neither UTC boundary.
When supplied, the adapter prepends query parameters and a local
`IoTTelemetry = table("IoTTelemetry") | where ...` binding so candidate table
references see only the configured interval. The analysis end is inclusive,
matching the current causal-replay protocol's `EventTime <= analysis_end` rule.

### Initialization and ingestion

Database names use a strict identifier grammar before interpolation into the
committed database-creation template. Table and mapping scripts have no
runtime-substituted query text. CSV ingestion accepts only a manifest-verified
host file and a normalized container path under `/kustodata/fixtures` or
`/kustodata/generated`. The adapter hashes the source before ingestion and
checks the table row-count delta afterward.

### Container lifecycle and smoke flow

Compose publishes `127.0.0.1:8080`, allocates 4 GB, mounts a disposable named
database volume, mounts query-visible fixture/generated directories read-only,
and does not mount hidden labels. Host prerequisite checks distinguish missing
Docker, unavailable daemon/Compose, unsupported architecture, missing CPU
features, and absent EULA acceptance.

`smoke-kusto` first checks the endpoint. If healthy, it leaves the existing
service running. If unavailable, it performs prerequisites, starts Compose,
and polls health up to the configured startup limit. It then creates a random
disposable database, initializes schema, ingests the fixed fixture, verifies
total and causally bounded row/device counts, and detaches the database. If the
harness started Compose, it shuts down and removes its named volume in a
`finally` path. Status output reports outcomes but never durations.

## Implementation sequence

### Step 1 — Backend protocol and local configuration

Files:

- `src/cvf_iotql/backends/base.py`
- `src/cvf_iotql/backends/kql/config.py`
- `configs/backends/kusto.toml`

Behavior:

- Establish typed semantic interfaces, normalized errors, and strict
  loopback-only configuration.

Tests:

- Validate accepted configuration and failures for external endpoints,
  credentials, unsafe paths, invalid identifiers, and invalid limits.

Exit condition:

- No backend consumer needs an HTTP, Docker, or SDK type.

### Step 2 — HTTP client, KQL validation, and backend implementation

Files:

- `src/cvf_iotql/backends/kql/client.py`
- `src/cvf_iotql/backends/kql/validation.py`
- `src/cvf_iotql/backends/kql/schema.py`
- `src/cvf_iotql/backends/kql/execution.py`
- `scripts/kusto/*.kql`

Behavior:

- Health, management, initialization, mapped ingestion, timeout-bounded query
  execution, normalized errors, and causal query wrapping are implemented.

Tests:

- Fake HTTP responses cover success, HTTP/query failures, partial failures,
  malformed responses, unavailable endpoints, and timeouts.
- Unit tests cover static policy, schema commands, hashes, count deltas, and
  causal parameters without an emulator.

Exit condition:

- All adapter behavior except native engine semantics is unit-testable without
  Docker.

### Step 3 — Lifecycle, fixture, CLI, and Make targets

Files:

- `docker-compose.yml`
- `src/cvf_iotql/backends/kql/docker.py`
- `src/cvf_iotql/backends/kql/smoke.py`
- `src/cvf_iotql/cli.py`
- `tests/fixtures/kusto/*`
- `Makefile`

Behavior:

- Local startup/shutdown, health, initialization, and clean smoke workflows
  are invokable with explicit failure output.

Tests:

- Unit tests cover Docker prerequisite categories and smoke exact-count
  validation with fakes.

Exit condition:

- `make smoke-kusto` implements the required lifecycle and exact checks.

### Step 4 — Native integration test and documentation

Files:

- `tests/kusto/test_clean_container_smoke.py`
- `pyproject.toml`
- `README.md`
- `docs/KUSTO_SETUP.md`

Behavior:

- Emulator tests are marked `integration` and `kusto`; default unit tests do
  not collect them. Documentation distinguishes correctness from performance.

Tests:

- Run all static/unit checks.
- Run endpoint and smoke commands to the extent allowed by explicit EULA
  acceptance, recording any environmental blocker without claiming a native
  pass.

Exit condition:

- Commands, prerequisites, fixture expectations, and known limitations are
  self-contained and evidence is recorded below.

## Validation plan

```bash
.venv/bin/python -m pip install -e '.[dev]'
make PYTHON=.venv/bin/python format-check
make PYTHON=.venv/bin/python lint
make PYTHON=.venv/bin/python typecheck
make PYTHON=.venv/bin/python test
make PYTHON=.venv/bin/python kusto-health
make PYTHON=.venv/bin/python test-integration
ACCEPT_KUSTO_EULA=Y make PYTHON=.venv/bin/python smoke-kusto
git diff --check
```

Expected observable outcomes:

- Static and unit checks return zero without Docker access.
- With no emulator, `kusto-health` returns nonzero and names the unavailable
  loopback endpoint.
- Missing Docker, unsupported architecture/features, daemon/Compose failure,
  and absent EULA acceptance each produce distinct actionable messages.
- Integration tests are not collected by `make test`.
- After explicit EULA acceptance, `smoke-kusto` reports exactly the committed
  fixture's rows/devices and bounded rows/devices, without performance timing.
- The disposable database is detached and a harness-started container is
  removed even if a smoke assertion fails.

These outcomes were measured on an x86_64 host with SSE4.2/AVX2, Docker 29.6.1,
and Compose 5.3.1. EULA acceptance was absent at plan creation; the user later
exported `ACCEPT_KUSTO_EULA=Y`, authorizing the native validation recorded
below.

Recorded validation evidence:

- `make PYTHON=.venv/bin/python format` — exit 0; initially reformatted nine
  files. The final run required no changes.
- Initial `make PYTHON=.venv/bin/python format-check` — exit 0.
- Initial `make PYTHON=.venv/bin/python lint` — nonzero; two UP041 alias
  findings, recorded under discoveries.
- Initial `make PYTHON=.venv/bin/python typecheck` — nonzero; one redundant
  cast, recorded under discoveries.
- Initial `make PYTHON=.venv/bin/python test` — exit 0; 59 unit tests passed.
- Final `make PYTHON=.venv/bin/python format-check` — exit 0; 37 files already
  formatted.
- Final `make PYTHON=.venv/bin/python lint` — exit 0; all checks passed.
- Final `make PYTHON=.venv/bin/python typecheck` — exit 0; no issues in 37
  source files.
- Final `make PYTHON=.venv/bin/python test` — exit 0; 65 unit tests passed on
  Python 3.13.12. Pytest collected only `tests/unit` and did not contact Docker
  or Kusto.
- `docker compose --project-name cvf-iotql --file docker-compose.yml config
  --quiet` — exit 0. The rendered configuration binds host IP `127.0.0.1`,
  passes `ACCEPT_EULA=N` while acceptance is unset, mounts the fixture and
  generated-data directories read-only, and does not mount hidden labels.
- `.venv/bin/python -m pip check` — exit 0; no broken requirements.
- `.venv/bin/python -m cvf_iotql kusto --help` — exit 0; listed health, up,
  initialize, smoke, and down commands.
- `.venv/bin/cvf_iotql kusto health --config
  configs/backends/kusto.toml` — exit 1 as expected with no running endpoint;
  explicitly reported connection refusal at `http://127.0.0.1:8080`.
- `make PYTHON=.venv/bin/python kusto-up` — nonzero before Compose mutation;
  explicitly required reviewed EULA acceptance via
  `ACCEPT_KUSTO_EULA=Y`.
- `.venv/bin/cvf_iotql kusto smoke --config
  configs/backends/kusto.toml` — exit 1 before image pull or container start;
  reported both the unavailable endpoint and missing explicit EULA acceptance.
- `make PYTHON=.venv/bin/python test-integration` — nonzero; collected the one
  test marked `integration` and `kusto`, then failed with the same EULA message
  before native execution.
- `docker image inspect
  mcr.microsoft.com/azuredataexplorer/kustainer-linux:stable` — exit 1; the
  documented `stable` tag did not exist in MCR at validation time.
- First authorized `smoke-kusto` attempt with the normal Docker configuration —
  nonzero before pull because `~/.docker/config.json` references the absent
  `docker-credential-desktop` helper. The global Docker configuration was not
  modified.
- Authorized pull with an isolated temporary `DOCKER_CONFIG` and the `stable`
  tag — nonzero because MCR returned `not found`. No expected fixture behavior
  was changed.
- Authorized pull with the `latest` tag downloaded the image, started the
  container, then exposed an unnormalized `ConnectionResetError` during engine
  warm-up. Cleanup still removed the harness container and volume. The
  transport was corrected to normalize all `OSError` connection failures and a
  regression test was added.
- Post-correction smoke with the cached `latest` image — exit 0; initialized a
  disposable database and `IoTTelemetry`, created the CSV mapping, ingested the
  local fixture, observed exactly `rows=4`, `devices=2`, `causal_rows=3`, and
  `causal_devices=2`, detached the database, and removed the harness-started
  container and volume.
- `docker image inspect
  mcr.microsoft.com/azuredataexplorer/kustainer-linux:latest` — exit 0; resolved
  `mcr.microsoft.com/azuredataexplorer/kustainer-linux@sha256:38caa54fe4e322abd593545ad2f84fa4d1bd7964d7c59067da7be17c4e7a567c`.
  That validated x86_64 digest is now the Compose default.
- Pinned-image `ACCEPT_KUSTO_EULA=Y make PYTHON=.venv/bin/python smoke-kusto`
  with the normal Docker configuration — exit 0 with the same exact counts and
  cleanup observations.
- From the package directory one level above the repository,
  `ACCEPT_KUSTO_EULA=Y make -C cvf-iotql PYTHON=.venv/bin/python smoke-kusto`
  — exit 0 with the same observations. This is the verified correction for the
  user's initial `No rule to make target` invocation.
- Pinned-image `ACCEPT_KUSTO_EULA=Y make PYTHON=.venv/bin/python
  test-integration` — exit 0; the one test marked `integration` and `kusto`
  passed against a clean harness-started container.
- `docker ps --all --filter name=cvf-iotql-kusto` and
  `docker volume ls --filter name=cvf-iotql` — exit 0 with no matching container
  or volume, confirming the blocked attempts did not create emulator state.
- `sha256sum tests/fixtures/kusto/iot_telemetry.csv` produced
  `d12f600701eec02742f9f6f0f360831af289bd549dbbc58a0f5b8efd1d19f9a6`,
  matching the committed manifest. An independent unit test also derives the
  four total rows, two devices, three bounded rows, and two bounded devices
  directly from the 18-column CSV.
- `git diff --check` — exit 0 after removing one trailing-space defect in the
  new ADR entry.

## Progress

- [x] 2026-07-16: Re-read all required local instructions and schema/backend
  guidance.
- [x] 2026-07-16: Confirmed the referenced issue-002 plan was absent and
  created this plan before implementation.
- [x] 2026-07-16: Rechecked current official Microsoft emulator, REST,
  ingestion, and limitation documentation.
- [x] 2026-07-16: Inspected host architecture, CPU features, Docker daemon, and
  Compose availability without changing container state.
- [x] 2026-07-16: Implemented typed backend, configuration, client,
  validation, schema, timeout, and normalized-error behavior.
- [x] 2026-07-16: Implemented lifecycle, fixture, smoke workflow, CLI, and Make
  targets.
- [x] 2026-07-16: Added 65 isolated unit tests and one test marked
  `integration` and `kusto`.
- [x] 2026-07-16: Ran all non-native validation and reviewed scope, imports,
  Compose rendering, fixture derivation, hidden-label boundaries, and claims.
- [x] 2026-07-16: Preserved the EULA, Docker credential-helper, missing tag, and
  connection-reset failures and their corrections.
- [x] 2026-07-16: Ran pinned-image native smoke and integration validation after
  explicit user EULA acceptance; both passed and cleaned their container state.
- [x] 2026-07-16: Recorded the validated image digest and completed this plan.

## Discoveries and surprises

- The issue-002 ExecPlan named in the request does not exist in this worktree.
- The host meets documented architecture and CPU requirements and its Docker
  daemon is reachable. EULA acceptance was initially absent and was later
  explicitly provided by the user.
- Microsoft documents v1 response tables directly, allowing a small typed HTTP
  adapter without adding the Kusto SDK as a runtime dependency.
- The emulator supports local ingestion commands but not managed ingestion;
  therefore the fixture path must be visible inside the container.
- HTTP 200 means processing started, not necessarily that a query completed.
  The client must inspect `QueryStatus` tables for partial failures.
- The first isolated validation pass formatted nine files and then found two
  Ruff UP041 findings (`socket.timeout` aliases `TimeoutError`) plus one mypy
  redundant `Path` cast. Formatting and all 59 unit tests passed in that same
  pass. These failures are retained here and corrected directly; no expected
  fixture behavior was changed.
- The user's Docker configuration names `docker-credential-desktop`, but that
  executable is absent. An isolated temporary Docker configuration allowed the
  public MCR pull without modifying user state. Once cached, pinned-image smoke
  runs succeeded with the normal Docker configuration.
- The documented `stable` image tag returned `not found`; `latest` resolved.
  Native validation pinned the resolved x86_64 digest rather than retaining a
  mutable tag.
- The emulator resets some HTTP connections during warm-up. Catching only
  `URLError` and timeout types was insufficient; all transport-level `OSError`
  failures now normalize to retryable endpoint unavailability.

## Decision log

- 2026-07-16: Use the standard-library HTTP client and dependency-injected
  transport instead of adding the Kusto SDK. This keeps runtime dependencies
  empty and the local protocol surface unit-testable; revisit if native REST
  framing grows beyond the v1 contract.
- 2026-07-16: Keep management commands behind fixed initialization/ingestion
  methods. A generic management-command API would unnecessarily expose
  destructive behavior to callers.
- 2026-07-16: Use request properties as defense in depth in addition to static
  validation. Static text checks alone cannot enforce read-only or block every
  external/remote operator.
- 2026-07-16: Use an inclusive `analysis_end` because D-012 and the research
  protocol currently specify `EventTime <= analysis_end`; interval-label
  half-open semantics remain separate.
- 2026-07-16: Require explicit caller EULA acceptance and never write an
  acceptance value into tracked configuration.
- 2026-07-16: Replace the unavailable `stable` tag with `latest` only for the
  authorized discovery pull, then pin the successfully validated x86_64 digest
  `sha256:38caa54fe4e322abd593545ad2f84fa4d1bd7964d7c59067da7be17c4e7a567c`.
  Keep `KUSTO_IMAGE` as an explicit update-testing override.
- 2026-07-16: Record the SDK-neutral REST boundary in accepted decision D-013
  in `DECISION_LOG.md` because it affects future backend consumers.

## Outcomes and retrospective

Delivered the full issue-002 code and documentation surface: an SDK-neutral
backend protocol, restricted v1 REST client, query validator, local KQL adapter,
committed schema/mapping scripts, hash-verified synthetic fixture, loopback
Compose service, lifecycle checks, causal bounds, CLI/Make commands, isolated
unit coverage, and a marked native integration test. Runtime Python
dependencies remain empty. No model code, cloud integration, credential,
hidden-label mount, generated research metric, or emulator timing was added.

The implementation remained within the initial design. Two review refinements
were added: fixture expectations are independently derived from the committed
CSV instead of trusted from mocks, and native ingestion responses with
`HasErrors=true` fail before behavioral checks. The mapping script uses the
documented adjacent-string form to avoid relying on multiline quoted strings.

After explicit user license acceptance, the native smoke and marked integration
test both passed against the pinned image. The observed native path covered
database creation, table and mapping initialization, mounted local-file
ingestion, unrestricted exact counts, causal table shadowing and parameter
binding, database detachment, and container/volume cleanup. No emulator
duration was captured or interpreted as performance evidence.

Remaining risks:

- The user's global Docker configuration still references a missing
  `docker-credential-desktop` executable. Cached pinned-image runs work, but a
  future pull after image removal requires repairing that user-level Docker
  configuration or selecting a valid isolated `DOCKER_CONFIG`; the repository
  must not silently rewrite it.
- The Compose health check assumes `curl` is present in the emulator image; the
  authoritative host-side Python health loop succeeded, but the container's
  own healthcheck state was not separately asserted before cleanup.
- Connecting to an independently started emulator requires the same fixture
  mount paths. Detached disposable database files may remain in that external
  emulator's storage because the harness does not have authority to delete
  arbitrary host files.
- Full future-data perturbation auditing remains issue 008; this harness
  supplies and enforces the cutoff interface but does not constitute the
  evaluator-level leakage proof.
