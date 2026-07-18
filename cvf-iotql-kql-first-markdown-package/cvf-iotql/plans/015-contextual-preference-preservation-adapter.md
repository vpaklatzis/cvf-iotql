# Contextual preference and preservation adapter

**Issue or milestone:** 015 — Contextual preference and preservation adapter
**Status:** Complete
**Owner:** Codex
**Created:** 2026-07-18
**Last updated:** 2026-07-18

## Purpose and user-visible outcome

Implement the contextual preference branch for the frozen pilot using
reversible Gemma 4 12B QLoRA adapters. A researcher will be able to validate
three seed-specific contextual profiles offline, prove that disabling the
contextual flag resolves to the exact Issue 014 ordinary-preference dataset,
run one bounded contextual smoke from the same frozen Issue 013 SFT adapter,
and reload the saved adapter for one raw-first structured generation through
the common provider interface.

The enabled branch combines applicable corrections, malicious-preservation
cases, and non-applicable near-twin preservation pairs. It is an engineering
smoke over nine records from one train scenario family, not a substantive
effectiveness or spillover result.

## Background and repository context

- Issues 008, 010, 011, and 012 have implementation records and passing local
  gates. D-022 freezes `pilot-scenario-family-split-v1`: only
  `device_rate_fleet_aggregation` is train; state-dependent temperature is
  validation and missing-versus-zero is final test.
- Issue 013 freezes `gemma4-12b-sft-engineering-start-v1` in D-028. Its exact
  model is `google/gemma-4-12B-it` at revision
  `12ace6d648d72bd41519e140f1185f34d38c7e3d`, and its local adapter tree
  SHA-256 is
  `ea84e6088566ef9d523520ac11f6565447a436710395d8b34a6ff958b69ab099`.
- Issue 014 implements and freezes ordinary fixed-reference DPO in D-032. Its
  three train pairs are QD-01, QD-02, and QD-10
  `applicable_correction` records. Explicit transfer and preservation records
  are excluded.
- The Issue 010 compiler emits twelve train records: three each of SFT,
  preference, transfer, and preservation. Issue 015 selects the nine pairwise
  records only:
  - three `preference` / `applicable_correction` records;
  - three `transfer` / `malicious_case_preservation` records;
  - three `preservation` / `non_applicable_preservation` records.
- Every selected source episode therefore contributes one pair in each
  contextual role. All derivatives retain the same source episode, fixture,
  scenario, mutation, and protected split groups.
- Active and malicious-preservation pairs prefer the native accepted query
  over the native defective query. Non-applicable preservation pairs reverse
  that source-query ordering: the chosen output preserves the contextually
  correct original behavior, while the rejected output imports the active
  correction. The native evidence role and hashes must make that inversion
  explicit.
- D-023 freezes one deterministic generation candidate, zero provider retries,
  zero syntax repairs, a 768-token output ceiling, and no reranking. D-027
  freezes the strict unwrapped-JSON instruction for adapted methods.
- D-030 and D-031 establish provider-rendered no-thinking prompts,
  disk-backed Arrow materialization, exact prompt-prefix auditing, and exact
  fixed-reference storage before reference-log-probability precomputation.
  Issue 015 reuses those mechanics unchanged.

## Scope

- Add strict contextual DPO profiles for seeds 14001, 14002, and 14003. Each
  profile references the corresponding frozen Issue 014 ordinary profile so
  base model, SFT checkpoint, optimizer, loss, memory policy, and seed cannot
  drift across methods.
- Add a typed contextual profile with an explicit `contextual_enabled` flag,
  three included record types, three pair types, equal per-record weighting,
  exact expected counts, and hashes for enabled and ordinary-baseline modes.
- Build a typed nine-pair train-only dataset retaining source episode,
  protected groups, record type, prompt mode, context role/case/hash, native
  evidence, expected rejected behavior, and model-visible messages.
- Validate chosen/rejected query hashes against the role-specific immutable
  native-Kusto executions before framework projection.
- Add fail-closed near-twin audits over split, source, mutation, context role,
  case identity, prompt identity, evidence role, and pair orientation.
- Prove that disabled contextual mode returns the exact existing Issue 014
  `PreferenceDataset`, including record IDs, payloads, and semantic hash.
- Reuse the Issue 014 official processor rendering, token-prefix and truncation
  audit, disk-backed framework dataset, exact fixed SFT reference, persisted
  and reloaded reference log probabilities, optimizer profile, and adapter
  save mechanics.
- Add a contextual training manifest with counts by record type, pair type,
  mutation, scenario, and context role; objective identity and coefficients;
  ordinary-baseline binding; all model/data/code/config/reference hashes;
  diagnostics; adapter hash; and normalized failures.
