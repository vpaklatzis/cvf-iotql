# Standard preference adapter from the frozen SFT checkpoint

**Issue or milestone:** 014 — Standard preference adapter
**Status:** Completed
**Owner:** Codex
**Created:** 2026-07-17
**Last updated:** 2026-07-17

## Purpose and user-visible outcome

Implement the ordinary preference-optimization branch for the frozen pilot.
A researcher will be able to validate three seed-specific Gemma 4 12B DPO
profiles without loading a model, run a bounded one-step smoke from the exact
Issue 013 SFT adapter, persist and reload fixed-reference log probabilities,
save a reversible adapter, and reload that adapter for one raw-first structured
generation through the common provider interface.

This issue validates preference-training mechanics and provenance. The current
three-pair, one-family train partition cannot establish model effectiveness,
generalization, Correction Gain, or Spillover Harm.

## Background and repository context

- Issue 010 freezes `pilot-scenario-family-split-v1` in D-022. Only
  `device_rate_fleet_aggregation` is train; state-dependent temperature is
  validation and missing-versus-zero is test.
- The compiler emits seven preference records overall. Exactly three are in
  train: QD-01, QD-02, and QD-10. They use prompt mode `apply_feedback`, have
  syntactically valid chosen/rejected envelopes, and bind active native
  accepted/defective executions in
  `tests/fixtures/evaluation/pilot-feedback-native-evidence-v1.json`.
- All three train pairs choose canonical device-rate behavior and reject a
  different deterministic defect. This is adequate for a mechanical smoke but
  highly redundant and inadequate for a substantive preference result.
- D-028 freezes `gemma4-12b-sft-engineering-start-v1` as the sole Issue 014
  starting checkpoint. Its adapter tree SHA-256 is
  `ea84e6088566ef9d523520ac11f6565447a436710395d8b34a6ff958b69ab099`.
- D-023 freezes one deterministic generation candidate, zero provider retries,
  zero syntax repairs, 768 output tokens, and no reranking. D-027 applies the
  shared strict unwrapped-JSON instruction to later preference methods.
- The pinned local stack contains TRL `1.8.0`. Its `DPOTrainer` copies a loaded
  PEFT adapter named `default` to a frozen `ref` adapter before optimization.
  With `precompute_ref_log_probs=true`, the reference adapter is used to
  compute fixed chosen/rejected log probabilities and is not retained as a
  separate model during optimization.
- `docs/GEMMA4_MODEL_STRATEGY.md` fixes ordinary DPO to sigmoid loss, beta
  `0.1`, learning rate `1e-5`, maximum length 2048, batch size one, gradient
  accumulation 16, checkpointing enabled, cache disabled, precomputed
  reference log probabilities, and no padding-free or activation-offload path
  unless an actual failure justifies escalation.

## Scope

- Add strict seed-specific ordinary-DPO configurations for seeds 14001, 14002,
  and 14003, all starting from the same frozen SFT checkpoint.
- Project only protected train `preference` records into provider-rendered
  prompt/chosen/rejected rows and hash both the semantic and exact framework
  datasets.
- Verify every chosen and rejected query against its immutable active native
  evidence binding before it becomes trainable.
- Reject preservation, transfer, SFT, validation, test, malformed, duplicate,
  or evidence-inconsistent pairs.
- Load the quantized pinned 12B model and the exact frozen SFT adapter as the
  trainable `default` adapter. Require TRL to create an equal, frozen `ref`
  adapter before optimization.
- Precompute reference log probabilities, write them as an immutable artifact,
  reload them through a strict schema, and train using the reloaded values.
- Audit tokenized prompt/chosen/rejected lengths before the first optimizer
  step so no KQL completion is truncated.
- Record per-step optimization diagnostics, fixed-reference identity, data and
  configuration hashes, environment, trainable scope, memory, output adapter,
  and failures in immutable manifests.
- Add a bounded smoke command and one raw-first adapter reload/generation
  command under the unchanged D-023 generation budget.

## Non-goals

- No preservation or non-applicable pair in ordinary DPO; those belong to
  Issue 015.
- No contextual objective, preservation loss, multi-objective coefficient, or
  mutation composition.
- No validation- or test-split record in training, reference-log-probability
  computation, checkpoint selection, prompt adjustment, or retry selection.
- No beta, learning-rate, seed, prompt, or checkpoint tuning against model
  output, native behavior, hidden labels, or final-test results.
