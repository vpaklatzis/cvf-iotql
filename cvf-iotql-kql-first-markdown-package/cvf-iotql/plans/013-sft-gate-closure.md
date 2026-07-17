# Issue 013 gate closure — primary 12B structured output and native behavior

**Issue or milestone:** 013 gate-closure follow-up
**Status:** Complete
**Owner:** Codex
**Created:** 2026-07-17
**Last updated:** 2026-07-17

## Purpose and user-visible outcome

Close the two gates that remain after the Issue 013 mechanics commit
`b28c2c3`: strict structured output from the primary Gemma 4 12B adapter and
native behavioral evaluation on a matching frozen development fixture. A
researcher will be able to validate one hash-bound gate configuration, reload
one exact adapter, record one raw output before parsing, and then evaluate a
strictly parsed candidate against synthetic Kusto telemetry and private hidden
intervals. The result will either freeze a qualifying SFT adapter for Issue 014
or preserve a precise blocking failure.

This is an engineering go/no-go gate, not a model-effectiveness experiment.

## Background and repository context

- `plans/013-sft-adapter.md` records successful deterministic E4B and 12B
  ten-step QLoRA smokes. The primary 12B adapter reloads, but its fixed output
  begins with a Markdown JSON fence and receives a strict parser failure.
- `docs/GEMMA4_MODEL_STRATEGY.md` requires a frozen SFT adapter, reload and
  generation success, and Kusto scoring of fixed development output before
  full preference work.
- D-022 assigns `device_rate_fleet_aggregation` to train. The first sorted SFT
  record is `compiled-sft-1691572ce255a2b90244`, QD-02 wrong-time-bin feedback.
  Its accepted target is behaviorally equivalent to canonical fixture
  `kql-device-rate-good-v1` but the gate will score behavior, not query-text
  equality.
- The existing Issue 006/008 oracle already fixes the synthetic dataset,
  causal window, exact native schema, private interval, normal case,
  malicious-preservation case, matching tolerance, and post-cutoff audit.
- D-023 fixes one candidate, zero provider retries, zero repair attempts,
  deterministic decoding, 768 output tokens, and no reranking. Those values do
  not change here.
- The following identities were measured before this plan and before any new
  12B output:
  - generator semantic SHA-256:
    `2b5ee96a6838ade56d8a867f14ce19e08170bf309e1199e484eed14a2c8d9455`;
  - dataset ID: `dataset-2b5ee96a6838ade5`;
  - Issue 006 expectations file SHA-256:
    `a23f9aa3b7fbdcd92fba5e1c0f2b6cf0129ca49b6bd7fc69fad06d4e35fc5552`;
  - evaluation policy semantic SHA-256:
    `ca798f2ef5c63e852c95dff438c5a63bf96f366cf3ed9cfe935e52b4cdc35970`;
  - baseline generation policy semantic SHA-256:
    `ba8af297d88cedf7ac89df07b837212ced7b04f1b69b01737f6b6b743f9f644e`;
  - canonical device-rate query SHA-256:
    `3e12d73ea9d092337688367e70471b0db7b2a117d8dcf794572552cd35a67ec2`;
  - compiled source-records SHA-256:
    `e6c39ca8ecd3f2a5d05c1ec046efe3bfb35c4350e935fc9ef461d51056951b79`.

## Scope

- Add a strict, versioned SFT development-gate configuration binding all
  source, model, adapter, generation, native-data, private-oracle, and evaluator
  identities.
- Version the shared output-conformance instruction so every model method asks
  for exactly one unwrapped JSON object whose first and last output characters
  are `{` and `}`.
- Apply the same instruction to frozen, prompt-only, RAG, SFT, and later
  preference requests; do not add a method-specific repair advantage.
- Retrain the deterministic ten-step 12B smoke because the model-visible system
  message and therefore the SFT dataset hash change.
- Preserve one raw 12B response before strict parsing. Keep one candidate,
  zero retries, zero repair attempts, and no reranking.
- Add a model-free native gate command that consumes the immutable raw record,
  creates a disposable database, ingests only query-visible synthetic data,
  runs the required post-cutoff audit, executes the candidate causally, and
  evaluates the three frozen private behavior cases.
- Freeze the adapter only if strict parsing, static policy, native execution,
  output schema, causal audit, intended detection, normal classification, and
  malicious preservation all pass.

