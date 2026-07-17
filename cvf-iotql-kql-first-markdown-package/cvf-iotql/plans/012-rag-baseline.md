# Leakage-safe RAG baseline

**Issue or milestone:** 012
**Status:** Completed
**Owner:** Codex
**Created:** 2026-07-17
**Last updated:** 2026-07-17

## Purpose and user-visible outcome

Issue 012 completes the three parameter-frozen pilot controls by adding a RAG
method over previously reviewed analyst feedback. Frozen, current-feedback
prompt-only, and RAG requests will run through the Issue 011 `ModelProvider`
contract, one fixed generation policy, and the same optional native candidate
evaluator. The RAG method will receive only retrieved training-split critiques;
it will not receive the current episode's critique, compiler targets, native
evidence, expected outputs, or hidden labels.

A deterministic local feedback index will expose its exact corpus hash,
retrieval policy hash, query hash, selected episode IDs, ranks, and scores.
Every provider response remains durably recorded before parsing or native
execution. Each method/case outcome will also be persisted as a complete
machine-readable run manifest, including failed provider calls, failed parses,
abstentions, and failed executions.

This issue makes no model-capability, anomaly-detection, latency, or benchmark
claim. Unit tests use deterministic provider/backend doubles. No parameter
training, external model service, credentials, Docker, Kusto container, or
hidden-label access is required by the unit suite.

## Background and repository context

- `docs/RESEARCH_PROTOCOL.md` defines RAG as a no-parameter-update control that
  receives retrieved prior critiques and requires the same model, tokenizer,
  output schema, and candidate budget as frozen and prompt-only controls.
- `docs/DATA_AND_SCHEMAS.md` requires RAG indexes to contain training feedback
  only and forbids hidden labels, generator internals, and final-test expected
  outcomes from model-visible prompts.
- D-022 freezes the pilot split by scenario family. The compiled SFT seed set
  currently contains three train episodes (QD-01, QD-02, and QD-10), three
  validation episodes, and one test episode.
- D-023 freezes one candidate, zero provider retries, zero syntax-repair
  attempts, 768 maximum output tokens, and the sole-candidate selection policy.
  Issue 012 must reuse that policy without a method-specific exception.
- `src/cvf_iotql/compiler/models.py` separates `ModelPrompt` and
  `PromptFeedback` from private `SourceFeedback`, native evidence, expected
  behavior, and chosen/rejected outputs. The index will be built from an
  explicit allowlist of the model-visible fields only.
- `src/cvf_iotql/baselines/runner.py` already enforces raw-output persistence
  before parsing and execution. Issue 012 extends that state machine with an
  immutable retrieval trace; it does not reorder it.
- `src/cvf_iotql/backends/base.py` provides the native `QueryBackend` boundary.
  A small candidate evaluator adapter can normalize static-validation and
  backend failures while keeping rows and hidden labels outside prompts.

## Scope

- Add a strict, versioned retrieval policy in committed TOML.
- Build a deterministic index from release-ready, train-split SFT feedback
  only, using an allowlist of public prompt/context fields.
- Add deterministic lexical scoring, stable tie-breaking, exact self-episode
  exclusion, and top-k truncation.
- Record index identity/hash, policy identity/hash, retrieval-query hash,
  excluded current episode, and every retrieved episode ID/rank/score.
- Add provenance-aware RAG prompt assembly with prior context, prior source
  query, and reviewed feedback scope, but without prior corrected targets or
  private evidence.
- Extend the shared baseline runner to frozen, prompt-only, and RAG while
  enforcing one model descriptor and equal generation budgets.
- Add a native candidate evaluator over `QueryBackend` with explicit causal
  bounds, fixed timeout propagation, and normalized errors.
- Add immutable per-output run-manifest persistence and strict round-trip
  loading.
- Add deterministic provider/backend doubles and unit tests for corpus
  isolation, self-exclusion, prompt leakage, stable scores, equal budgets,
  record ordering, manifest completeness, and visible parse/execution errors.
- Synchronize the backlog, decision log, engineering/schema/research docs,
  README, CLI validation output, and Make target.

## Non-goals

- No SFT, DPO, contextual preference, preservation training, optimizer, LoRA,
  QLoRA, checkpoint, or parameter-update code.
- No external embedding service, vector database, model download, API key, or
  provider credential.