- No full multi-seed research experiment or comparative effectiveness claim.
- No policy-gradient RL, reward model, PPO, GRPO, online rollout, RAG change,
  candidate reranking, SPL, cloud Kusto, or external credential.
- No Kusto emulator timing or model-training timing reported as a performance
  benchmark.

## Research-integrity and safety analysis

- **Hidden-label exposure:** Model-visible rows contain only the Issue 010
  prompt and chosen/rejected output envelopes. Native evidence is checked by
  identifier and hash outside framework rows. Hidden interval IDs, native rows,
  evaluator outcomes, and label files never enter prompts or completions.
- **Split leakage:** Selection requires both `record_type=preference` and
  `split=train`. All protected group IDs are retained. Any selected seed,
  fixture, scenario, or mutation appearing outside train fails closed.
- **Preservation contamination:** The standard branch requires zero
  preservation and transfer records and records the exclusion in its dataset
  and run manifests. Issue 015 must use a separate configuration and output
  path.
- **Behavioral target integrity:** Each chosen/rejected query hash must match
  the accepted/defective execution referenced by the reviewed episode's active
  native evidence. Both dispositions must be `executed`. No generated query or
  LLM judgment creates a target.
- **Temporal leakage:** Training uses reviewed public causal contracts only.
  Concrete analysis windows and private result rows remain evaluator-side.
- **Reference-policy drift:** The frozen SFT adapter is hash-verified locally.
  The trainer's `ref` copy must equal `default` before optimization, remain
  frozen, and retain the same tensor hash after training. Reference logps bind
  adapter, dataset, tokenizer/template, configuration, and record order.
- **Truncation risk:** Chosen and rejected completions are counted with the
  exact official processor/template. Every full prompt-plus-completion must fit
  `max_length`; truncation is an error, not a silent data transformation.
- **Repeated development selection:** One seed-14001 one-step smoke and one
  post-smoke generation are planned. A malformed or behaviorally poor output
  remains visible and is not retried under this issue.
- **Claims discipline:** Loss, reward margin, memory, generation, and adapter
  hashes are engineering diagnostics only. They are not model-quality or
  performance results.
- **Live-system risk:** Training uses committed synthetic feedback records and
  local model artifacts only. No live IoT/OT system or external service is
  contacted.

## Proposed design

### Strict configuration and seed separation

Three TOML profiles will differ only in immutable training ID and seed. Each
profile binds:

- exact model and compiler configuration;
- frozen SFT checkpoint config and adapter hash;
- source records and projected preference dataset hashes;
- active native-evidence report hash;
- train/preference-only inclusion and explicit preservation/transfer
  exclusion;
- `sigmoid` DPO, beta `0.1`, learning rate `1e-5`, and the frozen local memory
  profile;
- fixed reference-adapter and reference-log-probability policies;
- output root, maximum steps, and no-hub/no-full-model controls.

Config validation is offline. Local checkpoint validation is a separate
explicit prerequisite for a real smoke.

### Preference projection

The projected row shape is:

```text
record_id and protected provenance (not model text)
prompt   = [system strict-JSON instruction, user Issue 010 prompt]
chosen   = [assistant accepted structured envelope]
rejected = [assistant behaviorally defective structured envelope]
pair_type = applicable_correction
```

The exact pinned processor renders the system/user prompt once with the same
no-thinking generation prefix used by the local provider. The framework then
receives only `record_id` plus rendered `prompt`, `chosen`, and `rejected`
strings. Native evidence and protected-group metadata remain in the typed
dataset and manifests, not in model-visible text.

### Fixed reference and reference log probabilities

The quantized base model loads the frozen SFT adapter as trainable adapter
`default`. Pinned TRL creates adapter `ref`; before any reference forward pass,
the pipeline replaces its parameter storage with exact detached copies of the
initial `default` tensors and verifies names, shapes, dtypes, bytes, hashes, and
frozen status. It then explicitly invokes the pinned trainer's reference
precomputation in deterministic record order.

The precomputed values are written before optimization, reloaded through a
strict typed manifest, checked for finite values and exact record identities,
and reattached to the trainer dataset. The `ref` tensor hash is measured before
and after training and must remain unchanged.

### Truncation audit

Before a reference forward pass or `train()`, the pipeline records prompt,
chosen-completion, rejected-completion, and combined token counts from the
exact processor-rendered strings. It requires complete prompt-prefix identity,
both combined lengths to be at most 2048, and both completion lengths to be
positive. TRL's prepared token IDs must then match the independent audit
exactly. The audit artifact is included in the run manifest. Unit tests include
an intentionally over-length completion that must fail.