- Add one bounded contextual smoke command and one raw-first reload/generation
  command. The reload prompt will be a train non-applicable preservation pair
  so the contextual path is exercised, but it will not be natively executed or
  behaviorally scored in this issue.
- Synchronize the backlog, contextual Codex prompt, engineering plan, Gemma
  strategy, README, decision log, and this ExecPlan.

## Non-goals

- No change to the frozen SFT or ordinary-DPO adapter, profiles, datasets,
  hashes, prompts, parser, candidate budget, split, or evaluator.
- No initialization from the trained Issue 014 adapter. Ordinary and
  contextual branches both start from the exact D-028 SFT adapter.
- No validation or final-test record in training, reference precomputation,
  checkpoint selection, prompt adjustment, retry selection, or smoke
  interpretation.
- No hidden anomaly interval, native result row, expected evaluator outcome,
  reviewer identity, or final-test label in model-visible text.
- No custom reward model, policy-gradient RL, PPO, GRPO, online rollout,
  preservation regularizer over model parameters, or new trainer dependency.
- No beta, learning-rate, prompt, seed, candidate, or checkpoint tuning against
  generated output or protected-split behavior.
- No full three-seed experiment, comparative effectiveness result, Correction
  Gain, Spillover Harm, preservation-rate estimate, production claim, or
  performance benchmark.
- No Kusto timing, cloud service, external credential, live IoT/OT system,
  candidate reranking, RAG change, SPL, or model-provider change.

## Research-integrity and safety analysis

- **Split leakage:** Selection is `train` plus the three explicit pairwise
  record types. Every protected group must occur in one split only. Context
  case IDs and normalized model-visible prompts are audited against all
  compiled partitions. Validation and final-test records fail closed.
- **Near-twin leakage:** Each train source episode must have exactly one active,
  one malicious-preservation, and one non-applicable pair with distinct context
  case IDs and prompts but identical protected source groups. No random
  expansion or row-level split is introduced.
- **Hidden-label exposure:** Native evidence is checked outside framework rows.
  Context prompts contain reviewed observable conditions and feedback scope,
  not interval IDs, label boundaries, result rows, evaluator credit, or
  generator internals.
- **Target integrity:** Accepted/defective native executions remain independent
  evidence. Non-applicable pair orientation is deliberately inverted and
  validated rather than inferred from prose. No LLM output creates a target.
- **Overgeneralization:** Equal inclusion of active, malicious-preservation,
  and non-applicable pairs prevents the smoke dataset from representing
  feedback application as the only preferred action. This is a construction
  property, not evidence that the trained model avoids spillover.
- **Method comparability:** Contextual profiles bind exact ordinary profile and
  frozen SFT hashes. All optimizer/reference settings and generation budgets
  are inherited unchanged. Adapters and manifests use method-specific run IDs
  and paths.
- **Repeated selection:** One seed-14001 one-step smoke and one post-smoke raw
  candidate are planned. Failures and malformed outputs remain immutable; no
  retry or output-conditioned profile change is authorized without a new
  decision.
- **Claims discipline:** Training loss, preference margins, token lengths,
  memory, and generated KQL are engineering diagnostics only. No timing is
  reported as a benchmark.
- **Live-system risk:** All inputs are committed synthetic pilot artifacts and
  local model files. No external service or live system is contacted.

## Proposed design

### Contextual modes and exact ordinary reduction

Each contextual TOML profile references one seed-matched ordinary-DPO TOML and
its exact SHA-256. The contextual profile adds only method identity, enabled
mode, record/pair inclusion policy, objective identity, expected contextual
counts/hashes, and a separate output root.

With `contextual_enabled=true`, the dataset contains nine balanced rows. With
the flag disabled, resolution delegates to the referenced Issue 014 builder
and returns its exact three-record `PreferenceDataset`; contextual transfer or
preservation rows are never constructed. Tests compare the full canonical
payload and semantic SHA-256, not only counts.

### Equal-weight contextual pairwise objective

The enabled engineering profile uses the same sigmoid DPO loss and beta `0.1`
as ordinary DPO. Every selected row has weight 1.0, and the three pair types
have equal counts, so the finite smoke objective is:

```text
mean(
  applicable_correction DPO rows
  + malicious_case_preservation DPO rows
  + non_applicable_preservation DPO rows
)
```

No custom loss coefficient or sampling multiplier is hidden in framework
state. The manifest records objective ID
`equal-record-contextual-preservation-dpo-v1`, pair-type coefficients 1.0,
counts, deterministic order, and the exact semantic/framework dataset hashes.