- No semantic embedding benchmark or claim that lexical retrieval is optimal.
- No indexing of validation/test feedback, compiler targets, rejected/chosen
  outputs, native execution evidence, hidden interval IDs, expected behavior,
  or generator internals.
- No use of the current feedback episode as its own retrieved example.
- No candidate reranking, syntax repair, execution-feedback repair, prompt
  search, arbitrary query rewriting, or hidden-label-based selection.
- No real model invocation, Kusto container run, behavioral metric, result
  table, or execution-timing comparison in this issue.

## Research-integrity and safety analysis

- **Split leakage:** the policy hard-codes `train` as the only corpus split.
  The index model rejects any non-train document, and tests deliberately try to
  construct contaminated indexes. Validation and test feedback remain eligible
  as evaluation queries but never as corpus documents.
- **Own-query leakage:** retrieval excludes the current source episode before
  scoring. The exclusion identity and resulting hit list are stored in the
  trace. Other approved train critiques may share a canonical fixture; that is
  intentional external-memory transfer and remains visible through fixture and
  episode provenance.
- **Private-label leakage:** index documents are constructed field-by-field
  from `ModelPrompt` and `PromptFeedback`. They never serialize
  `SourceFeedback.expected_behavior`, native evidence, compiled targets,
  hidden labels, or evaluation records. Tests inspect canonical index and
  request payloads for forbidden fields and known private identifiers.
- **Prompt applicability:** retrieved critiques retain both `apply_when` and
  `do_not_apply_when`. The RAG instruction identifies them as prior examples,
  not current truth, and asks the model to abstain from applying an example
  whose conditions do not match.
- **Selection bias:** retrieval uses a committed scorer, top-k, minimum score,
  and deterministic tie-break. It does not inspect model outputs, native
  execution results, validation labels, or test labels.
- **Budget equality:** all three methods reuse D-023. RAG receives no extra
  candidates, retries, repair attempts, output tokens, or reranking. Its larger
  input must still fit the same 4096-token input ceiling and model context
  window; over-budget prompts become visible preflight failures.
- **Raw-first ordering:** retrieval occurs before generation, but model output
  still crosses the durable raw recorder before parsing, static validation, or
  native execution. Retrieval metadata is included in that pre-execution raw
  artifact.
- **Native execution:** the evaluator receives only parsed KQL, fixed timeout,
  database identity, and explicit UTC `analysis_start`/`analysis_end`. It does
  not expose returned rows or labels to the provider or retriever.

## Proposed design

### Frozen retrieval policy

Adopt `pilot-feedback-retrieval-v1` with:

| Setting | Frozen value |
|---|---|
| Corpus record type | SFT |
| Corpus split | train |
| Scorer | lowercase token-set Jaccard v1 |
| Token pattern | ASCII identifiers `[A-Za-z][A-Za-z0-9_]*` |
| Top-k | 2 |
| Minimum score | greater than 0.0 |
| Current episode | excluded before scoring |
| Tie-break | score descending, episode ID ascending |

Top-k two is fixed before model or final-test output inspection. It leaves both
other train critiques available when a train episode is the query and limits
prompt growth for validation/test cases. The scorer is intentionally local and
auditable; it is a baseline retrieval mechanism, not an embedding-quality
claim. A protocol decision will record the exact resolved configuration hash.

### Public feedback index

Each index document retains the approved episode ID/hash, source SFT record,
source fixture identity, split, scenario and mutation provenance, source
context, source query, and reviewed `diagnosis`, `critique`, `apply_when`,
`do_not_apply_when`, and `desired_changes`. The text passed to the scorer is a
canonical projection of source task/context/query and feedback. Corrected or
rejected KQL, expected behavioral outcomes, native evidence, labels, and
reviewer-private material are absent.

The index hash binds its policy, compiled dataset manifest/records hash, and
canonical ordered documents. Duplicate episode IDs, duplicate source records,
non-train documents, inconsistent content hashes, or an empty corpus fail
closed.

### Retrieval trace and RAG prompt

For each case, construct a canonical query projection from the current public
task, schema, context, causal contract, and defective query. Score it against
eligible documents after exact self-exclusion. The immutable trace records the
query hash, policy/index identities and hashes, requested top-k, exclusion,
and ordered hits with episode IDs, hashes, ranks, scores, source records, and
fixture provenance.