### Immutable artifacts

Each run directory under `experiments/outputs/training/` contains:

```text
manifest.json
framework-dataset/        # run-local disk-backed Arrow materialization
reference-logps.json
truncation-audit.json
training-diagnostics.json
adapter/                  # only after a successful optimizer step
trainer/                  # ignored framework-local state
```

The manifest records successful and failed stages. Raw post-training
generation is written separately under `experiments/outputs/verification/`
before parsing, matching the Issue 013 ordering.

## Implementation sequence

### Step 1 — Freeze configuration and ordinary-preference dataset

Files:

- `configs/training/gemma4_12b_dpo_seed_14001.toml`
- `configs/training/gemma4_12b_dpo_seed_14002.toml`
- `configs/training/gemma4_12b_dpo_seed_14003.toml`
- `src/cvf_iotql/training/dpo_config.py`
- `src/cvf_iotql/training/preference_datasets.py`
- unit tests

Behavior:

- Strictly bind all model, SFT checkpoint, compiler, split, evidence, pair,
  objective, optimizer, and seed settings.
- Select and hash exactly three train preference pairs.
- Prove accepted/defective active native execution and exclude preservation.

Exit condition:

- All three profiles resolve the same preference dataset and different seeds
  without model, Docker, Kusto, network, or credential contact.

### Step 2 — Add truncation and fixed-reference artifacts

Files:

- `src/cvf_iotql/training/dpo_artifacts.py`
- `src/cvf_iotql/training/dpo_runtime.py`
- `src/cvf_iotql/training/manifests.py`
- unit tests

Behavior:

- Audit exact tokenized lengths.
- Verify TRL's train/reference adapters and immutable reference tensor hash.
- Write, reload, and reattach finite precomputed reference log probabilities.
- Record bounded diagnostics and normalized failures.

Exit condition:

- Runtime doubles prove precomputed values round-trip and contaminated,
  truncated, mutable-reference, or preservation inputs fail before an optimizer
  step.

### Step 3 — Implement bounded DPO training

Files:

- `src/cvf_iotql/training/dpo.py`
- `src/cvf_iotql/training/__init__.py`
- unit tests

Behavior:

- Load the exact frozen SFT adapter into the pinned quantized 12B model.
- Invoke pinned `DPOTrainer` with sigmoid loss and the committed memory profile.
- Require at least one finite optimizer step, save only the trained `default`
  adapter, and preserve immutable success/failure evidence.

Exit condition:

- The optional model stack remains lazy and unit tests run without Torch, a
  GPU, Docker, or Kusto.

### Step 4 — Add raw-first reload/generation and commands

Files:

- `src/cvf_iotql/training/dpo_adapters.py`
- `src/cvf_iotql/cli.py`
- `Makefile`
- CLI and adapter tests

Behavior:

- Validate profiles offline, run a bounded smoke, and reload one DPO adapter.
- Generate exactly one candidate from a train preference prompt under D-023,
  write raw output first, then apply the unchanged strict parser/static policy.

Exit condition:

- Deterministic doubles cover all dispositions and the real smoke path is
  invocable with explicit run and adapter paths.

### Step 5 — Run the local gates and synchronize documentation

Files:

- `BACKLOG.md`
- `DECISION_LOG.md`
- `README.md`
- `docs/ENGINEERING_PLAN.md`
- `docs/GEMMA4_MODEL_STRATEGY.md`
- this ExecPlan

Behavior:

- Freeze all config/data/reference/generation identities before the real DPO
  smoke or model output.
- Run one seed-14001 optimizer step and one raw-first adapter reload candidate.
- Record actual hashes, outcomes, failures, limitations, and generated-artifact
  exclusions.

Exit condition:

- Issue 014 is completed only if all strategy gates are met. Otherwise the
  exact unmet criterion and smallest next step remain visible.

## Validation plan