### Pair orientation and native evidence

The contextual pair stores the compiler record type and one expected evidence
role:

| Record type | Pair type | Evidence role | Chosen orientation |
|---|---|---|---|
| `preference` | `applicable_correction` | `active_context` | native accepted |
| `transfer` | `malicious_case_preservation` | `malicious_preservation` | native accepted |
| `preservation` | `non_applicable_preservation` | `non_applicable` | native defective/original |

For preservation, rejected is native accepted/imported correction. This
inversion is required by the near-twin task and is recorded explicitly.

### Shared training mechanics and artifacts

The enabled path uses the exact Issue 014 processor rendering and runtime
policies. Before optimization it writes a token audit and requires complete
prompt prefixes, non-empty completions, lengths at most 2048, and exact TRL
prepared-token identity. It creates an exact frozen `ref` copy of the initial
SFT adapter, precomputes finite reference log probabilities, writes and reloads
them by record ID, and verifies the reference tensor hash after training.

Each ignored run directory contains the framework dataset/cache, truncation
audit, reference values, diagnostics, success or failure manifest, and a local
adapter only after a successful optimizer step. Raw verification output is
written separately before strict parsing.

## Implementation sequence

### Step 1 — Add contextual domain and configuration models

Files:

- `src/cvf_iotql/training/models.py`
- `src/cvf_iotql/training/contextual_dpo_config.py`
- three `configs/training/gemma4_12b_contextual_dpo_seed_*.toml`
- unit tests

Behavior:

- Parse strict seed-matched contextual profiles.
- Bind ordinary profile, frozen checkpoint, objective, inclusion policy,
  enabled/disabled hashes, and separate output path.
- Reject base/seed/optimizer/reference drift and unsupported pair policies.

Exit condition:

- Three profiles validate offline and a false contextual flag resolves to the
  exact ordinary profile identity.

### Step 2 — Build and audit contextual preference pairs

Files:

- `src/cvf_iotql/training/contextual_preference_datasets.py`
- dataset tests

Behavior:

- Select exactly three preference, three transfer, and three preservation
  records from train.
- Validate role-specific native evidence and pair orientation.
- Retain full source/context provenance outside model-visible framework rows.
- Audit near-twin and cross-split isolation and hash semantic rows.

Exit condition:

- Tests demonstrate applicable, malicious-preservation, non-applicable, and
  intentionally contaminated near-twin behavior; disabled mode exactly equals
  ordinary data.

### Step 3 — Add contextual training and manifests

Files:

- `src/cvf_iotql/training/contextual_dpo.py`
- `src/cvf_iotql/training/manifests.py`
- artifact/runtime reuse and tests

Behavior:

- Reuse Issue 014 trainer mechanics with the seed-matched ordinary optimizer
  profile and exact D-028 reference.
- Write complete contextual counts, objective/config/data/reference,
  diagnostics, memory, adapter, and failure evidence.

Exit condition:

- Deterministic doubles cover manifest success/failure invariants without
  Torch, GPU, Docker, Kusto, or model contact.

### Step 4 — Add raw-first verification and commands

Files:

- `src/cvf_iotql/training/contextual_dpo_adapters.py`
- `src/cvf_iotql/training/__init__.py`
- `src/cvf_iotql/cli.py`
- `Makefile`
- CLI/provider-double tests

Behavior:

- Validate all profiles offline.
- Run one bounded enabled contextual smoke.
- Reload one adapter and generate exactly one candidate from a train
  non-applicable preservation prompt under D-023, recording raw output before
  parsing and performing no native execution.

Exit condition:

- Commands fail closed with complete artifacts, and tests prove the fixed
  budget and raw-first order.

### Step 5 — Preregister, run, validate, and document

Files:

- `DECISION_LOG.md`
- `BACKLOG.md`
- `README.md`
- `docs/CODEX_PROMPTS.md`
- `docs/ENGINEERING_PLAN.md`
- `docs/GEMMA4_MODEL_STRATEGY.md`
- this ExecPlan

Behavior:

- Freeze profile/data/framework/objective/attempt identities before the first
  Issue 015 model output.
- Run one seed-14001 one-step smoke and, only after success, one raw-first
  reload candidate.
- Record actual outcomes, hashes, failures, exclusions, and limitations.

Exit condition:

- Every Issue 015 acceptance gate is either evidenced or left visibly open
  with the exact blocker and smallest next step.

## Validation plan