The RAG prompt receives each hit's source context/query and feedback scope plus
its episode ID, rank, and score. It does not receive the current episode's
feedback or any compiled target. Frozen receives neither current nor retrieved
feedback; prompt-only receives only current feedback. All three retain the
same output contract.

### Shared evaluation command and manifests

Add one `run_baseline_suite` orchestration entry point that invokes frozen,
prompt-only, and RAG for the same case, provider, generation policy, raw-output
recorder, and optional native evaluator. It asserts equality across all
generation/model budget fields. The existing paired helper remains available
for Issue 011 compatibility.

Every method returns a v2 `BaselineRunRecord` that acts as its complete local
output manifest: dataset/split/source identity, model/tokenizer identity,
generation and selection policy, full retrieval disposition, all attempt
states, raw-output references, parse result/error, and execution result/error.
A local manifest recorder atomically writes, reloads, and hashes each record.
The raw artifact schema also carries the retrieval trace and is written before
parsing or execution. Existing v1 Issue 011 records remain readable as
retrieval-disabled legacy records.

### Native candidate evaluator

Add one adapter over the existing `QueryBackend`. It performs the backend's
static policy validation, then executes with explicit UTC causal bounds and
the runner's fixed timeout. It maps backend errors to the existing normalized
candidate execution result and intentionally omits result rows. This adapter
is shared unchanged by all three methods and is tested with a backend double;
no emulator is required by unit tests.

## Implementation sequence

### Step 1 — Freeze retrieval contracts and index construction

Files:

- `configs/baselines/rag-pilot.toml`
- `src/cvf_iotql/retrieval/config.py`
- `src/cvf_iotql/retrieval/models.py`
- `src/cvf_iotql/retrieval/index.py`
- `tests/unit/test_retrieval_config.py`
- `tests/unit/test_feedback_index.py`
- `DECISION_LOG.md`

Behavior:

- Strictly parse and canonically hash the retrieval policy.
- Project only train SFT records into public index documents.
- Canonically hash index documents and reject contamination/duplicates.
- Retrieve deterministically with exact self-exclusion and stable ranks.

Exit condition:

- The current compiled pilot deterministically yields a three-document
  train-only index, and a contaminated document cannot form a valid index.

### Step 2 — Add provenance-aware RAG prompts

Files:

- `src/cvf_iotql/baselines/prompts.py`
- `src/cvf_iotql/baselines/models.py`
- `tests/unit/test_rag_prompts.py`

Behavior:

- Add `rag` to the baseline method enum.
- Require an enabled retrieval trace for RAG and reject one for other methods.
- Render ranked prior feedback without current feedback or private fields.
- Carry retrieval provenance in raw and run records.

Exit condition:

- Exact payload inspection proves the RAG prompt contains recorded prior
  episode IDs/scores and no self feedback, targets, native evidence, or labels.

### Step 3 — Extend shared orchestration, native evaluation, and manifests

Files:

- `src/cvf_iotql/baselines/runner.py`
- `src/cvf_iotql/baselines/evaluator.py`
- `src/cvf_iotql/baselines/artifacts.py`
- `src/cvf_iotql/baselines/serialization.py`
- `tests/unit/test_baseline_suite.py`
- `tests/unit/test_native_candidate_evaluator.py`
- `tests/unit/test_baseline_artifacts.py`

Behavior:

- Run all three methods through one provider/evaluator and assert fixed budgets.
- Preserve raw-before-parse/execute ordering for RAG.
- Keep parse and execution failures visible in returned/persisted manifests.
- Atomically persist and strict-round-trip every method's run manifest.

Exit condition:

- One deterministic suite invocation emits three manifests with equal budgets,
  recorded retrieval disposition, and visible success/failure states.

### Step 4 — Repository integration and documentation

Files:

- `src/cvf_iotql/cli.py`
- `Makefile`
- `README.md`
- `BACKLOG.md`
- `DECISION_LOG.md`
- `docs/ENGINEERING_PLAN.md`
- `docs/DATA_AND_SCHEMAS.md`
- `docs/RESEARCH_PROTOCOL.md`
- `docs/EXPERIMENT_MANIFEST_TEMPLATE.md`

Behavior:

- Extend local baseline validation to build/audit the RAG index and report all
  three methods without contacting a model.
- Document the corpus boundary, scorer, hashes, prompt fields, shared runner,
  native evaluator, artifact ordering, and unsupported training/provider work.
- Add a focused Make validation target if distinct from `validate-baselines`.

Exit condition:

- Documentation and local validation describe exactly one train-only RAG
  baseline and do not imply model, Kusto, metric, or performance results.

## Validation plan

Run from the repository root with the project virtual environment:

```bash
make PYTHON=.venv/bin/python format-check
make PYTHON=.venv/bin/python lint
make PYTHON=.venv/bin/python typecheck
.venv/bin/python -m pytest tests/unit/test_retrieval_config.py tests/unit/test_feedback_index.py tests/unit/test_rag_prompts.py tests/unit/test_baseline_suite.py tests/unit/test_native_candidate_evaluator.py tests/unit/test_baseline_artifacts.py tests/unit/test_baseline_runner.py tests/unit/test_baseline_cli.py
make PYTHON=.venv/bin/python validate-baselines
make PYTHON=.venv/bin/python test
rtk proxy git diff --check HEAD
rtk git status --short
```

Expected observable outcomes:

- The index contains exactly the three train SFT feedback episodes and no
  validation/test episode.
- Retrieval never returns the query's own source episode and is deterministic
  across repeated builds and queries.
- Frozen, prompt-only, and RAG records share candidate count, output ceiling,
  retry/repair policy, seed, decoding, model/tokenizer identity, timeout, and
  selection policy.
- RAG raw artifacts contain the same ranked episode IDs and scores as their
  run manifests before parser/evaluator events.
- Parse failures and native execution failures remain persisted outcomes.
- All unit tests pass without model credentials, Docker, or Kusto.

These are planned outcomes until the commands are run and recorded below.

## Progress

- [x] 2026-07-17: Read repository instructions, project/protocol/schema/
  engineering/evaluation/model-strategy docs, decisions, backlog, Issue 011
  plan, and existing compiler/provider/baseline/backend contracts.
- [x] 2026-07-17: Confirmed the pre-change worktree is clean at Issue 011 commit
  `6738067` and inspected the current seven SFT baseline cases and frozen split.
- [x] 2026-07-17: Created this ExecPlan before implementation.
- [x] 2026-07-17: Recorded pre-change checks: formatting and lint passed, mypy
  checked 122 source files, and all 322 existing unit tests passed.
- [x] 2026-07-17: Recorded D-024 and added the frozen retrieval-policy source
  before retrieval implementation.
- [x] 2026-07-17: Implemented and focused-tested the strict retrieval policy,
  three-document train-only index, deterministic self-excluding scorer, and
  public machine payloads (13 focused tests passed).
- [x] 2026-07-17: Implemented and focused-tested provenance-aware RAG prompts;
  current feedback, compiler targets, native evidence, hidden labels, and
  held-out feedback are absent.
- [x] 2026-07-17: Implemented and focused-tested shared three-method suite
  orchestration, strict v2 raw/run manifests, deterministic provider mock, and
  correctness-only causal native evaluator.
- [x] 2026-07-17: Synchronized D-024, README, backlog, research/schema/
  engineering/evaluation plans, manifest template, CLI validation, Make policy
  path, and credential-ignore boundary.
- [x] 2026-07-17: Ran focused and repository-wide validation, audited the
  complete worktree, and recorded actual outcomes below.

## Discoveries and surprises

- All three train feedback episodes use the same canonical source fixture but
  represent different mutation families (QD-01, QD-02, and QD-10). Excluding
  the whole fixture would make train-case retrieval empty. The policy therefore
  excludes the exact current feedback episode, as required, while retaining
  fixture identity in provenance so same-fixture transfer is explicit.
- The pilot's three-way scenario-family split is an engineering leakage test,
  not enough data for a substantive retrieval-quality or model-effectiveness
  claim. Index and retrieval counts must not be reported as experiment results.

## Decision log

- Reuse D-022 without amendment: only `train` feedback may enter the RAG index;
  validation and test feedback are query-side holdouts.
- Reuse D-023 without amendment for all three methods. RAG gets the same one
  candidate, output limit, retry/repair policy, deterministic seed, timeout,
  and no-rerank selection.