## Non-goals

- Stripping Markdown fences, coercing output, weakening the strict parser, or
  changing expected native rows to accommodate model output.
- Adding retries, syntax repair, multiple candidates, reranking, or
  validation-label checkpoint selection.
- Requiring generated KQL to equal the canonical query text.
- Full SFT, hyperparameter search, DPO, contextual preference training, or
  Issue 014 implementation.
- Using the validation or final-test scenario families, final-test labels, live
  telemetry, cloud Kusto, credentials, or performance timing.
- Claiming generalization or improvement from one train-family engineering
  gate.

## Research-integrity and safety analysis

- **Post-observation amendment:** The fenced 12B development output and the
  strict E4B output have already been inspected. D-027 records this explicitly.
  No final-test model output or final-test metric has been inspected. The new
  instruction is an output-protocol clarification applied equally to every
  method, not a behavioral target change.
- **Hidden-label exposure:** The model generation process receives only the
  audited Issue 010 prompt. Labels and behavior cases are loaded only by the
  separate model-free evaluator after the raw output is immutable. Kusto
  receives only query-visible telemetry; private files are never ingested or
  mounted as query sources.
- **Split leakage:** The gate uses only the D-022 train scenario and cannot be
  reported as held-out effectiveness. Validation and final-test records remain
  unavailable to training, prompt tuning, adapter selection, and generation.
- **Metric shopping:** The gate reuses unchanged `pilot-evaluation-v1`, all
  three precommitted rate behavior cases, and the existing causal perturbation
  rule. It does not introduce a new threshold or exact-query criterion.
- **Repeated tuning:** Exactly one post-amendment 12B candidate is permitted.
  If it still fails strict output, no automatic cleanup or second prompt edit
  is allowed under this plan; a new reviewed amendment is required.
- **Causal leakage:** Attribution remains half-open on EventTime and data
  availability remains bounded by IngestionTime. A meaningful post-cutoff
  perturbation must change the retrospective control without changing the
  causal result.
- **Claims discipline:** Passing means the adapter is mechanically eligible as
  a shared Issue 014 starting point. It is not a model-quality result and the
  three-record, one-family SFT data remains inadequate for substantive claims.

## Proposed design

### Frozen gate configuration

`configs/evaluation/gemma4_12b_sft_gate.toml` will contain only strict known
keys and a canonical semantic hash. It binds:

- the exact 12B model and processor revision;
- training configuration, seed, compiler records, projected SFT dataset, and
  required source record;
- output-conformance policy and shared system-message hash;
- D-023 generation policy and fixed attempt/selection values;
- generator configuration, dataset ID, expectations file, evaluation policy,
  canonical reference fixture, analysis window, and three behavior case IDs;
- `final_test_records_allowed=false` and
  `hidden_labels_available_to_model=false`.

Unknown, stale, cross-split, or mismatched values fail before model or Kusto
contact.

### Output conformance

The shared system instruction will be versioned as
`strict-json-object-no-markdown-v2`. It will require exactly one JSON object,
first output character `{`, last output character `}`, and no Markdown, code
fence, prefix, or suffix. Training targets and the parser remain unchanged:
targets already contain bare canonical JSON and the parser still performs no
repair.

This plan permits only that instruction-level change. If the sole candidate is
still fenced or otherwise malformed, the gate remains blocked. Grammar
constrained decoding, token bans, stopping criteria, or parser changes require
a separate decision because they change generation behavior after observation.

### Raw-first native gate

Generation and behavioral evaluation remain separate:

```text
pinned adapter + frozen prompt
  -> one raw output written atomically
  -> strict parser
  -> model process no longer needed
  -> generate deterministic visible telemetry and private labels separately
  -> disposable Kusto database ingests visible telemetry only
  -> post-cutoff causal audit
  -> native candidate execution
  -> private interval/case evaluation
  -> immutable gate and EvaluationRecord artifacts
  -> database and local generated/private directories removed
```

The gate requires behaviorally correct outcomes for:

- `case-rate-intended-v1`;
- `case-rate-normal-device-v1`;
- `case-rate-preservation-device-v1`.

The gate records interval precision/recall and individual case outcomes; no
composite score is added.

## Implementation sequence

### Step 1 — Freeze amendment and gate schema

Files:

- `plans/013-sft-gate-closure.md`
- `DECISION_LOG.md`
- `BACKLOG.md`
- `configs/evaluation/gemma4_12b_sft_gate.toml`
- `src/cvf_iotql/training/gate_config.py`
- `tests/unit/test_sft_gate_config.py`

Behavior:

- Record observed prior output and no final-test inspection.
- Strictly bind every gate identity and reject unknown or mismatched fields.

Exit condition:

- Offline validation resolves one exact gate without model or Kusto contact.

### Step 2 — Version the method-equal output instruction

Files:

- `src/cvf_iotql/models/formatting.py`
- `configs/training/gemma4_12b_sft.toml`
- `configs/training/gemma4_e4b_sft_smoke.toml`
- baseline/training unit tests

Behavior:

- Apply the v2 no-Markdown strict-JSON instruction to all methods.
- Recompute and freeze the projected SFT dataset identity.
- Keep parser, candidate budget, retries, repairs, and selection unchanged.

Exit condition:

- Unit tests prove all methods share the exact message and that fenced JSON is
  still rejected.

### Step 3 — Implement model-free native gate evaluation

Files:

- `src/cvf_iotql/training/gates.py`
- `src/cvf_iotql/cli.py`
- `Makefile`
- unit and marked Kusto integration tests

Behavior:

- Consume and hash-verify an immutable raw adapter output.
- Validate all gate bindings before execution.
- Evaluate strict output using existing Issue 008 causal and interval APIs.
- Write immutable machine-readable gate/evaluation artifacts.
- Clean disposable database and visible/private generated trees.

Exit condition:

- A deterministic fake-output unit test and canonical-query native integration
  test pass without exposing private labels to Kusto.

### Step 4 — Run the sole post-amendment 12B candidate

Behavior:

- Run one deterministic ten-step 12B smoke under the updated prompt identity.
- Reload it once and preserve raw output before parsing.
- Do not retry or revise the prompt if strict parsing fails.

Exit condition:

- Adapter and raw-output hashes are recorded, whether successful or failed.

### Step 5 — Evaluate and freeze or block

Behavior:

- If strict parsing succeeds, run the native development gate once.
- Freeze exact adapter/gate/evaluation hashes only when all validity, causal,
  intended, normal, and preservation checks pass.
- Otherwise leave Issue 014 preference training blocked with the smallest next
  reviewed step.

Exit condition:

- The plan records actual commands and outcomes without changing expected data.

## Validation plan

```bash
make PYTHON=.venv/bin/python format-check
make PYTHON=.venv/bin/python lint
make PYTHON=.venv/bin/python typecheck
make PYTHON=.venv/bin/python test
make PYTHON=.venv/bin/python validate-sft-configs
make PYTHON=.venv/bin/python validate-sft-gate
ACCEPT_KUSTO_EULA=Y make PYTHON=.venv/bin/python test-integration
make PYTHON=.venv/bin/python \
  GEMMA4_12B_SFT_RUN_ID=issue-013-12b-sft-gate-v2 \
  SFT_MAX_STEPS=10 smoke-sft-gemma4-12b
make PYTHON=.venv/bin/python \
  ADAPTER_VERIFY_RUN_ID=issue-013-12b-gate-v2-raw \
  ADAPTER=<adapter-path> verify-gemma4-12b-adapter
ACCEPT_KUSTO_EULA=Y make PYTHON=.venv/bin/python \
  GATE_RAW_OUTPUT=<raw-output-path> \
  SFT_GATE_RUN_ID=issue-013-12b-gate-v2-native verify-sft-gate
```

Expected observable outcomes:

- Offline checks require no model, Docker, Kusto, network, or credential.
- The one model generation remains raw-first and strict; a fence still fails.
- The native gate uses a disposable database, reports no performance timing,
  and cleans generated/private artifacts.
- A passing gate has valid JSON, KQL, execution, schema, causal audit, interval
  recall and precision `1.0`, no duplicate, correct normal behavior, and correct
  malicious preservation.
- A failing gate receives no behavioral credit and remains visible.

## Progress

- [x] 2026-07-17: Committed the Issue 013 foundation as `b28c2c3`.
- [x] 2026-07-17: Read the frozen research, evaluation, split, query-fixture,
  model-strategy, and prior ExecPlan requirements.