```bash
make PYTHON=.venv/bin/python format-check
make PYTHON=.venv/bin/python lint
make PYTHON=.venv/bin/python typecheck
make PYTHON=.venv/bin/python test
make PYTHON=.venv/bin/python validate-dpo-configs
make PYTHON=.venv/bin/python validate-frozen-sft
make PYTHON=.venv/bin/python \
  DPO_CONFIG=configs/training/gemma4_12b_dpo_seed_14001.toml \
  DPO_RUN_ID=issue-014-12b-dpo-smoke-seed-14001-r3 \
  DPO_MAX_STEPS=1 smoke-dpo-gemma4-12b
make PYTHON=.venv/bin/python \
  DPO_CONFIG=configs/training/gemma4_12b_dpo_seed_14001.toml \
  DPO_ADAPTER=experiments/outputs/training/issue-014-12b-dpo-smoke-seed-14001-r3/adapter \
  DPO_VERIFY_RUN_ID=issue-014-12b-dpo-smoke-seed-14001-r3-raw \
  verify-dpo-adapter
.venv/bin/python -m pip check
git diff --check
```

Expected observable outcomes:

- Offline validation reports three train-only, ordinary-preference profiles and
  no preservation records without loading a model or contacting Kusto.
- Unit tests remain independent of optional model dependencies and Docker.
- The one-step smoke either writes a complete success manifest or a normalized
  failure manifest; no failed run is described as successful.
- A successful smoke records a fixed reference, reloaded reference logps,
  non-truncated KQL completions, at least one finite optimizer step, diagnostics,
  and a reversible adapter hash.
- Reload records one raw response before strict parsing. A malformed response
  remains failed with no retry or parser change.
- Generated adapters, model outputs, trainer state, reference logps, telemetry,
  labels, and Kusto state remain ignored and uncommitted.
- Kusto integration is not an Issue 014 mechanics gate. The DPO smoke and
  reload verifier do not contact Kusto or inspect hidden labels.

## Progress

- [x] 2026-07-17: Read repository rules, project brief, plans, protocol,
  schemas, evaluation plan, relevant decisions, Issue 010 compiler plan,
  Issue 013 freeze, Issue 014 backlog, contextual-adaptation prompt, and Gemma
  strategy.
- [x] 2026-07-17: Confirmed a clean worktree and created this ExecPlan before
  implementation.
- [x] 2026-07-17: Audited the current compiled data: three train preference
  records (QD-01/QD-02/QD-10), all `apply_feedback`, all corrected-query
  targets, and all bound to active accepted/defective native execution.
- [x] 2026-07-17: Inspected pinned TRL `1.8.0`; its loaded-PEFT path copies the
  `default` adapter to frozen adapter `ref` and supports precomputed reference
  log probabilities.
- [x] 2026-07-17: Implemented and validated three strict seed-specific DPO
  configurations and the train-only preference projection.
- [x] 2026-07-17: Implemented exact prompt-prefix/truncation audits,
  disk-backed framework materialization, exact-storage fixed-reference
  inspection, strict reference-log-probability round-trip, diagnostics, and
  success/failure manifests.
- [x] 2026-07-17: Implemented bounded training commands and raw-first adapter
  verification through the shared local provider and strict parser.
- [x] 2026-07-17: Froze D-029 before model output; D-030 and D-031 preserve two
  zero-step failures and preregister the only mechanical corrections.
- [x] 2026-07-17: Completed the sole authorized v2 seed-14001 one-step smoke
  and the sole post-smoke raw candidate. The candidate passed strict parsing
  and static KQL validation and was not natively executed.
- [x] 2026-07-17: Synchronized the backlog, decision log, README, engineering
  plan, model strategy, and this ExecPlan; ran the full local quality suite;
  and confirmed generated model/run artifacts remain ignored.

## Discoveries and surprises

- The train branch contains three preference pairs but only one scenario family
  and one accepted query hash. The rejected hashes differ by mutation. This is
  sufficient for pipeline mechanics but makes a model-quality interpretation
  especially inappropriate.
- Pinned TRL already has the exact fixed-reference behavior needed for a
  pretrained PEFT starting policy: it creates a frozen `ref` adapter copy
  rather than using the raw base model as reference. The implementation must
  verify this behavior rather than independently loading a second 12B model.
- TRL's reference-log-probability cache is framework-internal. Issue 014 will
  additionally persist a strict record-ID-bound artifact and reload it before
  optimization so cache behavior is explicit and auditable.
- Pinned TRL's conversational preprocessing does not preserve the provider's
  no-thinking generation prefix: a generated prompt ends in an empty thought
  channel while a historical assistant turn does not. Provider-rendered string
  rows and an independent exact-prefix audit avoid silently slicing the
  completion at the wrong boundary.
- TRL attempted to reopen an in-memory dataset cache after its temporary parent
  had disappeared. Run-local Arrow materialization gave the cache a stable
  lifecycle without changing any model-visible row.