- Record a new decision before implementation to freeze the retrieval corpus,
  lexical scorer, top-k, threshold, exclusion, and tie-break. No model output,
  validation behavior, or final-test result has been inspected in selecting
  these values.
- Treat train-case exact self-exclusion as mandatory. Do not exclude every
  document sharing a source fixture because that would silently produce an
  empty train retrieval corpus in this pilot.
- Keep scores as deterministic retrieval provenance only; do not interpret
  them as probabilities or model-quality metrics.

## Validation evidence

Pre-change commands run from the repository root on 2026-07-17:

- `make PYTHON=.venv/bin/python format-check` — exit 0; 126 files already
  formatted.
- `make PYTHON=.venv/bin/python lint` — exit 0; all checks passed.
- `make PYTHON=.venv/bin/python typecheck` — exit 0; mypy reported no issues in
  122 source files.
- `.venv/bin/python -m pytest tests/unit` — exit 0; 322 tests passed in 1.78s.

These checks preceded retrieval implementation and are not evidence that the
Issue 012 changes pass.

Focused implementation checks run on 2026-07-17:

- `.venv/bin/python -m pytest tests/unit/test_retrieval_config.py
  tests/unit/test_feedback_index.py` — exit 0; 13 tests passed after correcting
  one test assertion to respect score-first ordering.
- The expanded retrieval/prompt/runner/evaluator/manifest/CLI selection — exit
  0; 47 tests passed in 1.37s. Two initial assertions used the wrong established
  parser error code and an incomplete UTC error substring; the assertions were
  corrected without changing implementation behavior or expected research
  outputs.
- Focused Ruff and mypy checks — exit 0; all selected files passed and mypy
  reported no issues.
- `make PYTHON=.venv/bin/python validate-baselines` — exit 0; seven cases,
  train/validation/test split counts 3/3/1, one candidate, zero provider and
  syntax retries, three train index documents, policy SHA-256
  `28e225610af6868d9fb70625f885d776858ca3300c40307b8f7fb38805e848b1`,
  index SHA-256
  `ec678ac8bcc4d33705acd7dd9f7a201b81e4708170e52eec2cb0c5653caff753`,
  and `model_contacted=false`.

The first repository-wide `make test` run exited 2 because one existing test
expected the substring `supports only` while a generalized configuration error
said `support only`. The implementation continued to reject the invalid schema;
the message was corrected to `pilot baseline suite supports only ...`, the
focused 11-test configuration file passed, and expected data or model outputs
were not changed.

Final repository-wide checks run on 2026-07-17:

- `make PYTHON=.venv/bin/python format-check` — exit 0; 138 files already
  formatted.
- `make PYTHON=.venv/bin/python lint` — exit 0; all checks passed.
- `make PYTHON=.venv/bin/python typecheck` — exit 0; mypy reported no issues in
  134 source files.
- `make PYTHON=.venv/bin/python test` — exit 0; 349 unit tests passed in 2.47s.
- `make PYTHON=.venv/bin/python validate-baselines` — exit 0; the validator
  reported seven cases, splits train/validation/test = 3/3/1, one candidate,
  zero provider retries, zero syntax repairs, 768 maximum output tokens, three
  train index documents, all three methods, and `model_contacted=false`.
- `rtk proxy git diff --check HEAD` — exit 0 with no output after removing one
  trailing-space addition in D-024.
- `rtk git status --short` and `rtk git ls-files --others --exclude-standard`
  — exit 0; only the Issue 012 config, plan, source, tests, and synchronized
  repository documentation are present. No generated telemetry, private label,
  emulator state, credential, model output, or temporary artifact is listed.

No integration test, Docker/Kusto command, real model provider, behavioral
evaluation, or timing benchmark was run for Issue 012, and none is claimed.

## Remaining risks

- Lexical Jaccard may miss semantically similar but paraphrased feedback; that
  limitation is intentional and must be evaluated rather than hidden.
- With only three train episodes, retrieval diversity is extremely limited and
  no RAG effectiveness claim is supportable from this implementation alone.
- A concrete provider revision and tokenizer must still be pinned before a
  real baseline run; Issue 012 does not add credentials or invoke a model.
- Native behavioral scoring still requires the existing private evaluator and
  Kusto harness at experiment time. Unit tests prove adapter behavior only.
