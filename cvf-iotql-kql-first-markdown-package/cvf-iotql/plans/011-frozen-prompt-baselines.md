# Frozen and prompt-only baselines

**Issue or milestone:** 011
**Status:** Completed
**Owner:** Codex
**Created:** 2026-07-17
**Last updated:** 2026-07-17

## Purpose and user-visible outcome

Issue 011 establishes the inference boundary used by the first two research
controls. A researcher will be able to give the same reviewed pilot case to a
backend-neutral model provider and run either:

- a frozen baseline, which receives no analyst feedback; or
- a prompt-only baseline, which receives the current reviewed feedback.

Both methods will use one frozen generation policy. Every provider response
will be durably recorded before JSON parsing, KQL extraction, static
validation, or native execution. Machine-readable attempt records will retain
parse and execution failures rather than silently replacing them.

The issue does not make a model-capability or anomaly-detection claim. Tests
use a deterministic provider double and an injected execution boundary; no
external model, credentials, Kusto container, or hidden labels are required.

## Background and repository context

- `docs/RESEARCH_PROTOCOL.md` defines frozen and prompt-only controls and
  requires the same base model, tokenizer, context window, output schema, and
  candidate budget wherever possible. Section 14 makes candidate count,
  repair attempts, output length, timeout, and selection order freeze-sensitive.
- `docs/DATA_AND_SCHEMAS.md` defines the five-field model output envelope:
  `revised_query`, `change_summary`, `applicability_rationale`, `abstain`, and
  `abstain_reason`.
- `docs/GEMMA4_MODEL_STRATEGY.md` requires a backend-neutral provider protocol,
  preservation of raw generation metadata, thinking disabled for the primary
  condition, raw-response storage before parsing, and no KQL execution inside
  the provider.
- `docs/EVALUATION_PLAN.md` requires invalid or non-executable candidates to
  receive no behavioral credit. Issue 011 exposes failures to that evaluator;
  it does not alter Issue 008 metrics.
- Issue 009 supplies immutable, independently reviewed current feedback.
  Issue 010 already converts that feedback into a model-visible prompt that
  omits hidden labels, private evaluator outcomes, and generator internals.
- `src/cvf_iotql/compiler/models.py` supplies typed compiled records and prompt
  envelopes. Issue 011 will select exactly one SFT prompt per approved episode
  as the paired baseline case, preserving episode identity and split without
  importing chosen outputs into prompts.
- `src/cvf_iotql/backends/base.py` keeps native query execution separate from
  model inference. The baseline runner will depend on a narrower candidate
  execution protocol so unit tests remain independent of Kusto.
- `docs/EXPERIMENT_MANIFEST_TEMPLATE.md` defines generation and output
  provenance expected of later full experiment manifests.

## Scope

- Add typed model descriptors, requests, generation results, token counts,
  normalized provider errors, and a `ModelProvider` protocol.
- Add a strict parser for the versioned five-field JSON response envelope.
- Derive paired baseline cases from release-ready Issue 010 SFT records while
  retaining only model-visible prompt data and public identities.
- Render frozen prompts without `analyst_feedback` and prompt-only prompts
  with the exact reviewed current feedback.
- Add a versioned TOML generation policy with fixed candidate, retry, repair,
  output-token, context-window, seed, decoding, and execution-timeout values.
- Add a baseline runner that records raw provider output before parsing or
  execution and emits typed, machine-readable attempt outcomes.
- Add a local immutable raw-output store with content hashes and safe-path
  checks.
- Add deterministic unit provider/executor doubles and tests for prompt scope,
  strict parsing, fixed budgets, retry bounds, record-before-execute ordering,
  and visible parse/execution failures.
- Document the implemented controls, configuration, artifact ordering, and
  current limitations.

## Non-goals

- No Gemma, Hugging Face, cloud, or other concrete model-provider adapter.
- No model download, API key, external service, GPU preflight, or inference run.
- No SFT, DPO, RAG, SPL, adapter, optimizer, or training code.
- No candidate reranking, execution-feedback repair, arbitrary prompt search,
  or syntax-repair loop.
- No behavioral scoring, hidden-label access, Kusto orchestration, or claim
  that a generated query is correct.
- No timing comparison or performance benchmark. Optional provider latency is
  provenance only when a future provider can report it.

## Research-integrity and safety analysis

- **Hidden-label exposure risk:** baseline prompts are constructed only from
  the compiler's model-visible `ModelPrompt`. Source feedback snapshots,
  native-evidence bindings, chosen outputs, hidden interval IDs, and evaluator
  results are not serialized into provider requests. Tests inspect the exact
  request payload.
