# Issue 013 — Gemma 4 SFT adapter

**Issue or milestone:** 013 — SFT adapter
**Status:** Completed
**Owner:** Codex
**Created:** 2026-07-17
**Last updated:** 2026-07-17

## Purpose and user-visible outcome

Issue 013 adds a reversible, reproducible supervised-fine-tuning path for the
reviewed CVF-IoTQL records. A researcher will be able to validate a pinned
Gemma 4 configuration, inspect a model/processor preflight record, run a small
completion-only QLoRA smoke training, save an adapter plus immutable manifest,
reload that adapter, and generate through the existing `ModelProvider`
boundary.

This issue establishes mechanics only. A smoke adapter is not a research
result and must not be used to claim improved KQL behavior.

## Background and repository context

- `BACKLOG.md` defines Issue 013 as a LoRA or QLoRA SFT pipeline with seeded
  configuration, checkpoint loading, tiny smoke training, reproducible reload,
  and manifests that bind the dataset and base model.
- Issues 010 and 011 are complete. Issue 010 emits strict, leakage-audited
  records, while Issue 011 supplies the provider-neutral request/result and
  structured-output contracts.
- `docs/GEMMA4_MODEL_STRATEGY.md` explicitly applies to Issues 011–017 and is
  applicable to this issue. Its Issue 013 handoff is the detailed
  implementation specification for this plan.
- The strategy selects `google/gemma-4-E4B-it` for development smoke training
  and `google/gemma-4-12B-it` for the primary SFT configuration. Metadata was
  checked on 2026-07-17 before editing implementation code. The immutable
  revisions selected for configuration are:
  - E4B: `fa62d88df2e6df5efa9d26ad6b3beaea2765f0cd`;
  - 12B: `12ace6d648d72bd41519e140f1185f34d38c7e3d`.
- The local host exposes an NVIDIA GeForce RTX 5090 with 32607 MiB VRAM. That
  observation is not evidence that either training profile fits; only an
  actual forward/backward step can establish that.
- The current `.venv` initially contains no Torch, Transformers, PEFT, TRL,
  bitsandbytes, Accelerate, or Datasets installation. Model dependencies must
  remain optional so ordinary repository checks stay independent of a GPU,
  credentials, and checkpoint downloads.
- D-022 freezes the pilot source-family split. Only
  `device_rate_fleet_aggregation` is train-visible. Validation and test records
  must remain unavailable to training and checkpoint selection.
- The frozen train partition has only three SFT records and does not contain
  the dedicated QD-07 abstention episode. It is enough to validate compiler
  wiring, not to support a substantive adapter or broad capability claim.

## Scope

- Typed, strict Gemma 4 model, quantization, LoRA, SFT, dataset, and artifact
  configuration.
- Fail-closed model-ID validation, including rejection of `-assistant`
  speculative-decoding drafters as target checkpoints.
- Official processor/chat-template use with `enable_thinking=false`, no custom
  tokens, and recorded chat-template and vocabulary hashes.
- A concrete local Gemma 4 provider implementing the existing provider
  protocol without any query-execution capability.
- A model preflight that records exact revisions, framework/CUDA identity,
  dtype, quantization, vocabulary size, trainable parameter names, and peak
  CUDA memory when available.
- A completion-only QLoRA SFT path using train-split records only, deterministic
  seeds, adapter-only output, and immutable success or failure manifests.
- Adapter reload verification on fixed development prompts, preserving raw
  output before strict parsing.
- Unit tests based on deterministic fakes; optional marked GPU integration
  checks for real Gemma checkpoints.
- Optional, exactly pinned training dependencies and documented local commands.

## Non-goals

- Full pilot or substantive SFT training.
- Any DPO, contextual preference, preservation objective, reward model,
  policy-gradient method, or optimizer beyond SFT.
- Model selection using validation or final-test outcomes.
- Changing the frozen Issue 010 split or importing validation/test records to
  fill gaps in the train partition.
- Hidden-label access, native labels in prompts, or model-generated labels.
- Publishing adapters or checkpoints to a public model hub.
- Treating smoke loss, generation, latency, or memory as a model-quality or
  performance benchmark.
- Kusto performance measurement.

## Research-integrity and safety analysis

- **Hidden-label exposure risk:** Dataset construction accepts only audited
  Issue 010 model-visible prompt and chosen-output fields. Native evidence,
  hidden interval IDs, labels, and evaluator outcomes are excluded and audited
  before tokenization.
