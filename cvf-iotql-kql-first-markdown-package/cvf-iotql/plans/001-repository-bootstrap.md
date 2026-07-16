# Bootstrap the CVF-IoTQL Repository

**Issue or milestone:** 001 — Repository bootstrap
**Status:** Completed
**Owner:** Codex
**Created:** 2026-07-16
**Last updated:** 2026-07-16

## Purpose and user-visible outcome

Turn the Markdown-only research package into an installable, typed Python
project without beginning any query-execution or model work. A researcher will
be able to install the project in a local virtual environment, run
`cvf_iotql --version`, validate the committed local configuration with
`cvf_iotql validate-config`, and invoke formatting, linting, typing, and unit
test checks through `make`.

## Background and repository context

Issue 001 is the first engineering issue in `BACKLOG.md` and depends formally
on issue 000, the protocol freeze. The repository currently contains planning
documents only. `docs/ENGINEERING_PLAN.md` defines the eventual `src/` layout,
artifact directories, and tool commands. `docs/DATA_AND_SCHEMAS.md` names the
domain records that later issue 003 will finalize. `AGENTS.md` requires typed
Python, synthetic-only data, explicit UTC time semantics, separate hidden
labels, and no external dependency in unit tests.

Several issue-000 governance items remain visibly unresolved, including the
decision-owner placeholders in `PROJECT_BRIEF.md`. This bootstrap does not
resolve or bypass those research decisions. It establishes only development
infrastructure and deliberately non-final domain contracts.

## Scope

- Add installable Python packaging under `src/cvf_iotql`.
- Add a standard-library CLI that reports the package version and validates a
  committed TOML configuration.
- Add typed domain-model placeholders for telemetry, device context,
  operating-state and hidden-anomaly intervals, feedback, query artifacts,
  execution results, and experiment manifests.
- Enforce only foundational invariants already fixed by repository policy:
  UTC-aware timestamps, half-open non-empty intervals, explicit units,
  non-empty applicability and non-applicability conditions, and bounded
  confidence.
- Add the planned top-level configuration, test, artifact, report, and source
  package directories, using marker or explanatory files where implementation
  belongs to later issues.
- Configure Ruff, mypy, and pytest and expose the issue-001 Make targets.
- Add unit tests that need neither Docker nor Kusto.
- Update contributor-facing documentation to describe only commands that
  actually exist.

## Non-goals

- Kusto, KQL parsing, query execution, Docker, or external services.
- Scenario generation, anomaly injection, mutations, metrics, or evaluation.
- SFT, DPO, RAG, SPL, adapters, model providers, prompts, or training code.
- Final issue-003 schemas, JSON persistence, synthetic fixtures, or experiment
  results.
- Resolving protocol-freeze ownership or changing research outcomes, metrics,
  split policy, or milestone gates.

## Research-integrity and safety analysis

- Hidden-label exposure risk: query-visible telemetry and hidden anomaly
  placeholders will live in separate modules and no fixture data will be
  created. The telemetry model will not include anomaly-label fields.
- Split leakage risk: no datasets or splits are created in this issue.
- Temporal leakage risk: UTC and interval-boundary invariants are represented,
  but causal replay is deferred; no evaluator is implemented.
- Live-system risk: runtime dependencies remain standard-library-only and the
  configuration contains local paths, not service endpoints or credentials.
- Synthetic-data provenance: the default configuration explicitly requires
  synthetic-only operation. No generated data or claimed provenance is added.
- Reproducibility requirements: Python support and development tools are
  declared in `pyproject.toml`; validation will be repeated in a newly created
  virtual environment.
- Feedback overgeneralization risk: feedback placeholders require both
  `apply_when` and `do_not_apply_when`, but no compiler or adaptation behavior
  is introduced.

## Proposed design

`pyproject.toml` will define an installable `cvf-iotql` distribution with no
runtime dependencies and a `cvf_iotql` console script. Development-only extras
will contain Ruff, mypy, and pytest. The Makefile will call these tools through
the selected `PYTHON` interpreter so checks can run from an isolated virtual
environment without global installations.

`configs/default.toml` will contain a small versioned local schema: project
identity, the currently approved `kql` backend label, a mandatory
`synthetic_data_only = true` safety flag, and a repository-relative generated
data directory. `cvf_iotql.config` will parse it with `tomllib`, reject missing
or wrongly typed fields, reject unsupported backends and non-local data roots,
and return an immutable typed configuration. Validation reads configuration
only; it does not create directories or contact a service.

Domain placeholders will be frozen, slotted dataclasses. They provide typed
names for subsequent interfaces without claiming that issue 003 is complete.
Small shared validation helpers will encode only repository-wide invariants.
Hidden anomaly records remain structurally separate from telemetry records.

