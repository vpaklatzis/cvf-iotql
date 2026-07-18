# CVF-IoTQL: KQL-First Project Package

**Version:** 0.1
**Prepared:** 2026-07-17
**Status:** Issue 015 contextual-preservation mechanics implemented; substantive experiments not started

CVF-IoTQL studies whether a language model can learn from **contextualized analyst verbal feedback** to improve executable KQL queries for IoT and cyber-physical time-series analytics without overgeneralizing thresholds, windows, interpolation choices, exclusions, or device-specific assumptions.

The project is deliberately **KQL-first**. SPL is reserved for a later replication phase after the KQL evaluator, scenario oracle, and learning protocol are stable.

## Start here

Read the files in this order:

1. [`PROJECT_BRIEF.md`](PROJECT_BRIEF.md) — project charter, scope, and research contribution.
2. [`AGENTS.md`](AGENTS.md) — durable instructions for Codex and other coding agents.
3. [`PLANS.md`](PLANS.md) — required format for long-running execution plans.
4. [`docs/RESEARCH_PROTOCOL.md`](docs/RESEARCH_PROTOCOL.md) — research questions, baselines, splits, and analysis.
5. [`docs/ENGINEERING_PLAN.md`](docs/ENGINEERING_PLAN.md) — target architecture and implementation sequence.
6. [`docs/GEMMA4_MODEL_STRATEGY.md`](docs/GEMMA4_MODEL_STRATEGY.md) — primary model family, RTX 5090 training plan, and Codex gates for issues 011–017.
7. [`BACKLOG.md`](BACKLOG.md) — milestone and issue backlog.
8. [`docs/CODEX_PROMPTS.md`](docs/CODEX_PROMPTS.md) — copy-ready prompts for the Codex agent.

## Local development