- **Split leakage risk:** The SFT loader rejects every non-`train` record,
  non-SFT record, protected-group crossing, unexpected dataset hash, or record
  whose prompt/target is not the strict compiled representation. Adapter
  verification uses fixed development prompts without labels and cannot select
  checkpoints from final-test behavior.
- **Temporal leakage risk:** Existing causal-time wording remains part of the
  prompt. Training does not execute or modify the query oracle.
- **Synthetic-data provenance:** Every run binds the compiler dataset ID,
  version, records hash, source record IDs, protected groups, and resolved
  training configuration hash.
- **Live-system risk:** The provider and trainer load local/open model artifacts
  only. They contain no backend, service, actuation, or live IoT access.
- **Credential risk:** No token is committed. Hugging Face credentials, when
  needed, come only from the user's external environment/cache. Outputs are
  local by default and `push_to_hub` is prohibited.
- **Reproducibility:** Configurations pin model and processor commits, package
  versions, seed, dtype policy, quantization, LoRA parameters, sequence length,
  batch/accumulation settings, and maximum optimizer steps. Manifests record
  resolved values and exact artifact hashes.
- **Claims risk:** Smoke outcomes are explicitly engineering evidence. The
  manifest has no correction-gain or spillover fields, and documentation must
  not infer effectiveness from a completed optimizer step.

## Proposed design

### Configuration and dependency boundary

Committed TOML files define the E4B development profile and 12B primary
profile. The default package keeps zero runtime dependencies. An exact
`training` optional dependency group supplies the GPU/model stack. Third-party
imports are lazy so `make test` and configuration validation work without that
group.

The loader rejects mutable revisions, target IDs ending in `-assistant`,
thinking-enabled primary profiles, tokenizer changes, embedding/head training,
public-hub publication, non-QLoRA quantization, non-completion-only loss, and
non-train benchmark partitions.

### Dataset flow

```text
release-ready Issue 009 review state
  -> Issue 010 fail-closed compiler
  -> select record_type=sft and split=train
  -> canonical system/user/assistant conversations
  -> official Gemma 4 chat template
  -> tokenize without vocabulary changes
  -> mask prompt, template-header, and padding tokens with -100
  -> QLoRA optimizer step(s)
```

The dataset hash is over canonical training conversations plus retained source
record/protected-group provenance, not an unordered in-memory representation.
The loader requires at least one supervised token after truncation and fails
when a completion boundary cannot be established.

### Gemma provider and preflight

The provider loads the official target model and processor at exact revisions,
applies the official chat template with thinking disabled, and records raw
decoded output, final answer, token counts, stop reason, request seed,
decoding controls, latency, and peak inference memory. It never parses or
executes KQL internally.

Preflight performs no optimizer step. It validates model/processor identity,
hashes the exact chat template, records tokenizer size, chooses BF16 only when
`torch.cuda.is_bf16_supported()` is true, builds the NF4/double-quantization
configuration, prepares the model for k-bit training, attaches PEFT using its
Gemma 4 defaults, and records every trainable parameter. It rejects trainable
`embed_tokens`, `lm_head`, or non-language-model modules.

### SFT runtime and adapter verification

The SFT runtime uses the official processor, 4-bit NF4 with double
quantization, `prepare_model_for_kbit_training`, PEFT LoRA rank/alpha 16 with
dropout 0.05, gradient checkpointing, disabled cache, batch size one, and
completion-only labels. No tokenizer resize or special-token addition occurs.

Each run writes to a new local directory. A success manifest records adapter
tree hash, dataset/config/base-model hashes, vocabulary before/after, template
hash, framework versions, trainable parameter names/counts, optimizer steps,
and peak allocated/reserved memory. A failure manifest records the same
preflight inputs plus the normalized failure and any memory evidence available.
Completed manifests are never overwritten.

Adapter verification reloads the base revision plus adapter, checks the
processor/template/vocabulary identities, stores raw generation before
parsing, and reports parser/KQL-static-validation dispositions separately. A
native Kusto execution is an optional explicit verification stage, not part of
the provider.

## Implementation sequence

### Step 1 — Freeze configuration and schemas

Files:

- `configs/models/gemma4_e4b_smoke.toml`
- `configs/models/gemma4_12b_primary.toml`
- `configs/training/gemma4_e4b_sft_smoke.toml`
- `configs/training/gemma4_12b_sft.toml`
- `src/cvf_iotql/models/gemma4.py`
- `src/cvf_iotql/training/config.py`
- `src/cvf_iotql/training/models.py`

Behavior:

- Pin and validate model/processor revisions and all training controls.
- Keep training dependencies optional and local artifacts ignored.

Tests:

- Valid E4B/12B configurations round-trip.
- `-assistant`, mutable revisions, thinking enabled, tokenizer mutation,
  public publication, test/validation training, and unsafe LoRA module choices
  fail closed.

Exit condition:

- Static configuration can be validated without importing a model framework.

### Step 2 — Build leakage-safe conversations and masking

Files:

- `src/cvf_iotql/training/datasets.py`
- `src/cvf_iotql/training/formatting.py`
- `tests/unit/test_sft_dataset.py`
- `tests/unit/test_completion_masking.py`

Behavior:

- Compile/select train-only SFT records and render canonical conversations.
- Hash the exact dataset and source provenance.
- Derive completion-only labels from the official rendered prompt/full pair.

Tests:

- Validation/test and non-SFT records are rejected.
- Prompt, padding, and assistant header tokens are masked; assistant completion
  tokens remain supervised.
- Truncation that removes the completion fails rather than training on prompt
  tokens.

Exit condition:

- Deterministic fakes prove completion-only semantics and stable hashes.

### Step 3 — Implement Gemma provider, preflight, QLoRA, and manifests

Files:

- `src/cvf_iotql/models/gemma4.py`
- `src/cvf_iotql/training/runtime.py`
- `src/cvf_iotql/training/sft.py`
- `src/cvf_iotql/training/adapters.py`
- `src/cvf_iotql/training/manifests.py`
- `tests/unit/test_gemma4_model_ids.py`
- `tests/unit/test_gemma4_provider.py`
- `tests/unit/test_sft_manifests.py`

Behavior:

- Load the official model/processor lazily and generate through the common
  provider.
- Inspect and record model/template/vocabulary/trainable-module identities.
- Train, save, hash, reload, and verify local adapters.
- Preserve both successful and failed smoke evidence without overwriting.

Tests:

- Deterministic runtime doubles cover provider metadata, preflight, training,
  reload, manifests, failures, and raw-first verification.

Exit condition:

- All mechanics are unit-testable without Torch, Docker, Kusto, credentials,
  or network access.

### Step 4 — Add commands, optional stack, and documentation

Files:

- `pyproject.toml`
- `Makefile`
- `src/cvf_iotql/cli.py`
- `README.md`
- `docs/ENGINEERING_PLAN.md`
- `docs/GEMMA4_MODEL_STRATEGY.md`
- `DECISION_LOG.md`

Behavior:

- Expose model preflight, SFT smoke, and adapter verification commands.
- Pin the tested optional stack and document external cache/token behavior.
- Record that the strategy applies and freeze the Issue 013 model foundation
  before any model output or final-test result is inspected.

Tests:

- CLI tests cover success, missing dependencies, unavailable CUDA, bad model
  IDs, and normalized smoke failures through injected handlers.

Exit condition:

- A clean normal development environment remains lightweight; a training
  environment has explicit reproducible setup commands.

### Step 5 — Run local smoke gates and close honestly

Behavior:

- Install the exact optional stack in a local ignored environment.
- Run static/unit checks.
- Run E4B preflight, at least one E4B backward/optimizer step, adapter save and
  reload, and fixed-prompt generation.
- Attempt the 12B preflight and at least one optimizer step. If unavailable,
  preserve a reproducible failure manifest with actual diagnostics and follow
  the strategy's mitigation ladder in order.
- Do not execute final-test model evaluation.

Exit condition:

- Actual successes and failures, exact commands, versions, hashes, and memory
  observations are recorded in this plan. Any unmet acceptance criterion
  remains visible with its smallest next step.

## Validation plan

```bash
make PYTHON=.venv/bin/python format-check
make PYTHON=.venv/bin/python lint
make PYTHON=.venv/bin/python typecheck
make PYTHON=.venv/bin/python test
make PYTHON=.venv/bin/python validate-sft-configs
make PYTHON=.venv/bin/python preflight-gemma4-e4b
make PYTHON=.venv/bin/python smoke-sft-gemma4-e4b
make PYTHON=.venv/bin/python verify-gemma4-adapter ADAPTER=<path>
make PYTHON=.venv/bin/python preflight-gemma4-12b
make PYTHON=.venv/bin/python smoke-sft-gemma4-12b
```

Expected observable outcomes:

- Normal unit checks require no model framework, GPU, Docker, Kusto, network,
  or credentials.
- Configuration validation reports immutable model/config/dataset identities
  without loading a checkpoint.
- A successful preflight records the exact official template hash,
  unchanged vocabulary, selected dtype, trainable parameters, and measured
  peak memory.
- A successful smoke run performs at least one optimizer step and writes a
  local adapter plus immutable manifest.