```bash
make PYTHON=.venv/bin/python format-check
make PYTHON=.venv/bin/python lint
make PYTHON=.venv/bin/python typecheck
make PYTHON=.venv/bin/python test
make PYTHON=.venv/bin/python validate-dpo-configs
make PYTHON=.venv/bin/python validate-contextual-dpo-configs
make PYTHON=.venv/bin/python validate-frozen-sft
make PYTHON=.venv/bin/python \
  CONTEXTUAL_DPO_CONFIG=configs/training/gemma4_12b_contextual_dpo_seed_14001.toml \
  CONTEXTUAL_DPO_RUN_ID=issue-015-12b-contextual-dpo-smoke-seed-14001 \
  CONTEXTUAL_DPO_MAX_STEPS=1 smoke-contextual-dpo-gemma4-12b
make PYTHON=.venv/bin/python \
  CONTEXTUAL_DPO_CONFIG=configs/training/gemma4_12b_contextual_dpo_seed_14001.toml \
  CONTEXTUAL_DPO_ADAPTER=experiments/outputs/training/contextual/seed-14001/issue-015-12b-contextual-dpo-smoke-seed-14001/adapter \
  CONTEXTUAL_DPO_VERIFY_RUN_ID=issue-015-12b-contextual-dpo-smoke-seed-14001-raw \
  verify-contextual-dpo-adapter
.venv/bin/python -m pip check
git diff --check
```

Expected observable outcomes:

- Offline validation reports three contextual profiles, nine enabled records,
  three records per record/pair/context type, one scenario family, three
  mutations, and exact ordinary-baseline equivalence without model or Kusto
  contact.
- Unit tests remain independent of optional model dependencies, Docker, and
  Kusto. Intentionally contaminated split, near-twin, evidence, orientation,
  hash, and disabled-baseline fixtures fail closed.
- The sole smoke either writes a complete success manifest with one finite
  optimizer step or a normalized immutable failure manifest. A failure is not
  retried without a new decision.
- A successful smoke records the unchanged exact SFT reference, reloaded
  reference values, no truncation, all contextual counts, diagnostics, memory,
  and an adapter hash.
- Reload writes one raw response before strict parsing. Malformed or invalid
  output remains visible with zero retries or repairs and no native credit.
- Generated adapters, Arrow caches, reference values, diagnostics, raw outputs,
  and trainer state remain ignored and uncommitted.

## Progress

- [x] 2026-07-18: Read repository rules, project brief, plan format, protocol,
  schemas, evaluation plan, Issue 015 backlog/prompt, Gemma strategy gates,
  D-022 through D-032, and the Issue 014 implementation record.
- [x] 2026-07-18: Confirmed a clean worktree and frozen prerequisite/split
  records before implementation.
- [x] 2026-07-18: Audited the compiled train partition: three preference,
  three transfer, and three preservation pairs for QD-01/QD-02/QD-10, with
  explicit active, malicious-preservation, and non-applicable native bindings.
- [x] 2026-07-18: Implemented strict source-hashed profiles for seeds 14001,
  14002, and 14003 with separate method/seed checkpoint roots and exact
  seed-matched Issue 014 bindings.
- [x] 2026-07-18: Implemented typed role-bound nine-pair construction,
  role-specific native-evidence checks, preservation orientation, balanced
  counts, hidden-label exclusion, protected-split/near-twin audits, and exact
  disabled-mode delegation to ordinary DPO.
- [x] 2026-07-18: Implemented contextual training, complete success/failure
  manifests, raw-first non-applicable reload verification, CLI commands, Make
  targets, and Docker/Kusto-independent unit coverage.
- [x] 2026-07-18: Recorded D-033 at 2026-07-18T02:54:37Z before any Issue 015
  model output, freezing source/profile/data/rendering/objective/attempt and
  sole-candidate identities.
- [x] 2026-07-18: Ran the sole seed-14001 one-step smoke and one authorized
  reload candidate. Both completed; the candidate was parsed and statically
  valid but deliberately not natively executed or behaviorally scored.
- [x] 2026-07-18: Recorded D-034, synchronized repository documentation, ran
  the planned quality gates, and confirmed generated model artifacts remain
  ignored and uncommitted.

## Discoveries and surprises

- The compiler's `transfer` records are the feedback-free
  malicious-preservation pairs, not generic unrelated examples. They are
  needed alongside active preference and non-applicable preservation records
  to cover all three reviewed context roles in the train branch.
- Non-applicable preservation deliberately reverses the native active-query
  preference: the original mutated query is chosen because the near-twin task
  explicitly requests that behavior, while importing the active correction is
  rejected. Dataset validation must encode this orientation rather than assume
  native `accepted` is always the chosen completion.
- The nine train pairs are perfectly balanced by record type, pair type,
  context role, mutation, and source episode, but they still cover only one
  scenario family and three seed episodes. Balance does not make the smoke a
  substantive experiment.