CVF-IoTQL requires Python 3.11 or newer. Runtime code has no third-party Python
dependencies. Default formatting, linting, typing, and unit tests do not require
Docker, Kusto, credentials, or another external service.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
make PYTHON=.venv/bin/python format-check
make PYTHON=.venv/bin/python lint
make PYTHON=.venv/bin/python typecheck
make PYTHON=.venv/bin/python test
```

The minimal CLI reports its version and validates the committed synthetic-only
local configuration:

```bash
.venv/bin/cvf_iotql --version
.venv/bin/cvf_iotql validate-config configs/default.toml
```

Generate or validate the deterministic synthetic pilot without Docker or an
external service:

```bash
make PYTHON=.venv/bin/python validate-data
make PYTHON=.venv/bin/python generate-pilot
```

Validate the committed Issue 009 review state without Docker or an external
service:

```bash
make PYTHON=.venv/bin/python validate-feedback
```

The default command validates schema, deterministic mutation/query provenance,
scoped implemented/deferred coverage, hashed active contexts, native evidence
bindings, abstention semantics, preserved v1 draft provenance, and
private-content exclusions. The default review-state artifact derives from the
immutable v2 candidate and contains two independent hash-bound analyst reviews.
It declares seven episodes across six mutation families, including one QD-07
abstention, and identifies QD-08 as deferred rather than absent or implemented.
The rejected v1 catalog remains a hashed source artifact.

The separate `validate-feedback --require-release-ready` profile requires two
independent structured human reviews with complete per-episode attestations and
human-approved confidence. Review does not rewrite the original `llm_draft`
source, `0.4` draft confidence, or `needs_human_review` status. The profile
now passes for all seven episodes. This authorizes Issue 010 compilation under
the frozen policy; it does not rewrite the preserved draft provenance.

Compile the reviewed episodes into deterministic, audited local records without
Docker, Kusto, a model provider, or a training dependency:

```bash
make PYTHON=.venv/bin/python compile-feedback
```

The command writes ignored local artifacts under
`data/compiled/pilot-feedback-compiled-v1/`. Its manifest binds the exact
catalog, policy, compiler configuration, split policy, records SHA-256, and
counts by record type, source scenario, mutation, and split. The current pilot
has 27 non-duplicate records: seven SFT, seven preference, six transfer, and
seven preservation. Two QD-07 source episodes lead to the same feedback-free
transfer payload, so one deterministic copy is retained. Every seed still has
SFT, preference, and preservation supervision. QD-08 appears as explicitly
deferred and generates no record.

`pilot-scenario-family-split-v1` assigns device-rate records to train,
state-temperature records to validation, and missingness records to test. The
compiler rejects protected-group crossings, exact or approximate cross-split
duplicates, duplicate payloads, private-label/final-test prompt content,
ineligible feedback, and rejected KQL that violates the repository's static
native-query policy. These records are data artifacts only; no model has been
trained or evaluated.

Validate the frozen, prompt-only, and RAG policies and public cases without
loading or contacting a model:

```bash
make PYTHON=.venv/bin/python validate-baselines
```

`pilot-baseline-generation-v1` freezes one candidate, zero provider retries,
zero syntax-repair attempts, deterministic non-sampling decoding, a 768-token
output ceiling, and no reranking for all three methods. The validator derives
one case from each of the seven approved SFT seed prompts and reports its
configuration SHA-256 and protected split counts.

`pilot-feedback-retrieval-v1` builds a deterministic, hash-bound index from the
three train-split SFT feedback episodes only. It excludes the current episode,
ranks positive lexical token-set Jaccard matches, retains at most two, and
records every retrieved episode ID, rank, and score. Validation and test
feedback, current feedback, compiler targets, native evidence, expected
behavior, and hidden labels are absent from the index. The validator reports
the policy hash, three-document count, and exact index hash.

The typed `run_baseline_suite` entry point accepts one injected backend-neutral
provider and runs frozen, prompt-only, and RAG with one generation budget and
one optional native evaluator. Frozen omits feedback; prompt-only includes the
current reviewed feedback; RAG includes ranked prior train feedback with its
applicability and preservation scope. Every returned raw response, including
its retrieval disposition and planned causal evaluator context, is atomically
written and hash-verified before strict JSON parsing, KQL extraction, or native
execution. Each method also receives an immutable complete run manifest. Parse,
provider, abstention, and execution failures remain explicit.

The shared native evaluator applies static validation and explicit UTC
`analysis_start`/`analysis_end` bounds, propagates the fixed timeout, normalizes
backend failures, and never returns result rows or hidden labels to the model.
The Issue 011–012 baseline tests use deterministic provider/backend doubles:
those issues loaded no checkpoint, invoked no model, scored no generated KQL,
and claim no baseline result. Issue 013 adds the concrete local Gemma provider
described below. Provider credentials are not part of any committed policy;
local `.env*` files and `secrets/` are ignored, and any optional external
credential must remain outside the repository.

Issue 013 applies the pinned Gemma 4 foundation in
`docs/GEMMA4_MODEL_STRATEGY.md`. It uses
`google/gemma-4-E4B-it@fa62d88df2e6df5efa9d26ad6b3beaea2765f0cd` for
development smoke checks and
`google/gemma-4-12B-it@12ace6d648d72bd41519e140f1185f34d38c7e3d` for the
primary SFT profile. Target IDs ending in `-assistant`, thinking-enabled
profiles, mutable revisions, tokenizer resizing, embedding/output-head
training, validation/test training records, and public Hub publication fail
closed.

Install the optional, exactly pinned local training stack and validate both
configurations without contacting a model:

```bash
.venv/bin/python -m pip install -e '.[training]'
make PYTHON=.venv/bin/python validate-sft-configs
```

`requirements/issue-013-cu130-py313.txt` freezes the complete environment
actually used on the local CPython 3.13/Linux/CUDA 13.0 host. It is explicitly
platform-specific; the optional dependency group remains the portable entry
point for another supported host.

On a CUDA host, the following commands run model preflight and bounded QLoRA
engineering smokes. They are not research experiments or evidence of improved
KQL behavior:

```bash
make PYTHON=.venv/bin/python preflight-gemma4-e4b
make PYTHON=.venv/bin/python SFT_MAX_STEPS=1 smoke-sft-gemma4-e4b
make PYTHON=.venv/bin/python preflight-gemma4-12b
make PYTHON=.venv/bin/python SFT_MAX_STEPS=1 smoke-sft-gemma4-12b
make PYTHON=.venv/bin/python \
  ADAPTER=experiments/outputs/training/<run-id>/adapter \
  verify-gemma4-adapter