- Adapter verification reloads the exact base/adapter pair and records raw
  output before parser/static-execution disposition.
- Any missing stack, unavailable model, unsupported CUDA/kernel, OOM, masking,
  or reload failure exits nonzero and is reported as a failure, not success.

## Progress

- [x] 2026-07-17: Read the repository rules, protocol, schema, evaluation,
  manifest, decision, backlog, and complete Gemma 4 strategy.
- [x] 2026-07-17: Confirmed the strategy applies explicitly to Issue 013 and
  checked current official Gemma 4 model/training documentation.
- [x] 2026-07-17: Confirmed a clean worktree, complete dependencies 010/011,
  visible RTX 5090, absent local model stack/token, public model access, and
  immutable E4B/12B repository revisions.
- [x] 2026-07-17: Implemented strict configuration and model-ID validation.
- [x] 2026-07-17: Implemented train-only dataset formatting and
  completion-only masking.
- [x] 2026-07-17: Implemented the provider, measured preflight, QLoRA runtime,
  immutable manifests, adapter reload, and optional causal native execution.
- [x] 2026-07-17: Added the optional exact stack, platform-specific resolved
  environment, model/training profiles, CLI/Make targets, tests, and docs.
- [x] 2026-07-17: Ran the E4B preflight, one-step and ten-step backward smokes,
  deterministic repeat, adapter reload, strict parsing, and native execution.
- [x] 2026-07-17: Completed 12B download, corrected-count preflight, one-step
  and ten-step backward smokes, deterministic repeat, and reload attempt.
- [x] 2026-07-17: Reviewed the complete worktree, confirmed generated model,
  Kusto, and data artifacts remain ignored, and recorded actual outcomes and
  remaining gates.

## Discoveries and surprises

- The current pilot train split contains three SFT records from one scenario
  family and has no abstention SFT episode. It cannot satisfy broad smoke-data
  coverage or support a substantive training claim. This issue will not borrow
  validation/test records. A separately identified engineering-only smoke
  fixture may exercise masking/reload mechanics, while the production SFT
  loader remains train-only and the gap is retained for later dataset work.
- The model repositories are public at the pinned revisions, so no credential
  is presently required for download. The implementation still treats
  external credentials/cache state as optional and never stores them.
- The host has Python 3.12 and 3.13. The existing development environment is
  Python 3.13; the exact tested training interpreter will be recorded after
  dependency resolution rather than assumed.
- The first two E4B preflight attempts failed before model download because
  the processor also requires Pillow and the matching TorchVision package.
  Both failures were preserved under distinct immutable run IDs. Pillow
  `12.3.0` and TorchVision `0.28.0` are now explicit direct training pins.
- Processor-only validation found that token-by-token conversion mapped the
  Gemma assistant-header newline to the unknown token. Encoding the exact
  `<|turn>model\n` header yields `(105, 4368, 107)` and preserves 217, 229,
  and 221 supervised completion tokens in the three train records.
- The one-step E4B adapter reloaded but produced a Markdown-fenced JSON object, so
  strict parsing failed as designed. The raw and failure records remain
  visible. The configured ten-step engineering smoke produced a strict JSON
  envelope and statically valid query without changing the parser or target.
- Two independent ten-step E4B runs produced the same adapter tree SHA-256,
  and three reloads produced the same raw-response SHA-256. This establishes
  deterministic mechanics for the tested profile, not model effectiveness.
- The clean Python 3.12 unit environment contains none of Torch,
  Transformers, PEFT, TRL, bitsandbytes, or Datasets; all unit tests still
  pass there.
- PEFT `0.19.1` registers the exact language-scoped Gemma 4 target expression
  for model type `gemma4`, while the pinned 12B checkpoint identifies itself as
  `gemma4_unified`. The initial default-only 12B preflight therefore failed
  before LoRA attachment. The resolved fallback reads and verifies PEFT's own
  pinned Gemma 4 expression, applies it to the allowlisted unified type, and
  still rejects every trainable name outside `language_model` or LoRA.
- Both the one-step and ten-step 12B adapters reload, but their deterministic
  outputs contain Markdown fences. Strict parsing remains unchanged and Kusto
  execution is not attempted for those outputs. This is a visible
  structured-output gap, not a reason to rewrite the target or parser.

## Decision log

- 2026-07-17: Apply `docs/GEMMA4_MODEL_STRATEGY.md` to Issue 013 because its
  declared range is Issues 011–017 and its copy-ready handoff exactly covers
  this issue's provider, preflight, QLoRA, masking, smoke, and reload work.
- 2026-07-17: Use the public immutable E4B and 12B commit hashes recorded above,
  not mutable `main` revisions.
