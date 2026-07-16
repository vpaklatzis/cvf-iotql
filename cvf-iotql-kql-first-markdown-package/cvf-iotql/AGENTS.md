# AGENTS.md

## Mission

CVF-IoTQL is a defensive research repository studying whether language models can learn to refine KQL-based IoT time-series anomaly queries from contextualized analyst feedback without overgeneralizing that feedback.

Read these files before proposing or implementing changes:

1. `PROJECT_BRIEF.md`
2. `PLANS.md`
3. `docs/RESEARCH_PROTOCOL.md`
4. `docs/DATA_AND_SCHEMAS.md`
5. `docs/EVALUATION_PLAN.md`
6. `DECISION_LOG.md`

## Safety boundaries

- Work only with synthetic, public, or explicitly authorized laboratory data.
- Do not connect to, scan, control, or modify live third-party IoT or OT systems.
- Do not implement automatic actuation, blocking, containment, or destructive response.
- Do not add credentials, private telemetry, internal hostnames, identities, or customer details to source, fixtures, prompts, logs, or commits.
- Treat model-generated KQL as untrusted until it passes validation and native execution.
- Keep security use cases defensive: anomaly detection, monitoring, investigation, and query quality.
- Stop and report the issue if a task would require unauthorized access or live control-system interaction.

## Research-integrity requirements

- Never train on validation or test records.
- Split by scenario family, generator template, mutation family, and source query as appropriate; never rely on random row-level splits.
- Keep hidden anomaly labels physically and logically separate from query-visible telemetry.
- Never let the same unverified LLM output create both the target label and the evaluation judgment.
- Record random seeds, dataset version, split version, Git commit, model identifier, adapter configuration, generation settings, and evaluator version for every experiment.
- Preserve failed experiments and negative results in manifests.
- Do not change primary metrics, test splits, or stopping criteria after viewing final test results.
- Clearly label synthetic, generated, inferred, analyst-authored, and analyst-reviewed artifacts.
- Do not hard-code expected model results into reports or tests.
- Do not edit golden outputs merely to make an incorrect implementation pass.

## Backend rules

- KQL is the only implementation backend until the KQL core study is frozen.
- Use native KQL as the evaluated artifact; do not introduce a backend-neutral query language in the initial study.
- Use the Kusto emulator for local correctness and automated integration tests only.
- Never report emulator timings as Azure Data Explorer performance measurements.
- The emulator has no production security controls; bind it only to the local development environment.
- SPL support begins only after the milestone gate in `BACKLOG.md` is satisfied.

## Data rules

- Telemetry timestamps must be timezone-aware and normalized to UTC at storage boundaries.
- Preserve device event time and ingestion time as separate fields.
- Units must be explicit; unit conversions must be deterministic and tested.
- Missing observations are not automatically equivalent to zero.
- Scenario generation must be deterministic from a recorded seed.
- The same seed and configuration must produce identical telemetry and label hashes.
- Every feedback episode must include `apply_when` and `do_not_apply_when` conditions.
- Every exclusion or maintenance exception must have a malicious preservation case.

## Engineering conventions

- Use typed Python and a `src/` package layout.
- Prefer small modules with explicit interfaces and dependency injection around external services.
- Keep scenario generation, KQL execution, model invocation, training, and evaluation separate.
- Use structured domain models for telemetry, anomaly intervals, feedback episodes, query artifacts, and experiment results.
- Add unit tests for every mutation and metric.
- Add integration tests for complete generate → ingest → query → evaluate workflows.
- Avoid new dependencies unless the task explains the need and records the decision.
- Keep generated data, model outputs, and reports outside source directories.
- Normalize and hash experiment inputs where practical.
- Do not silently change public schemas or command-line interfaces.

## Expected repository commands

The implementation should eventually expose:

```text
make format-check
make lint
make typecheck
make test
make test-integration
make validate-data
make smoke-kusto
make reproduce-pilot
```

Until a command exists, do not claim it was run. Add the command through the appropriate backlog issue.

## ExecPlans

For complex features, multi-file changes, milestone work, schema changes, evaluator changes, or significant refactors, create and maintain an ExecPlan that follows `PLANS.md`.

An ExecPlan is a living implementation document. Update its progress, discoveries, decisions, validation evidence, and outcomes while working. Do not treat the initial plan as immutable.

## Agent workflow

1. Inspect the repository and active instructions.
2. Restate the task in repository terms.
3. Identify relevant decisions, schemas, and milestone gates.
4. Write or update an ExecPlan when required.
5. Implement the smallest coherent change.
6. Run relevant validation commands.
7. Review the diff for data leakage, semantic errors, and unsupported claims.
8. Update documentation and the decision log when behavior or interfaces change.
9. Report files changed, commands run, test outcomes, assumptions, and unresolved risks.

## Review priorities

Prioritize findings in this order:

1. Training/test leakage or hidden-label exposure.
2. Incorrect time semantics or future-data leakage.
3. Unsafe overgeneralization of exclusions or thresholds.
4. KQL that parses but changes intended behavior.
5. Missing reproducibility metadata.
6. Privacy or credential exposure.
7. Reliability and test coverage.
8. Maintainability and style.

## Definition of done

A task is complete only when:

1. Its acceptance criteria are satisfied.
2. Relevant tests were actually run and passed, or failures are reported plainly.
3. Documentation and schemas are current.
4. No test-data leakage or hidden-label exposure was introduced.
5. The change is reproducible from a clean checkout or its external prerequisites are documented.
6. Experiment artifacts include required provenance.
7. The final summary lists files changed, commands run, results, assumptions, and remaining risks.

Do not claim success from tests or experiments that were not run.