```

To include correctness-only native execution, also set
`ADAPTER_VERIFY_NATIVE_ARGS` to the loopback Kusto config and explicit UTC
`--analysis-start`/`--analysis-end` bounds. The planned causal context and
timeout are persisted in the raw artifact before parsing or execution.

Preflight records the official chat-template hash, unchanged vocabulary,
framework/CUDA identity, quantization/dtype, inspected trainable names, and
peak allocated/reserved CUDA memory. SFT selects only the three D-022
train-split SFT records and masks prompt/template/padding tokens. Every run
writes an immutable success or normalized failure manifest under ignored
`experiments/outputs/`; adapters remain local, raw verification output is
stored before parsing, and no credential is committed. The three-record pilot
train partition validates mechanics only and cannot support a substantive
training or effectiveness claim.

Issue 014 adds the standard preferred/rejected branch from the exact frozen
12B SFT checkpoint. Validate all three seed profiles offline with:

```bash
make PYTHON=.venv/bin/python validate-dpo-configs
make PYTHON=.venv/bin/python validate-frozen-sft
```

The profiles select only the three train-split `preference` records for QD-01,
QD-02, and QD-10. Active native evidence is hash-checked outside model-visible
text; preservation, transfer, validation, test, and hidden-label content fail
closed. Prompt strings are rendered with the exact pinned no-thinking
processor before training. A strict audit requires complete prompt-prefix
identity, positive completions, and no truncation under the 2048-token limit.

On the pinned CUDA training host, use a fresh run ID for a bounded smoke and
then verify its adapter with the single-candidate raw-first policy:

```bash
make PYTHON=.venv/bin/python \
  DPO_RUN_ID=<unique-run-id> DPO_MAX_STEPS=1 \
  smoke-dpo-gemma4-12b
make PYTHON=.venv/bin/python \
  DPO_ADAPTER=experiments/outputs/training/<unique-run-id>/adapter \
  DPO_VERIFY_RUN_ID=<unique-verification-id> \
  verify-dpo-adapter
```

The trainer makes the fixed reference an exact frozen storage copy of the
initial SFT adapter before any reference forward pass, persists finite
record-bound reference log probabilities, reloads them, and verifies the
reference hash after optimization. Success and normalized failure manifests,
token audits, diagnostics, Arrow caches, adapters, and raw outputs are local
ignored artifacts.

D-032 records the completed one-step seed-14001 engineering smoke and its sole
strictly parseable, statically valid reload candidate. The candidate was not
natively executed. The three-pair, one-family run establishes mechanics only;
it is not a full multi-seed experiment or evidence of model improvement,
generalization, production readiness, or performance.

Issue 015 adds the contextual preference and preservation branch from the
same frozen SFT checkpoint. Validate its three seed-specific profiles, exact
ordinary reduction, source hash, and balanced train projection offline with:

```bash
make PYTHON=.venv/bin/python validate-contextual-dpo-configs
```

With contextual mode enabled, each of the three train source episodes supplies
an applicable correction, a feedback-free malicious-preservation case, and a
non-applicable near twin. The nine rows have equal weight. Native evidence is
checked outside model-visible text, and non-applicable rows prefer preserving
the original query over importing the active correction. With
`contextual_enabled=false`, the projection is byte-for-byte the Issue 014
ordinary dataset. Profiles and checkpoint roots are separate by method and
seed.

On the pinned local training host, the bounded commands are:

```bash
make PYTHON=.venv/bin/python \
  CONTEXTUAL_DPO_CONFIG=configs/training/gemma4_12b_contextual_dpo_seed_14001.toml \
  CONTEXTUAL_DPO_RUN_ID=<unique-run-id> CONTEXTUAL_DPO_MAX_STEPS=1 \
  smoke-contextual-dpo-gemma4-12b
make PYTHON=.venv/bin/python \
  CONTEXTUAL_DPO_CONFIG=configs/training/gemma4_12b_contextual_dpo_seed_14001.toml \
  CONTEXTUAL_DPO_ADAPTER=experiments/outputs/training/contextual/seed-14001/<unique-run-id>/adapter \
  CONTEXTUAL_DPO_VERIFY_RUN_ID=<unique-verification-id> \
  verify-contextual-dpo-adapter
