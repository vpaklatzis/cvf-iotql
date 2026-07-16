# CVF-IoTQL: KQL-First Project Package

**Version:** 0.1  
**Prepared:** 2026-07-16  
**Status:** Research-planning package; implementation not yet started

CVF-IoTQL studies whether a language model can learn from **contextualized analyst verbal feedback** to improve executable KQL queries for IoT and cyber-physical time-series analytics without overgeneralizing thresholds, windows, interpolation choices, exclusions, or device-specific assumptions.

The project is deliberately **KQL-first**. SPL is reserved for a later replication phase after the KQL evaluator, scenario oracle, and learning protocol are stable.

## Start here

Read the files in this order:

1. [`PROJECT_BRIEF.md`](PROJECT_BRIEF.md) — project charter, scope, and research contribution.
2. [`AGENTS.md`](AGENTS.md) — durable instructions for Codex and other coding agents.
3. [`PLANS.md`](PLANS.md) — required format for long-running execution plans.
4. [`docs/RESEARCH_PROTOCOL.md`](docs/RESEARCH_PROTOCOL.md) — research questions, baselines, splits, and analysis.
5. [`docs/ENGINEERING_PLAN.md`](docs/ENGINEERING_PLAN.md) — target architecture and implementation sequence.
6. [`BACKLOG.md`](BACKLOG.md) — milestone and issue backlog.
7. [`docs/CODEX_PROMPTS.md`](docs/CODEX_PROMPTS.md) — copy-ready prompts for the Codex agent.

## Package contents

| File | Purpose |
|---|---|
| `README.md` | Orientation and immediate next steps |
| `PROJECT_BRIEF.md` | Scope, contribution, assumptions, and success criteria |
| `AGENTS.md` | Repository-level Codex instructions |
| `PLANS.md` | ExecPlan standard and template |
| `BACKLOG.md` | Milestones, issues, dependencies, and acceptance gates |
| `DECISION_LOG.md` | Initial architecture decisions and ADR template |
| `docs/RESEARCH_PROTOCOL.md` | Experimental design and statistical analysis |
| `docs/DATA_AND_SCHEMAS.md` | Telemetry, labels, feedback episodes, and leakage controls |
| `docs/SCENARIO_CATALOG.md` | Initial IoT scenario families and KQL defect mutations |
| `docs/EVALUATION_PLAN.md` | Query validity, interval metrics, spillover, and reporting |
| `docs/ENGINEERING_PLAN.md` | Repository structure, interfaces, testing, and delivery order |
| `docs/KUSTO_SETUP.md` | Local Kusto emulator setup and limitations |
| `docs/ANNOTATION_GUIDE.md` | How analysts should write contextual verbal feedback |
| `docs/CODEX_PROMPTS.md` | Starter, implementation, and review prompts |
| `docs/EXPERIMENT_MANIFEST_TEMPLATE.md` | Reproducible experiment-record template |
| `docs/REFERENCES.md` | Official Microsoft and OpenAI documentation |

## Project thesis

The project tests a narrow claim:

> A model trained on contextualized analyst critiques can repair future IoT time-series queries more reliably than prompt-only or retrieval-only approaches, while causing less harm on nearby contexts where the critique should not apply.

The core comparison is:

```text
Frozen model
vs. prompt-only feedback
vs. RAG over prior critiques
vs. corrected-query SFT
vs. ordinary preference optimization
vs. contextual preference optimization with preservation examples
```

The key evaluation pair is:

```text
Correction Gain on applicable cases
and
Spillover Harm on non-applicable near twins
```

## Initial scope

The first benchmark uses:

- Azure Data Explorer KQL.
- A local Kusto emulator for correctness and automated integration tests.
- Synthetic, labeled IoT telemetry.
- Hidden anomaly intervals stored separately from query-visible data.
- Three initial scenario families:
  1. State-dependent temperature anomaly.
  2. Device-specific anomaly hidden by fleet aggregation.
  3. Missing telemetry incorrectly treated as zero.
- Native KQL queries rather than a backend-neutral intermediate language.
- No production deployment, live actuation, or automatic containment.

## Immediate repository setup

Create a new repository and copy this package into it:

```bash
mkdir cvf-iotql
cd cvf-iotql
git init
# Copy the contents of this package here.
git add .
git commit -m "docs: establish KQL-first research protocol"
```

Then launch Codex in the repository and give it the first prompt from [`docs/CODEX_PROMPTS.md`](docs/CODEX_PROMPTS.md).

Before code is written, freeze these decisions:

- The initial KQL schema.
- The first three scenario families.
- The hidden-label format.
- The co-primary metrics.
- The allowed and prohibited emulator uses.
- The pilot split strategy.

## Non-negotiable ordering

```text
Research protocol
→ Kusto execution harness
→ deterministic scenario oracle
→ hidden labels
→ controlled query mutations
→ frozen/prompt/RAG baselines
→ parameter adaptation
→ SPL replication
```

Do not generate training data before the query executor and hidden-label evaluator are trustworthy.

## What this package does not contain

This package contains Markdown planning documents only. It does not contain:

- Python source code.
- Docker Compose configuration.
- Synthetic telemetry.
- KQL fixtures.
- Model checkpoints.
- API credentials.
- Completed experimental results.

Those artifacts should be created through the milestones in [`BACKLOG.md`](BACKLOG.md).

## Naming

Use **CVF-IoTQL** as the project name in prose and `cvf_iotql` as the Python package name. CVF means **contextual verbal feedback**.