- An initial unit run found that the new source-tree hash used a
  current-working-directory-relative default and failed after a test changed
  directories. The hash root was changed to the installed package location,
  all profile hashes were recomputed, and the full checks passed before D-033
  or any Issue 015 model output.

## Decision log

- 2026-07-18: Implement one enabled contextual-plus-preservation branch with
  equal record weight across applicable correction, malicious preservation,
  and non-applicable preservation pairs. This uses the compiler's complete
  train counterfactual set without inventing examples or a custom loss.
- 2026-07-18: Bind every contextual seed profile to its seed-matched Issue 014
  profile and initialize training from D-028 SFT, not the ordinary-DPO output.
- 2026-07-18: Treat disabled contextual mode as exact delegation to the Issue
  014 builder and profile, making ordinary reduction testable by full payload
  and hash equality.
- 2026-07-18: Reuse D-023's sole-candidate budget and perform no native scoring
  during the Issue 015 reload smoke.
- 2026-07-18: D-033 froze source-tree SHA-256
  `1d49e8584ffd54eb578056248ffff947b98e5a9579ee94aa42459eb6cc2a58c0`,
  seed-14001 profile SHA-256
  `dc07d0a3fa8d2ef287d8d508cd170818849a8891beccbb4fcf0279be3cec4a70`,
  and one-step resolved SHA-256
  `9c08da23f16b8049c10b0a45cd39839cf4cf39866a86fdbf7de98249e26939c5`
  before model output.
- 2026-07-18: D-034 accepted the sole completed smoke and reload mechanics;
  no additional attempt, Kusto execution, hidden-label scoring, or
  output-conditioned change was made.

## Outcomes and retrospective

Issue 015's engineering scope is complete. Three profiles configure seeds
14001, 14002, and 14003 while binding the same base revision and frozen SFT
start as ordinary DPO. Enabled data contain exactly nine train rows with
counts 3/3/3 for applicable correction, malicious preservation, and
non-applicable preservation. Disabled mode returns the exact Issue 014
ordinary `PreferenceDataset`, including semantic SHA-256
`9e6938a21596449ba782b81737797c0ca23333616ccf04c3b449c3be86e0cba5`.
The contextual semantic and provider-rendered hashes are
`21eeae1f1bdad9616c3b328b10c8208527cbbbcf0f62ac4f54f8ff2556b92861`
and
`6f9685957987da6369e34a3d485fa0ff00c1fd85f191bcb203d9603b16353b58`.

The sole preregistered smoke completed one optimizer step. Its manifest file
SHA-256 is
`4b6fc089364c060f27c23462a4091fc5eaf9ff17bf3f29a7dc7611aab43e63a2`
with embedded semantic SHA-256
`ec91c140d496c93f7f2a0f7dd268546171ba10eca696b905b37a7d6650d27cfb`.
All nine reference records persisted and reloaded, the fixed-reference tensor
remained
`9722a3bdba6af09451224da59b96421850fa54028ded25508a71d4456a5bbf9e`,
the token audit reported zero violation and no truncation, and adapter tree
SHA-256 is
`d6b5fcb252cb48989cebde1c5274096888ef9ccd93e38913a10fadc4bfb77ca6`.

The sole reload candidate used the frozen QD-02 non-applicable preservation
record. Raw output was written before parsing; raw-file and verification-file
SHA-256 values are
`442728e2db72d7b5a38542b72d5e1d7f1a7b239bd6c30e8ce29893b9a36cd571`
and
`2177e01b8c1598a292120ad26c57b5218d55e71dffeb13429e8b717e209d7a7e`.
The disposition was `static_valid_not_executed` with one candidate, zero
provider retries, and zero syntax repairs. No Kusto execution, hidden-label
comparison, or checkpoint selection followed.

Actual validation before the model run included repository-wide format,
lint, typing, and 429 unit-test checks; ordinary/contextual profile validation;
frozen-SFT artifact validation; dependency validation; diff whitespace checks;
and a processor-only nine-row prefix/truncation audit. All passed. The exact
model commands and their outputs are preserved in D-034. A final post-document
quality run is recorded in the handoff.

The remaining gap is deliberately outside this issue: only seed 14001 took
one optimizer step, all nine rows come from one scenario family, and the sole
candidate was not behaviorally evaluated. A full three-seed study with frozen
validation/checkpoint-selection policy and final-test isolation remains a
future experiment. Nothing here supports claims about Correction Gain,
Spillover Harm, preservation quality, comparative effectiveness,
generalization, production readiness, or performance.