- **Split leakage risk:** each case retains the compiled episode ID, split, and
  protected group IDs. Baseline construction accepts one SFT record per source
  episode and rejects duplicate or cross-split episode identities.
- **Temporal leakage risk:** the existing causal-time contract remains in the
  visible prompt. Issue 011 does not read labels or post-cutoff outputs and
  does not change Issue 008 causal replay.
- **Feedback leakage risk:** the frozen method removes the full current
  feedback object; prompt-only includes it. Both otherwise share the same
  case, provider descriptor, output contract, decoding settings, candidate
  seed, token ceiling, candidate count, and retry policy.
- **Unsafe execution risk:** the provider has no query-execution method.
  Parsed KQL can cross only the injected candidate executor after its raw
  response has been committed. A recorder failure fails closed before parsing
  or execution.
- **Reproducibility requirements:** configuration is strictly parsed and
  canonically hashed. Requests and raw records retain method, case, model and
  tokenizer revisions, candidate and retry ordinals, seed, decoding settings,
  token counts, stop reason, and exact raw response hash.
- **Result integrity:** parse and execution failures are terminal observable
  outcomes for that attempt. The runner does not replace expected outputs or
  consult hidden labels.

## Proposed design

### Provider boundary

`cvf_iotql.models.ModelProvider` will expose `generate`, `count_tokens`, and
`describe`. A request contains canonical chat messages, the response-schema
ID, one deterministic candidate seed, decoding settings, and candidate/retry
ordinals. A generation result contains exact raw and final response text,
optional thinking text, token counts, stop reason, request identity, ordinals,
seed, decoding settings, and optional inference provenance. It contains no
backend client and cannot execute KQL.

### Response parsing

The parser accepts one JSON object and exactly the five fields frozen in
`docs/DATA_AND_SCHEMAS.md`. It rejects prose wrappers, Markdown fences,
unknown or missing keys, type mismatches, empty summaries/rationales, and
inconsistent abstention/query combinations. Parse success and query
extraction are represented separately in attempt outcomes.

### Paired prompts

The baseline case builder selects the SFT record for each approved episode.
It copies only the public case identity, split/protected groups, and existing
model-visible prompt. Prompt rendering creates canonical system/user messages.
Frozen and prompt-only differ only in method identity and whether the reviewed
`analyst_feedback` object is null. No chosen/rejected compiler output is
rendered.

### Fixed generation policy

The committed `pilot-baseline-generation-v1` policy freezes:

| Setting | Value |
|---|---:|
| Candidate count | 1 |
| Provider retry count | 0 |
| Syntax-repair attempts | 0 |
| Temperature | 0.0 |
| Top-p | 1.0 |
| Sampling | disabled |
| Maximum output tokens | 768 |
| Maximum input tokens | 4096 |
| Execution timeout | 30 seconds |
| Candidate selection | the sole candidate; no reranking |

The candidate seed is the configured base generation seed plus the
zero-based candidate ordinal and is identical across the two methods. Provider
retries concern invocation failures only; parser repair remains unsupported.
The default of zero retries ensures a malformed or failed first attempt is not
silently hidden.

This is a protocol amendment because it fixes the number of generation
attempts and the candidate-selection procedure. No model output, validation
behavior, or final-test result was inspected before selecting these values.
The same amendment will be recorded as D-023 in `DECISION_LOG.md`.

### Record-before-execute state machine

For each method and candidate:

1. Count and validate prompt tokens against the fixed input ceiling.
2. Invoke the provider within the fixed provider retry budget.
3. Atomically write the exact raw generation record and verify its SHA-256.
4. Parse the stored response.
5. If parsing succeeds and the response does not abstain, pass only extracted
   KQL and the fixed timeout to the candidate executor.
6. Emit an attempt record retaining raw-artifact identity, parse status,
   abstention, execution status, normalized error, and provider provenance.

If step 3 fails, steps 4 and 5 do not run. Provider errors have no model output
to parse but remain explicit attempt failures. No syntax repair or candidate
replacement occurs.

## Implementation sequence

### Step 1 — Freeze typed provider and generation configuration contracts

Files:

- `src/cvf_iotql/models/provider.py`
- `src/cvf_iotql/models/schemas.py`
- `src/cvf_iotql/baselines/config.py`
- `configs/baselines/pilot.toml`
- `DECISION_LOG.md`

Behavior:

- Add strict immutable provider models and protocol.
- Parse and hash the complete fixed baseline configuration.
- Reject unknown fields, invalid budget values, sampling inconsistencies,
  syntax-repair attempts, and non-single-candidate selection in v1.

Tests:

- Provider models reject mismatched request/result metadata.
- Configuration loads deterministically and rejects mutable or unsupported
  policy settings.

Exit condition:

- One valid committed policy fully determines candidate and retry budgets for
  both methods.