- 2026-07-17: Keep third-party model libraries in an exact optional dependency
  group and use lazy imports so baseline/compiler development remains small and
  offline.
- 2026-07-17: Never use validation or test compiler records for training. A
  tiny engineering fixture, if needed, is explicitly non-benchmark data and
  cannot be used for research claims.
- 2026-07-17: A real forward/backward pass, not an inference-size estimate,
  determines whether a profile fits the local GPU.
- 2026-07-17: For `gemma4_unified`, reuse only PEFT 0.19.1's exact audited
  Gemma 4 `language_model` q/v projection expression and record the resolved
  policy in every manifest. Do not infer a module list from another family.

## Outcomes and retrospective

Measured outcomes as of 2026-07-17:

- E4B preflight `issue-013-e4b-preflight-20260717-05` completed against
  `fa62d88df2e6df5efa9d26ad6b3beaea2765f0cd`. The official template SHA-256
  is `0a2c8073c878ab1da004bee933a998606537bbb62016310352c7285c3f01c5b5`,
  vocabulary remained `262144`, measured dtype was BF16, 132 LoRA parameter
  tensors contained 4,538,368 trainable parameters out of 7,945,639,200, and
  peak allocated/reserved CUDA memory was 21,953,382,400/23,408,410,624 bytes.
- E4B smoke `issue-013-e4b-sft-smoke-20260717-10step-current` completed ten
  optimizer steps and wrote adapter SHA-256
  `1be28f285b2acf38b5c34e3bd9c1849b35d039c2c609fa2b229592b5b37cb488`.
  Two earlier identical runs wrote the same adapter hash and per-step
  diagnostics.
  Peak allocated/reserved CUDA memory was
  21,953,382,400/23,435,673,600 bytes. Loss values are retained only as smoke
  diagnostics and are not behavioral or performance results.
- Reload run `issue-013-e4b-adapter-native-verify-20260717-final` reproduced raw
  response SHA-256
  `91ee78b9fbd0d03bd72a6ed6c302da777ada5274419fe2ea4af8b08517a2a3de`,
  matched the preflight template/vocabulary identities, passed strict JSON and
  static KQL validation, and executed against the loopback Kusto emulator with
  explicit `2026-01-14T10:00:00Z`/`2026-01-14T10:02:00Z` causal bounds and a
  30-second timeout. The fixture had no matching rate rows; this is
  executability evidence only, not anomaly-behavior credit.
- 12B preflight `issue-013-12b-preflight-20260717-03` completed against
  `12ace6d648d72bd41519e140f1185f34d38c7e3d`. Its official template SHA-256
  is `ae53464bf3be25802b3a5b37def7fd89667067d7577049b3b2d74c4d8de4c6d4`,
  vocabulary remained `262144`, dtype was BF16, and 176 LoRA tensors contained
  10,387,456 trainable parameters out of 11,970,117,632. Peak
  allocated/reserved memory was 11,705,906,688/11,886,657,536 bytes.
- 12B smoke `issue-013-12b-sft-smoke-20260717-10step` completed ten optimizer
  steps with peak allocated/reserved memory of
  13,468,950,016/13,948,157,952 bytes and adapter SHA-256
  `4b4b84c7828baf2ac478121252dab36f794d2f6593895fd8ca5d67b32a09238b`.
  `issue-013-12b-sft-smoke-20260717-10step-repeat` produced the same adapter
  hash and diagnostics. The one-step smoke also completed, but neither 12B
  adapter produced a strict unwrapped JSON envelope on reload. The ten-step
  raw SHA-256 is
  `d2bce24ed29ced83e8f1fe694494efecde479629d000b0f39f6e6d8717234a84`;
  its parse failure is preserved and received no execution credit.
- Main CPython 3.13 checks currently pass: format, lint, mypy over 154 files,
  378 unit tests, SFT config/data validation, dependency resolution/check, and
  five Kusto integration tests. A separate CPython 3.12 `.[dev]` environment
  with no model stack also passes all 378 unit tests.
- The full-SFT gate requiring behaviorally scored fixed development outputs is
  not yet satisfied. The E4B query executed, but the selected fixture contained
  no matching rate rows, so this is executability evidence only. The smallest
  next step is a separately planned development-only adapter evaluation against
  a matching frozen fixture and hidden-label evaluator; final-test data must
  remain inaccessible.
- No full SFT, preference optimization, checkpoint selection, model-quality
  comparison, or final-test model evaluation was run. The pilot train split's
  three records and one scenario family remain insufficient for a substantive
  adaptation claim.
