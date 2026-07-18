# Codex Prompts

Use these prompts one issue at a time. Keep each task narrow and require Codex to inspect repository instructions before editing.

## 1. Repository bootstrap prompt

```text
Goal

Bootstrap the CVF-IoTQL research repository. Implement only the repository
skeleton, development tooling, typed domain-model placeholders, and a minimal
CLI. Do not implement Kusto integration or model training yet.

Context

Read AGENTS.md, PROJECT_BRIEF.md, PLANS.md, BACKLOG.md, DECISION_LOG.md, and
all files under docs/ before proposing changes. This project studies whether
an LLM can learn from contextualized analyst feedback to improve native KQL
queries for IoT time-series analytics without overgeneralizing corrections.

Constraints

- Defensive research only.
- Synthetic data only.
- Use a typed Python src/ layout.
- Do not add API keys or external service requirements.
- Do not fabricate metrics, example results, or successful experiments.
- Keep unit tests independent of Docker and Kusto.
- Create an ExecPlan for issue 001 before implementation.
- Do not implement SFT, DPO, RAG, SPL, or model-provider code.

Done when

1. The planned repository structure exists.
2. pyproject.toml configures formatting, linting, typing, and testing.
3. A minimal cvf_iotql CLI reports the package version and validates a small
   local configuration.
4. Make targets exist for format-check, lint, typecheck, and test.
5. Unit tests pass from a clean environment.
6. The ExecPlan records decisions, validation evidence, and remaining risks.
7. The final response lists files changed, commands run, and actual outcomes.

Do not claim success from commands you did not run.
```

## 2. Kusto harness prompt

```text
Goal

Implement issue 002: a reproducible Kusto emulator execution harness for
local correctness tests.

Required reading

Read AGENTS.md, PLANS.md, docs/KUSTO_SETUP.md, docs/ENGINEERING_PLAN.md,
docs/DATA_AND_SCHEMAS.md, and the existing issue-002 ExecPlan.

Requirements

- Add a backend protocol and a KQL implementation.
- Add documented local container startup and shutdown commands.
- Add a health check against the emulator management endpoint.
- Add database and IoTTelemetry table initialization from committed scripts.
- Add local-file ingestion for small synthetic fixtures.
- Add query execution with explicit timeout and normalized errors.
- Support explicit analysis_start and analysis_end parameters for causal replay.
- Add a clean-container integration test using a known table and query.
- Keep hidden labels outside the query-visible database.
- Bind the emulator locally where the host supports it.
- Do not report or compare execution timings as performance benchmarks.
- Do not add model code.

Done when

- make smoke-kusto starts or connects to the local emulator, initializes a
  disposable test database, ingests a known fixture, executes a query, and
  verifies exact returned counts.
- Unit tests do not require the emulator.
- Integration tests are clearly marked.
- Failure output explains missing Docker, unsupported architecture, and
  unavailable endpoint cases.
- Relevant tests and checks were actually run and reported.
```

## 3. Scenario-oracle prompt

```text
Goal

Implement deterministic synthetic telemetry generation for the three pilot
scenario families without adding any LLM or training code.

Required reading

Read docs/DATA_AND_SCHEMAS.md, docs/SCENARIO_CATALOG.md,
docs/RESEARCH_PROTOCOL.md, and AGENTS.md. Create or update the issue-004 and
issue-005 ExecPlans as needed.

Requirements

- Implement typed device, state, telemetry, anomaly, and generator models.
- Generate event time and ingestion time separately.
- Store units explicitly.
- Generate query-visible telemetry and hidden labels as separate artifacts.
- Implement the three pilot scenarios:
  1. state-dependent temperature;
  2. per-device rate anomaly hidden by fleet aggregation;
  3. missing telemetry versus true zero.
- Include deterministic seeds and content hashes.
- Do not encode anomaly type in query-visible identifiers.
- Add tests for normal-behavior invariants and anomaly boundaries.

Done when

- The same seed and configuration produce identical artifact hashes.
- Hidden labels are absent from telemetry files and Kusto schema.
- Each scenario has at least one normal interval and one injected anomaly.
- Tests cover unit, time, and missingness semantics.
- A small generated dataset can be ingested through the existing Kusto
  harness without manual edits.
```

## 4. Mutation-engine prompt

```text
Goal

Implement issue 007: controlled KQL query mutations for the pilot scenarios.

Requirements

- Begin with an ExecPlan.
- Implement deterministic mutations for wrong grouping, wrong time bin,
  missing-as-zero, missing operating-state context, global threshold, and
  wrong timestamp where the source query supports them.
- Each mutation must return its code, diagnosis, source preconditions,
  expected behavioral failure, and provenance.
- Add behavior tests showing that the mutated query exhibits the intended
  failure against synthetic telemetry.
- Add an applicable case, a non-applicable near twin, and a malicious
  preservation case for every feedback principle.
- Do not rely only on query-text snapshots.

Done when

- Every mutation is deterministic from its seed.
- Every mutation has positive and negative tests.
- The mutation catalog and docs remain synchronized.
- No hidden labels are exposed to generated queries.
```

## 5. Evaluator prompt

```text
Goal

Implement issue 008: validity, point, interval, correction, and spillover
metrics.

Requirements

- Follow docs/EVALUATION_PLAN.md exactly unless an explicit protocol amendment
  is recorded.
- Implement causal replay and a post-cutoff perturbation test.
- Treat intervals as half-open.
- Implement configurable but frozen overlap tolerance.
- Invalid or non-executable queries receive no behavioral credit.
- Cover duplicate predictions, partial overlaps, cross-device overlap, empty
  predictions, and empty labels.
- Produce machine-readable evaluation records.
- Do not add a composite score as the only output.

Done when

- Edge-case unit tests pass.
- Known-good pilot queries achieve the expected interval outcomes.
- Known-defective queries fail in the expected category.
- Correction Gain and Spillover Harm can be computed from paired episode
  records.
```