Future implementation areas such as backends, generation, mutation,
evaluation, feedback compilation, and models will be represented only by
package boundaries or directory markers. Their planned implementation modules
will not be stubbed with misleading callable behavior.

The CLI will use `argparse`. `--version` will print the distribution version.
`validate-config [PATH]` will print a short success message and return zero for
a valid local file; parsing or policy errors will be reported to standard
error with a nonzero return code and no traceback.

## Implementation sequence

### Step 1 — Package and repository skeleton

Files:

- `pyproject.toml`
- `.gitignore`
- planned directories under `configs/`, `src/`, `tests/`, `data/`,
  `experiments/`, and `reports/`

Behavior:

- The distribution installs from the `src/` layout.
- Generated and environment-local artifacts are ignored while explicit marker
  files remain tracked.

Tests:

- Installation and import are exercised during clean-environment validation.

Exit condition:

- The package imports from an isolated editable install and the intended
  issue-001 directory boundaries are present.

### Step 2 — Typed configuration, CLI, and domain placeholders

Files:

- `configs/default.toml`
- `src/cvf_iotql/config.py`
- `src/cvf_iotql/cli.py`
- `src/cvf_iotql/__main__.py`
- `src/cvf_iotql/domain/*.py`

Behavior:

- Version reporting and local configuration validation work without external
  services.
- Domain records expose typed fields and foundational safety invariants only.

Tests:

- Unit tests cover valid and invalid configuration, CLI exit behavior, UTC
  timestamps, interval boundaries, label separation, and feedback scope.

Exit condition:

- Valid local inputs are accepted and representative unsafe or malformed
  inputs fail with explicit errors.

### Step 3 — Development commands and documentation

Files:

- `Makefile`
- `README.md`
- `PACKAGE_MANIFEST.md`
- `tests/unit/*.py`

Behavior:

- `format-check`, `lint`, `typecheck`, and `test` are stable Make targets.
- Documentation no longer describes the repository as Markdown-only and does
  not imply that later milestone commands exist.

Tests:

- Each Make target is run using the isolated environment.

Exit condition:

- Tool configuration is centralized in `pyproject.toml` and documented setup
  matches the implemented commands.

### Step 4 — Validation, review, and plan closure

Files:

- `plans/001-repository-bootstrap.md`

Behavior:

- Actual command outcomes, implementation decisions, discoveries, and
  remaining limitations are recorded without invented evidence.

Tests:

- Re-run all four Make targets after the final edit and exercise the installed
  CLI against both valid and invalid configuration.

Exit condition:

- The diff has been reviewed for hidden-label exposure, unsupported claims,
  external-service coupling, and out-of-scope model or backend code.