- [x] 2026-07-17: Inspected the existing 12B fenced output and froze this plan
  before any new model output.
- [x] 2026-07-17: Added the strict gate configuration and validated all
  committed identities offline with `make PYTHON=.venv/bin/python
  validate-sft-gate`; the command reported no model or Kusto contact.
- [x] 2026-07-17: Versioned the method-equal output instruction, froze the new
  projected SFT dataset hash, and retained strict rejection of fenced JSON.
- [x] 2026-07-17: Implemented the raw-first model-free native gate. The full
  unit suite passed with 389 collected tests, and all six marked Kusto
  integration tests passed, including the clean disposable native gate test.
- [x] 2026-07-17: Ran one deterministic ten-step 12B smoke, reloaded its exact
  adapter once, and retained the sole raw candidate before strict parsing. The
  candidate was valid unwrapped JSON; no retry, repair, parser change, or
  second candidate was used.
- [x] 2026-07-17: Ran the native gate once. The causal audit, interval target,
  intended case, normal case, malicious-preservation case, and cleanup all
  passed. D-028 and `configs/training/gemma4_12b_sft_frozen.toml` freeze the
  exact engineering checkpoint and evidence hashes.

## Discoveries and surprises

- The previous `10:00`–`10:02` verification window preceded the rate anomaly
  at `10:08`–`10:14`; an empty result could establish executability but could
  not establish behavior. The existing Issue 006 window `10:00`–`10:30` and
  all three private rate cases remove that ambiguity without creating a new
  oracle.
- The strict training targets were already unwrapped JSON. The observed fence
  is an output-conformance failure, not a target-data syntax error.
- The native gate can be exercised end to end with a deterministic mock
  provider while preserving the real Kusto ingestion, causal perturbation,
  hidden-label evaluation, and cleanup boundaries. This verified gate
  plumbing without consuming the sole post-amendment 12B candidate.

## Decision log

- 2026-07-17: D-027 records the post-observation output-protocol clarification,
  method equality, sole-candidate limit, and frozen development oracle.
- 2026-07-17: Reuse the D-022 train-family QD-02 case only as an engineering
  gate. Do not call it held-out validation or model effectiveness.
- 2026-07-17: Score behavior rather than exact canonical query text.

## Outcomes and retrospective

The post-amendment training command completed ten configured optimizer steps
once and produced adapter tree SHA-256
`ea84e6088566ef9d523520ac11f6565447a436710395d8b34a6ff958b69ab099`.
The adapter was reloaded once under the unchanged one-candidate, zero-retry,
zero-repair budget. The raw output file SHA-256 is
`bdd7e922376c978907a25a99fc141d2ac14c92955504d96b11322726963a29f6`;
the strict parser accepted its bare JSON object, and static verification
remained explicitly unexecuted until the separate native gate.

The generated query had SHA-256
`3e12d73ea9d092337688367e70471b0db7b2a117d8dcf794572552cd35a67ec2`.
The one native gate run passed with:

- query, execution, output-schema, causal-bound, and post-cutoff validity;
- interval precision `1.0`, interval recall `1.0`, one matched label, no
  duplicate alert, no false positive, and no missed label;
- correct intended-anomaly detection;
- correct non-alerting normal behavior;
- correct malicious-preservation detection;
- unchanged causal output after the post-cutoff perturbation and a changed
  retrospective control;
- no hidden-label model exposure, no final-test record use, and successful
  removal of generated visible/private run directories.

The machine-readable native evaluation SHA-256 is
`9f107dde0c2202ac1b78bffb2f5f3702497235978970f53fbbee8001d715cbbe` and
the gate-result SHA-256 is
`a77ea56bd99bb5c4ecf57df1650d2bcbd4ca639794fc0c82ea578162532be3ef`.
`gemma4-12b-sft-engineering-start-v1` freezes those identities with config
SHA-256
`6c48dc81afaef03e88ceb8090e50ae94dc106464dab945fee2db85d52a6e16f9`.
The local evidence validator passed without contacting a model or Kusto.

This result closes the Issue 013 engineering gates and provides one exact
starting checkpoint for Issue 014. It does not establish effectiveness or
generalization: training still used only three records from one scenario
family, and the gate reused that train family. Generated adapters, raw model
outputs, native gate records, Kusto state, and generated telemetry/labels stay
ignored and uncommitted.