- PEFT's automatically created `ref` adapter was numerically equal to
  `default` but had a different storage dtype and byte hash. Exact detached
  storage copies before the first reference forward pass made the frozen
  policy literal and auditable.

## Decision log

- 2026-07-17: Define ordinary DPO as train-split `preference` records only.
  Exclude transfer and preservation records rather than filtering them after
  framework dataset creation.
- 2026-07-17: Use the exact frozen SFT adapter as both initial train policy and
  immutable reference policy; verify TRL's `ref` tensor copy before training.
- 2026-07-17: Use three committed seed profiles but run only one one-step
  engineering smoke in this issue. Multi-seed effectiveness experiments remain
  unrun.
- 2026-07-17: Persist and reload precomputed reference log probabilities with
  record IDs instead of relying only on an opaque framework cache.
- 2026-07-17: D-029 froze the original one-attempt profile; D-030 preserved its
  zero-step cache-lifecycle failure and authorized provider-rendered,
  disk-backed rows; D-031 preserved the second zero-step reference-storage
  failure and authorized one exact-storage v2 attempt.
- 2026-07-17: D-032 freezes the completed v2 mechanics evidence and closes the
  Issue 014 engineering gate without promoting the adapter to a research
  result.

## Outcomes and retrospective

Issue 014 now supplies an ordinary-DPO path from the exact D-028 SFT adapter,
with strict three-seed configurations, evidence-bound train-only pairs,
provider-identical prompt rendering, fixed-reference inspection, persisted and
reloaded reference log probabilities, truncation protection, immutable
diagnostics, and raw-first adapter reload verification.

The only completed training run is
`issue-014-12b-dpo-smoke-seed-14001-r3`. It took one optimizer step over three
`applicable_correction` records (QD-01, QD-02, and QD-10), selected zero
preservation and transfer records, kept the reference tensor hash unchanged,
and saved adapter tree SHA-256
`884c7b241c0b76a6ed29a189a5d6a8e2277437f194e193fa069e77a4ef585503`.
The no-truncation audit passed at maximum combined lengths 770 chosen and 752
rejected against the frozen 2048-token limit. Peak allocated and reserved CUDA
memory were 18,635,180,544 and 24,935,137,280 bytes; these are resource
diagnostics, not performance benchmarks.

The sole reload candidate was recorded before parsing, used one candidate with
zero retries or repairs, and received `static_valid_not_executed`. It is not a
native behavioral result. Two earlier attempts remain immutable zero-step
failures: one exposed a transient Arrow-cache lifecycle defect, and one exposed
non-identical reference storage. Neither produced an adapter or model output.

The train partition remains only three records from one scenario family and
one accepted-query target. No multi-seed experiment, validation or final-test
evaluation, Correction Gain, Spillover Harm, comparative effectiveness,
generalization, production, or speed claim follows from this engineering
smoke. Generated datasets, caches, adapters, logs, and model outputs remain
ignored and uncommitted.

Validation evidence recorded on 2026-07-17:

- `rtk make PYTHON=.venv/bin/python format-check` reported 176 files already
  formatted.
- `rtk make PYTHON=.venv/bin/python lint` reported all checks passed.
- `rtk make PYTHON=.venv/bin/python typecheck` reported no issues in 172 source
  files.
- `rtk make PYTHON=.venv/bin/python test` exited zero after collecting 411 unit
  tests; the compact confirmation `rtk .venv/bin/python -m pytest -q` reported
  411 passed.
- `rtk make PYTHON=.venv/bin/python validate-dpo-configs` validated all three
  v2 profiles, the shared three-record semantic/framework hashes, and zero
  preservation/transfer records without model or Kusto contact.
- `rtk make PYTHON=.venv/bin/python validate-frozen-sft` verified the exact
  D-028 adapter and gate bindings locally.
- `rtk .venv/bin/python -m pip check` reported no broken requirements.
- `rtk run "git diff --check"` exited zero after documentation cleanup.
- The successful real command used
  `DPO_RUN_ID=issue-014-12b-dpo-smoke-seed-14001-r3` and
  `DPO_MAX_STEPS=1`; it exited zero with one optimizer step. The subsequent
  `verify-dpo-adapter` command used the saved r3 adapter and run ID
  `issue-014-12b-dpo-smoke-seed-14001-r3-raw`; it exited zero with
  `static_valid_not_executed`.

The Docker/Kusto integration target was not run for Issue 014. The standard
DPO training and reload-verification paths do not request native execution,
and no Kusto-backed outcome is claimed.