## 6. Feedback compiler prompt

```text
Goal

Implement issue 010: compile reviewed analyst feedback episodes into SFT,
preference, transfer, and preservation records.

Requirements

- Preserve episode IDs, provenance, split membership, and source feedback.
- Require apply_when and do_not_apply_when.
- Reject incomplete, low-confidence, or unreviewed records according to the
  configured policy.
- Generate plausible behaviorally wrong rejected outputs.
- Do not generate rejected outputs that are only invalid syntax unless the
  experiment explicitly studies syntax repair.
- Prevent records derived from one seed episode from crossing protected split
  boundaries.
- Add leakage and duplicate checks.

Done when

- Compiled records round-trip through schemas.
- Near-twin preservation records reference their source feedback.
- Leakage tests fail on intentionally contaminated fixtures.
- A dataset manifest records counts by record type, scenario, mutation, and
  split.
```

## 7. Baseline implementation prompt

This combined prompt spans issues 011 and 012. Issue 011 implements only the
frozen and current-feedback prompt-only controls; feedback indexing and RAG
remain issue 012.

```text
Goal

Implement frozen, prompt-only, and RAG baselines through one model-provider
interface and one native evaluator.

Constraints

- Do not implement parameter training in this task.
- Store raw model output before parsing or query execution.
- Equalize candidate count, maximum output length, and retry policy.
- Do not index validation or test feedback in RAG.
- Record retrieved episode IDs and scores.
- Keep provider credentials outside the repository.
- Add a deterministic mock provider for tests.

Done when

- The same evaluation command can run all three methods.
- Every output has a complete manifest.
- Tests verify RAG index isolation and fixed generation budgets.
- Failed parses and executions remain visible in results.
```

## 8. Contextual-adaptation prompt

```text
Goal

Implement SFT, standard preference, and contextual preference adapters using
reversible parameter-efficient training.

Prerequisites

Do not begin unless issues 008, 010, 011, and 012 are complete and the pilot
split is frozen.

Requirements

- One base model across methods unless a protocol amendment says otherwise.
- Separate configurations and checkpoints by method and seed.
- Standard preference training must exclude explicit preservation examples.
- Contextual training must include applicable and non-applicable pairs.
- Record base model, adapter, data, code, and configuration hashes.
- Add a tiny smoke-training path that does not imply substantive success.
- Keep final-test labels unavailable to training and checkpoint selection.

Done when

- Each adapter trains, saves, reloads, and generates through the common
  provider interface.
- At least three seeds can be configured.
- Training and evaluation manifests are complete.
- The final response reports actual runs and any uncompleted criteria.
```

Backlog mapping: SFT is Issue 013, standard preference adaptation is Issue
014, and contextual preference plus preservation is Issue 015. Issue 015's
implementation record is
`plans/015-contextual-preference-preservation-adapter.md`; D-033 and D-034
freeze its preregistered and completed engineering evidence. The contextual
mode uses nine balanced train pairs and reduces to the exact Issue 014
ordinary dataset when disabled. The completed one-step/reload smoke validates
mechanics only and does not constitute the full three-seed research study.

## 9. Research-integrity review prompt

```text
Review this change as a research-integrity auditor, not primarily as a style
reviewer.

Check for:

- training, validation, or test leakage;
- hidden anomaly labels exposed to KQL or model prompts;
- random row-level splitting where grouped splitting is required;
- future observations used in current baselines;
- labels or expected outputs created by the same model being evaluated;
- hard-coded or fabricated result values;
- missing seeds, hashes, or experiment manifests;
- test feedback accidentally included in a RAG index;
- changed metrics or splits after test inspection;
- synthetic data presented as real operational data;
- invalid queries receiving behavioral credit;
- unequal generation budgets between methods.

For each concrete finding, identify the file, explain the scientific impact,
and propose the smallest corrective change. Do not invent findings.
```

## 10. KQL semantics review prompt

```text
Review this change for KQL and time-series semantic errors.

Check specifically:

- DeviceId or other required grouping removed or misplaced.
- EventTime replaced by IngestionTime without justification.
- Future data included in a current baseline.
- Missing samples converted to zero.
- Forward filling across unbounded gaps.
- Operating mode or device class ignored.
- Maintenance exceptions applied globally.
- Unit mismatches.
- Many-to-many join multiplication.
- Bin size incompatible with anomaly duration.
- Queries that pass syntax checks but return no useful rows.
- Misalignment between dynamic series values and timestamps.
- Hidden-label paths or management commands in generated queries.

Report concrete behavioral risks and the tests needed to demonstrate them.
```

## 11. Reproduction review prompt

```text
Starting from a clean checkout, audit whether the documented pilot can be
reproduced without undocumented manual steps.

Verify:

- environment prerequisites;
- container image and architecture requirements;
- Make targets;
- database initialization;
- deterministic data generation;
- ingestion;
- KQL execution;
- hidden-label evaluation;
- experiment manifests;
- report regeneration.

Run the documented commands where permitted. Distinguish commands actually
run from commands inspected only. Do not edit expected outputs merely to make
the workflow pass.
```

## 12. Prompt footer for all implementation tasks

Append this text to implementation prompts:

```text
Do not claim success from tests or commands you did not run. Do not change
expected outputs merely to make a failing implementation appear correct. If
an acceptance criterion cannot be completed, leave the gap visible and
explain the exact blocker and smallest next step.
```