### Step 2 — Add prompt construction and structured parsing

Files:

- `src/cvf_iotql/models/parsing.py`
- `src/cvf_iotql/baselines/cases.py`
- `src/cvf_iotql/baselines/prompts.py`
- `tests/unit/test_structured_output.py`
- `tests/unit/test_baseline_prompts.py`

Behavior:

- Construct one paired case per approved episode from SFT records.
- Render canonical frozen and prompt-only requests from the same public case.
- Parse only the versioned output envelope and extract KQL independently.

Tests:

- Exact request inspection proves hidden/private/compiler target fields are
  absent and only prompt-only receives current feedback.
- Parser positive, abstention, malformed JSON, extra/missing key, wrong type,
  and inconsistent-envelope cases.
- Duplicate or cross-split source episodes fail closed.

Exit condition:

- Both methods produce schema-identical requests with the intended feedback
  difference and no private material.

### Step 3 — Enforce raw recording before parsing and execution

Files:

- `src/cvf_iotql/baselines/artifacts.py`
- `src/cvf_iotql/baselines/runner.py`
- `src/cvf_iotql/baselines/serialization.py`
- `tests/unit/test_baseline_artifacts.py`
- `tests/unit/test_baseline_runner.py`

Behavior:

- Atomically record canonical raw generation artifacts with complete hashes.
- Run the fixed candidate/retry state machine through injected provider,
  recorder, parser, and executor boundaries.
- Return strict machine-readable attempts including failures.

Tests:

- Event ordering proves recording precedes parsing/execution.
- Recorder failure prevents parsing and execution.
- Parse failure remains visible and never executes.
- Execution failure remains visible and does not erase the raw output.
- Deterministic provider doubles receive equal candidate, output-token, seed,
  context, and retry budgets for both methods.
- Retryable and non-retryable provider failures stop at the configured bound.
- Artifacts round-trip and inconsistent overwrites fail closed.

Exit condition:

- Every generated response has a verified immutable raw reference before any
  executor event, and all attempt states round-trip through strict schemas.

### Step 4 — Documentation and repository integration

Files:

- `README.md`
- `docs/ENGINEERING_PLAN.md`
- `docs/DATA_AND_SCHEMAS.md`
- `BACKLOG.md`
- `Makefile`

Behavior:

- Document provider/executor separation, the two prompt modes, fixed pilot
  budgets, artifact ordering, and unsupported provider/RAG/training work.
- Add a focused validation target if a local baseline-config command is useful
  after implementation.
- Record actual commands and outcomes in this ExecPlan; do not claim a real
  model or Kusto baseline run.

Tests:

- Documentation/catalog assertions where stable identifiers are exposed.
- Existing unit suite remains independent of model services, Docker, and Kusto.

Exit condition:

- Repository documentation and backlog status describe exactly the
  implemented Issue 011 scope and its remaining provider-specific gap.

## Validation plan

Run from the repository root with the project virtual environment:

```bash
make PYTHON=.venv/bin/python format-check
make PYTHON=.venv/bin/python lint
make PYTHON=.venv/bin/python typecheck
.venv/bin/python -m pytest tests/unit/test_model_provider.py tests/unit/test_structured_output.py tests/unit/test_baseline_config.py tests/unit/test_baseline_prompts.py tests/unit/test_baseline_artifacts.py tests/unit/test_baseline_runner.py tests/unit/test_baseline_cli.py
make PYTHON=.venv/bin/python validate-baselines
make PYTHON=.venv/bin/python test
rtk proxy git diff --check HEAD
git status --short
```

Expected observable outcomes:

- The committed configuration reports one candidate and zero provider/syntax
  retries for both methods.
- Strict parser tests distinguish raw JSON parse success from extracted KQL.
- Event-order tests show `record` before `parse` and `execute` for every
  executable response.
- A failed recorder causes no parser or executor call.
- Prompt inspection finds no hidden-label IDs, native-evidence payloads,
  chosen outputs, or final expected behavior.
- All unit tests pass without a model service, Docker, or Kusto.

These are planned outcomes until the commands are run and recorded below.

## Progress

- [x] 2026-07-17: Read the required repository instructions, protocol,
  engineering/schema/evaluation plans, model strategy, decisions, backlog, and
  existing compiler/evaluator contracts.
- [x] 2026-07-17: Created this ExecPlan before implementation.
- [x] 2026-07-17: Recorded clean pre-change evidence: formatting and linting
  passed, mypy checked 103 files, and all 272 existing unit tests passed.
- [x] 2026-07-17: Implemented and tested typed provider/configuration contracts.
- [x] 2026-07-17: Implemented and tested paired prompts and strict structured
  parsing.