## Validation plan

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
make PYTHON=.venv/bin/python format-check
make PYTHON=.venv/bin/python lint
make PYTHON=.venv/bin/python typecheck
make PYTHON=.venv/bin/python test
.venv/bin/cvf_iotql --version
.venv/bin/cvf_iotql validate-config configs/default.toml
```

An additional invalid configuration invocation will be run and must return a
nonzero exit status with a concise validation message.

Expected observable outcomes:

- Installation completes without adding a runtime dependency or requesting a
  credential.
- All four Make targets return zero.
- Unit tests run without Docker or Kusto.
- The CLI prints the package version and confirms the committed configuration.
- Invalid configuration is rejected without a traceback.

These are planned outcomes until command evidence is recorded below.

Recorded validation evidence from the isolated `.venv` created for this issue:

- `python3 -m venv .venv` — exit 0.
- `.venv/bin/python -m pip install -e '.[dev]'` — exit 0; built and
  installed `cvf-iotql 0.1.0` with development tools and no runtime
  requirements.
- Initial `make PYTHON=.venv/bin/python format-check` — exit 2; Ruff identified
  two files requiring formatting.
- Initial `make PYTHON=.venv/bin/python lint` — exit 0.
- Initial `make PYTHON=.venv/bin/python typecheck` — exit 2; strict mypy found
  one unreachable fallback return in `cli.py`.
- Initial `make PYTHON=.venv/bin/python test` — exit 0; 18 tests passed.
- `make PYTHON=.venv/bin/python format` — exit 0; reformatted the two reported
  files.
- Final `make PYTHON=.venv/bin/python format-check` — exit 0; 22 files already
  formatted.
- Final `make PYTHON=.venv/bin/python lint` — exit 0; all checks passed.
- Final `make PYTHON=.venv/bin/python typecheck` — exit 0; no issues in 22
  source files.
- Final `make PYTHON=.venv/bin/python test` — exit 0; 18 tests passed on Python
  3.13.12 with no Docker or Kusto process involved.
- `.venv/bin/cvf_iotql --version` and
  `.venv/bin/python -m cvf_iotql --version` — exit 0; both printed
  `cvf_iotql 0.1.0`.
- `.venv/bin/cvf_iotql validate-config configs/default.toml` — exit 0; reported
  backend `kql` and `synthetic_data_only=true`.
- `.venv/bin/cvf_iotql validate-config configs/does-not-exist.toml` — exit 2 as
  intended; reported the missing file without a traceback.
- `.venv/bin/python -m pip check` — exit 0; no broken requirements found.

## Progress

- [x] 2026-07-16: Read `AGENTS.md`, `PROJECT_BRIEF.md`, `PLANS.md`,
  `BACKLOG.md`, `DECISION_LOG.md`, and every file under `docs/`.
- [x] 2026-07-16: Identified issue-001 scope and issue-000 dependency risk.
- [x] 2026-07-16: Created this ExecPlan before implementation.
- [x] 2026-07-16: Created the package and repository skeleton.
- [x] 2026-07-16: Implemented configuration, CLI, and domain placeholders.
- [x] 2026-07-16: Added development tooling and 18 isolated unit tests.
- [x] 2026-07-16: Validated installation and all required targets from a new
  virtual environment.
- [x] 2026-07-16: Reviewed imports, artifact boundaries, configuration safety,
  unsupported claims, and the final repository diff.

## Discoveries and surprises

- The supplied project is nested under
  `cvf-iotql-kql-first-markdown-package/cvf-iotql` rather than being located at
  the workspace root. All implementation paths in this plan are relative to
  that actual Git repository root.
- The repository is a pristine Markdown planning package; no existing code or
  user modifications need to be preserved at plan creation time.
- Issue 000 is listed as a dependency, but owner placeholders remain unset.
  This does not prevent non-semantic scaffolding, but it remains a gate for
  later research implementation.
- The first clean-environment validation run found two formatting differences
  and one strict-mypy error: a fallback return after `argparse.error` was
  unreachable. Ruff lint and all 18 unit tests passed in that same run. The
  failure evidence is retained here; the formatter and a one-line control-flow
  correction are part of the implementation rather than hidden test changes.

## Decision log

- 2026-07-16: Use Python 3.11 or newer so TOML parsing is available through
  `tomllib`; this avoids a runtime configuration dependency.
- 2026-07-16: Use `argparse` and immutable dataclasses from the standard
  library. Alternatives such as Typer and Pydantic would add dependencies
  before their value is established.
- 2026-07-16: Treat domain types as placeholders with only cross-cutting policy
  invariants. Full serialization and schema compatibility remain issue 003.
- 2026-07-16: Do not add `docker-compose.yml`, KQL adapter stubs, provider
  interfaces, or training scripts. Their presence would blur issue ownership
  and could imply unsupported behavior.
- 2026-07-16: Keep experiment manifests visible to source control so failed and
  negative runs can later be preserved; ignore generated experiment outputs by
  default. Alternatives that ignored both directories conflicted with the
  repository's research-record retention policy.
- 2026-07-16: Preserve `PACKAGE_MANIFEST.md` as an explicitly historical
  handoff manifest instead of rewriting its original checksums as a live
  repository inventory.

## Outcomes and retrospective

Delivered an installable, typed `src/` package; planned configuration, test,
artifact, report, and future-component boundaries; a strict synthetic-only
local configuration loader; a version/configuration CLI; domain placeholders;
development-tool configuration; and unit tests. Runtime code imports only the
Python standard library and local package modules. No telemetry, hidden-label
fixture, experiment result, metric, external endpoint, credential, Kusto
integration, or model/training implementation was added.

The implementation followed the original design. The only corrective loop was
the recorded first validation run: formatting was applied and an unreachable
CLI fallback was removed. Expected outputs and research documents were not
changed to conceal either failure.

Validation evidence is listed in the validation section above. The final
required checks all returned zero, and the deliberately invalid CLI call
returned two.

Remaining limitations and risks:

- Issue 000 is not demonstrably complete: decision-owner placeholders remain
  unset. This is still a gate for semantic research implementation.
- Domain classes are intentionally placeholders. They do not yet provide the
  issue-003 JSON schemas, round-trip serialization, full controlled
  vocabularies, or complete provenance validation.
- Development dependencies have compatible lower bounds but no lock file, so
  future clean environments may resolve newer tool versions. The versions used
  in this validation were mypy 2.3.0, pytest 9.1.1, and Ruff 0.15.22.
- Validation covered Python 3.13.12 only, despite the declared Python 3.11+
  support range. A later CI issue should add a version matrix.
- Docker, Kusto, integration tests, data validation, scenario generation, and
  experimental reproduction remain intentionally unavailable until their
  backlog issues are implemented.