```

D-034 records the completed sole seed-14001 one-step smoke: all nine reference
records round-tripped, no sequence truncated, the fixed reference stayed
unchanged, and the adapter saved and reloaded through the common provider. One
raw-first QD-02 non-applicable candidate passed strict parsing and static KQL
validation with zero retries or repairs. It was not sent to Kusto or scored
against hidden labels. This is one-family mechanics evidence, not the full
three-seed contextual study or a claim about Correction Gain, Spillover Harm,
preservation quality, generalization, production, or performance.

The generator reads `configs/scenarios/pilot.toml`, creates all three pilot
families, and reports actual row counts and SHA-256 hashes. Query-visible
telemetry, device context, state schedules, and a directly ingestible Kusto
manifest are written under `data/generated/<dataset-id>/`. Hidden anomaly
labels and the resolved anomaly configuration are written separately under
`data/labels/<dataset-id>/`. Both trees are ignored by Git by default.

The canonical issue-006 catalog under `cvf_iotql.query_fixtures` contains
versioned, hash-pinned good and defective native-KQL resources for all three
pilot families. The good queries emit normalized anomaly intervals. Exact
native outputs and hidden-label associations are committed separately under
`tests/fixtures/evaluation/`; that directory is not mounted into Kusto.

The revised mutation catalog preserves six deterministic, oracle-supported
pilot operators and binds each one to an exact canonical fixture ID and
normalized source hash. These are not the complete planned mutation taxonomy.
Native tests compare their interval outputs with private generated anomaly
labels and named normal cases; non-applicable near twins fail closed and
preserve their source output.

The revised boundary is intentionally narrow: arbitrary or modified KQL,
mutation composition, and general KQL parsing are unsupported. QD-08 unsafe
maintenance exclusion is human-approved as deferred under
`adr-defer-qd-08-v1` to issue 022 because no current pilot scenario can validate
its malicious preservation behavior. Issue 022 must add benign
approved-maintenance, outside-window, out-of-scope, and malicious-during-maintenance
cases before QD-08 feedback or training records may exist.

The issue-008 evaluator loads the frozen `pilot-evaluation-v1` policy from
`configs/evaluation/pilot.toml`. It treats intervals as half-open, requires
scenario and device identity, and uses deterministic one-to-one matching at
IoU `0.5` or the private label's onset tolerance. Point metrics use an explicit
opportunity grid; false alerts per device-day use explicit observation
windows. Undefined denominators are serialized as JSON `null`.

Evaluation records preserve validity, point or interval metrics, contextual
failure categories, policy/query hashes, and causal-audit evidence as separate
machine-readable fields. Invalid or non-executable attempts receive no
behavior metrics. Paired episode records compute Correction Gain, Spillover
Harm, and preservation rate overall and by feedback principle; no composite
score is emitted.

The optional Kusto harness is local-only and reserved for native query
correctness. After reviewing the Microsoft emulator license, explicitly accept
it for the current shell and run the disposable smoke workflow:

```bash
export ACCEPT_KUSTO_EULA=Y
make PYTHON=.venv/bin/python smoke-kusto
make PYTHON=.venv/bin/python test-integration
```

The target binds the emulator to `127.0.0.1`, initializes only query-visible
`IoTTelemetry`, ingests the committed synthetic fixture, verifies exact counts
and a causal cutoff, and removes any container and volume it started. It never
mounts `data/labels/` and does not report emulator timings.

The marked integration suite also generates isolated pilot artifacts, ingests
their unedited 18-column CSV through the same hash-verified harness, and checks
canonical good/defective interval queries against private behavior cases.
It also checks all six canonical/mutated interval pairs and their preserved
non-applicable twins. The evaluator integration adds a strictly post-cutoff
visible perturbation and requires the retrospective control to change while
the bounded causal result remains unchanged. These are correctness checks, not
performance benchmarks or experimental results.

## Package contents

| File | Purpose |
|---|---|
| `README.md` | Orientation and immediate next steps |
| `PROJECT_BRIEF.md` | Scope, contribution, assumptions, and success criteria |
| `AGENTS.md` | Repository-level Codex instructions |
| `PLANS.md` | ExecPlan standard and template |
| `BACKLOG.md` | Milestones, issues, dependencies, and acceptance gates |
| `DECISION_LOG.md` | Initial architecture decisions and ADR template |
| `plans/001-repository-bootstrap.md` | Living implementation record for issue 001 |
| `plans/002-kusto-harness.md` | Living implementation record for issue 002 |
| `plans/004-deterministic-telemetry-generator.md` | Living implementation record for issue 004 |
| `plans/005-pilot-anomaly-injection.md` | Living implementation record for the issue-005 pilot scope |
| `plans/006-handwritten-kql-fixtures.md` | Living implementation record for canonical native-KQL fixtures |
| `plans/007-kql-mutation-engine.md` | Living implementation record for issue 007 |
| `plans/008-interval-evaluator.md` | Living implementation record for issue 008 |
| `plans/009-feedback-annotation.md` | Living implementation record for issue 009 and its completed human-review gate |
| `plans/010-feedback-compiler.md` | Living implementation record for issue 010 compilation and leakage controls |
| `plans/011-frozen-prompt-baselines.md` | Living implementation record for issue 011 paired baseline orchestration |
| `plans/012-rag-baseline.md` | Living implementation record for issue 012 train-only RAG and shared three-method orchestration |
| `plans/013-sft-adapter.md` | Living implementation record for issue 013 reversible SFT mechanics |
| `plans/014-standard-preference-adapter.md` | Living implementation record for issue 014 fixed-reference ordinary DPO |
| `plans/015-contextual-preference-preservation-adapter.md` | Living implementation record for issue 015 contextual and preservation DPO |
| `pyproject.toml` | Python packaging and development-tool configuration |
| `Makefile` | Development checks and local Kusto lifecycle entry points |
| `docker-compose.yml` | Loopback-only correctness-test emulator service |
| `configs/default.toml` | Local, KQL-first, synthetic-only bootstrap configuration |
| `configs/backends/kusto.toml` | Strict local emulator configuration |
| `configs/scenarios/pilot.toml` | Versioned deterministic pilot parameters and root seed |
| `configs/evaluation/pilot.toml` | Frozen causal, point-bin, and interval-matching policy |
| `configs/feedback/pilot.toml` | Frozen annotation and human release policy |
| `configs/feedback/compiler-pilot.toml` | Pinned compiler inputs, record types, and protected scenario split |
| `configs/baselines/pilot.toml` | Frozen three-method candidate, retry, decoding, schema, and timeout policy |
| `configs/baselines/rag-pilot.toml` | Frozen train-only retrieval corpus, scorer, top-k, exclusion, and tie-break policy |
| `data/annotations/pilot-feedback-review-candidate-v2.json` | Canonical hash-bound seven-episode SOC review candidate; no reviews appended |
| `data/annotations/pilot-feedback-review-state-v2-r1.json` | Candidate-derived state with one hash-bound SOC analyst review; not release-ready |
| `data/annotations/pilot-feedback-review-state-v2-r2.json` | Release-ready state with two independent accepting analyst reviews |
| `data/annotations/pilot-feedback-drafts-v1.json` | Rejected v1 source retained for immutable provenance |
| `tests/fixtures/evaluation/pilot-feedback-native-evidence-v1.json` | Private native accepted/defective result evidence; never mounted into Kusto |
| `src/cvf_iotql/` | Typed package, domain models, generator, Kusto harness, canonical KQL fixtures, mutations, evaluator, and CLI |
| `tests/unit/` | Unit tests independent of Docker and Kusto |
| `tests/kusto/` | Explicitly marked native emulator integration test |
| `scripts/kusto/` | Committed database, table, and mapping management scripts |
| `docs/RESEARCH_PROTOCOL.md` | Experimental design and statistical analysis |
| `docs/DATA_AND_SCHEMAS.md` | Telemetry, labels, feedback episodes, and leakage controls |
| `docs/SCENARIO_CATALOG.md` | Initial IoT scenario families and KQL defect mutations |
| `docs/EVALUATION_PLAN.md` | Query validity, interval metrics, spillover, and reporting |
| `docs/ENGINEERING_PLAN.md` | Repository structure, interfaces, testing, and delivery order |
| `docs/KUSTO_SETUP.md` | Local Kusto emulator setup and limitations |
| `docs/GEMMA4_MODEL_STRATEGY.md` | Gemma 4 model selection, local QLoRA/DPO profiles, training gates, and Codex handoff |
| `docs/ANNOTATION_GUIDE.md` | How analysts should write contextual verbal feedback |
| `docs/CODEX_PROMPTS.md` | Starter, implementation, and review prompts |
| `docs/EXPERIMENT_MANIFEST_TEMPLATE.md` | Reproducible experiment-record template |
| `docs/REFERENCES.md` | Official Microsoft, Google, Hugging Face, and OpenAI documentation |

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

## Research gates before later implementation

Issue 001 adds infrastructure only. Before scenario, evaluator, or model work,
freeze these decisions through issue 000:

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

## What this bootstrap does not contain

The repository now contains development tooling, typed domain and generator
models, a deterministic three-family synthetic scenario oracle, physically
separate hidden labels, local configuration validation, and a correctness-only
Kusto emulator harness, canonical issue-006 KQL fixtures, controlled mutations,
validity-first point/interval evaluation, a strict feedback annotation workflow,
an audited local feedback compiler, strict model-output parsing, record-first
frozen/prompt-only/RAG orchestration, and concrete local Gemma 4
completion-only QLoRA and fixed-reference ordinary-DPO smoke mechanics. It
still does not contain:

- A completed model baseline run.
- Full research SFT, ordinary-DPO, contextual-preference, or preservation
  training.
- Azure Data Explorer credentials or cloud integration.
- Committed model checkpoints or adapters; local smoke artifacts are ignored.
- API credentials.
- A research adapter selected for behavioral evaluation.
- Completed experimental results.

Those artifacts should be created through the milestones in [`BACKLOG.md`](BACKLOG.md).

## Naming

Use **CVF-IoTQL** as the project name in prose and `cvf_iotql` as the Python package name. CVF means **contextual verbal feedback**.