- [x] 2026-07-17: Implemented and tested record-before-execute artifacts,
  attempt/run schemas, and orchestration.
- [x] 2026-07-17: Recorded D-023 and synchronized the backlog, README,
  engineering/schema/model/protocol docs, configuration guide, and Make target.
- [x] 2026-07-17: Ran focused and full validation and recorded actual outcomes.

## Discoveries and surprises

- `docs/GEMMA4_MODEL_STRATEGY.md` recommends a richer six-field response that
  includes diagnosis and evidence, while the repository's canonical model
  envelope and Issue 010 targets use the five fields in
  `docs/DATA_AND_SCHEMAS.md`. Issue 011 will parse the canonical five-field
  envelope to preserve compatibility; a future schema expansion must be
  versioned rather than accepted ambiguously.
- Issue 010 already provides the safest baseline prompt source because it has
  passed release eligibility, split, duplicate, and private-content audits.
  The baseline case adapter will deliberately ignore all chosen/rejected
  targets and opaque evidence.
- The ordinary wrapped `rtk git diff --check HEAD` invocation exited 2 without
  diagnostics because the token-saving wrapper did not proxy this Git mode.
  `rtk proxy git diff --check HEAD` exposed one trailing-space diagnostic in a
  newly added decision line; that line was corrected and the proxied command
  then exited 0. This was a tooling invocation issue, not a test failure.

## Decision log

- 2026-07-17: Use the canonical five-field output envelope from
  `docs/DATA_AND_SCHEMAS.md` and the compiled `CompiledOutput` semantics. This
  avoids two silently incompatible response contracts.
- 2026-07-17: Freeze one candidate, zero provider retries, zero syntax-repair
  attempts, and sole-candidate selection for pilot baseline v1. This removes
  cherry-picking and silent repair while still exposing versioned controls.
  No model output or final-test result had been inspected. Record as D-023.
- 2026-07-17: Use an injected provider and executor with a real local immutable
  recorder. This makes ordering testable without adding a model SDK or Kusto
  dependency.
- 2026-07-17: Treat provider retry count separately from syntax-repair attempts.
  Provider retries handle invocation failures only; malformed model responses
  are retained as parse failures in v1.

## Outcomes and retrospective

Issue 011 delivered:

- `ModelProvider` with typed requests, token counting, immutable
  model/tokenizer descriptors, normalized errors, and raw generation metadata;
- the strict `cvf-iotql-model-output-v1` parser with separate first-pass parse
  and KQL-hash outcomes;
- seven paired public cases derived from the seven release-ready SFT seed
  prompts, with protected episode/split identities;
- frozen prompts without current feedback and prompt-only prompts with the
  exact reviewed current feedback;
- `pilot-baseline-generation-v1` at resolved SHA-256
  `ba8af297d88cedf7ac89df07b837212ced7b04f1b69b01737f6b6b743f9f644e`,
  fixed at one candidate, zero provider retries, zero syntax repairs, and no
  reranking;
- atomic, immutable raw-response recording before strict parsing or optional
  execution, plus self-describing attempt and run records; and
- `make validate-baselines`, which validates seven cases with split counts
  `train=3`, `validation=3`, and `test=1` without contacting a model.

Validation evidence:

- Pre-change `make format-check`: exit 0, 106 files formatted.
- Pre-change `make lint`: exit 0.
- Pre-change `make typecheck`: exit 0, 103 files checked.
- Pre-change `make test`: exit 0, 272 tests passed.
- Focused Issue 011 suite: exit 0, 50 tests passed.
- Final `make format-check`: exit 0, 126 files already formatted.
- Final `make lint`: exit 0.
- Final `make typecheck`: exit 0, 122 source files checked.
- Final `make test`: exit 0, 322 tests passed.
- Final `make validate-baselines`: exit 0 and reported the exact policy hash,
  seven cases, fixed budgets, both methods, and `model_contacted=false`.
- Final `rtk proxy git diff --check HEAD`: exit 0.
- Final `git status --short`: exit 0 and showed only the intended uncommitted
  Issue 011 source, tests, configuration, plan, and synchronized documentation.

Remaining limitations and risks:

- No concrete Gemma or external provider adapter exists, so no checkpoint was
  loaded and no actual baseline output was generated.
- No Kusto query was executed and no Issue 008 behavioral metric was computed
  by this issue. The candidate executor is an injected boundary tested with a
  deterministic double.
- RAG, execution-feedback repair, multi-candidate selection/reranking,
  training, and adapters remain unsupported.
- The seven-case engineering pilot is small and split-imbalanced. Its counts
  are validation evidence, not effectiveness metrics.

No model output, native-query result, behavioral score, timing benchmark, or
experiment result was produced or claimed.
