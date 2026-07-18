# Gemma 4 Model Strategy for CVF-IoTQL

**Document version:** 1.0  
**Prepared:** 2026-07-16  
**Applies to:** Backlog issues 011–017  
**Primary local hardware:** NVIDIA RTX 5090 with 32 GB VRAM  
**Status:** Issues 013–014 engineering gates implemented; full research training remains unrun

## 1. Decision summary

CVF-IoTQL will use **Gemma 4 as its primary model family** for the first complete model-training study.

The planned model roles are:

| Model | Role | Parameter updates |
|---|---|---:|
| `google/gemma-4-E4B-it` | Development, smoke tests, and smaller-capacity ablation | Yes, QLoRA |
| `google/gemma-4-12B-it` | **Primary experimental model** | Yes, QLoRA SFT and preference training |
| `google/gemma-4-26B-A4B-it` | Preferred frozen larger-model comparator | No initially |
| `google/gemma-4-31B-it` | Optional frozen dense comparator | No initially |
| One 8–12B non-Gemma instruction model | Cross-family replication of the winning method | Later, once only |

The project should not rent a larger GPU merely to begin model development. The RTX 5090 should first be used to complete:

1. Frozen-model and prompt-only baselines.
2. E4B smoke training.
3. 12B QLoRA SFT.
4. A short-context 12B DPO smoke run.
5. Contextual-preference data and evaluation validation.

A rental is justified only after measured local constraints show that a scientifically necessary run cannot be completed reliably or within the project’s practical experiment budget.

## 2. Critical checkpoint-name warning

Use the full target checkpoints:

```text
google/gemma-4-E4B-it
google/gemma-4-12B-it
google/gemma-4-26B-A4B-it
google/gemma-4-31B-it
```

Do **not** use names ending in `-assistant` as the primary trainable or evaluable model.

For Gemma 4, checkpoints such as:

```text
google/gemma-4-12B-it-assistant
```

are lightweight Multi-Token Prediction drafters used for speculative decoding. They propose tokens for the corresponding full target model to verify. They are not replacements for the target model and are not the model this project intends to adapt.

Codex must add a configuration guard that rejects a primary `model_id` ending in `-assistant` unless a future issue explicitly enables speculative decoding.

## 3. Why Gemma 4 is the primary family

The model-family choice is based on the combination of:

- Prior successful fine-tuning experience with Gemma.
- A local 32 GB GPU suitable for parameter-efficient training.
- Official Gemma QLoRA guidance using a text-to-SQL task, which is operationally close to KQL generation and repair.
- Instruction-tuned checkpoints with system-role support.
- Configurable thinking behavior.
- Coding and agent-oriented capabilities.
- Multiple model sizes that support within-family capacity comparisons.

The scientific contribution is not tied to Gemma. The contribution remains contextual verbal-feedback learning with executable KQL verification. Gemma is the implementation vehicle for the primary study.

## 4. Model facts relevant to the project

Google currently documents five Gemma 4 sizes: E2B, E4B, 12B, 26B A4B, and 31B. E4B has 4.5B effective parameters and approximately 8B parameters including embeddings. The 12B unified model has approximately 11.95B parameters. The 26B A4B model is a mixture-of-experts model that activates roughly 4B parameters per token but still requires all experts to be loaded. The model family uses a large 262K-token vocabulary.

Official approximate **inference loading** estimates are:

| Model | BF16 | SFP8 | Q4_0 |
|---|---:|---:|---:|
| E4B | 17.9 GB | 8.9 GB | 4.5 GB |
| 12B | 26.7 GB | 13.4 GB | 6.7 GB |
| 26B A4B | 57.7 GB | 28.8 GB | 14.4 GB |
| 31B | 69.9 GB | 34.9 GB | 17.5 GB |

These are not training-memory guarantees. Training memory also depends on:

- Quantization implementation.
- Trainable adapter count.
- Optimizer state.
- Sequence length.
- Activations.
- Chosen/rejected DPO processing.
- Evaluation batch size.
- Attention implementation.
- Processor and multimodal-model implementation details.
- Framework and CUDA versions.

No issue may claim that a configuration fits the RTX 5090 solely because the Q4 inference estimate is below 32 GB. Every training profile must be verified by an actual forward-and-backward smoke test and recorded peak-memory measurements.

## 5. Primary research model

### 5.1 Model ID

```text
google/gemma-4-12B-it
```

### 5.2 Intended role

Run the complete main comparison on this checkpoint:

1. Frozen zero-shot.
2. Prompt-only current verbal feedback.
3. RAG over prior feedback.
4. Corrected-query SFT.
5. SFT plus ordinary DPO.
6. SFT plus contextual DPO.
7. SFT plus contextual DPO and preservation examples.
8. Best contextual method plus Kusto candidate execution and reranking.

All parameter-updating preference branches must start from the same frozen SFT adapter revision.

### 5.3 Why 12B rather than E4B alone

The task requires more than KQL syntax completion. It requires simultaneous reasoning over:

- Telemetry schema.
- Defective query behavior.
- Event time and ingestion time.
- Per-device and fleet aggregation.
- Time bins and windows.
- Missingness and interpolation.
- Operating modes.
- Analyst critiques.
- Applicability constraints.
- Non-applicability constraints.
- Security-preservation cases.
- Structured output requirements.

E4B may be valuable and efficient, but it may hit a capability floor on the hardest counterfactual cases. The 12B model is therefore the main scientific model, subject to the preflight gates below.

## 6. Development and ablation model

### 6.1 Model ID

```text
google/gemma-4-E4B-it
```

### 6.2 Intended role

Use E4B to validate the mechanics before spending substantial time on 12B:

- Model loading.
- Official chat-template application.
- Text-only prompt construction.
- Thinking-mode control.
- Completion-only SFT masking.
- QLoRA adapter creation.
- Checkpoint saving and reloading.
- Preference-record tokenization.
- DPO reference-log-probability handling.
- KQL extraction.
- Structured-output parsing.
- Experiment manifests.
- Resume-from-checkpoint behavior.
- Multi-seed automation.

E4B should also remain in the final experiment as a smaller-capacity ablation. At minimum, evaluate:

```text
frozen
prompt-only
SFT
best contextual preference method
```

## 7. Larger frozen comparator

Use one larger Gemma checkpoint as a frozen upper-bound comparison. Prefer:

```text
google/gemma-4-26B-A4B-it
```

Evaluate it with:

- Frozen zero-shot.
- Prompt-only feedback.
- Feedback RAG.
- One execution-feedback repair loop.
- Fixed best-of-N candidate generation and Kusto reranking.

Do not train the 26B A4B model in the first study. Although only a subset of experts is active per token, all expert weights must be loaded. Its PEFT and DPO memory behavior must not be inferred from the active-parameter count.

The 31B dense checkpoint may replace or supplement 26B A4B only when a frozen development bake-off shows a material KQL advantage that justifies the additional cost.

The larger-model comparison answers:

> Does contextual adaptation of Gemma 4 12B outperform simply using a larger frozen Gemma model with prompting, retrieval, and execution feedback?

## 8. Research controls

Model adaptation is not assumed to be superior. The project must preserve strong non-training controls:

- Same-model frozen baseline.
- Same-model prompt-only baseline.
- Same-model RAG baseline.
- Larger frozen model.
- Execution-feedback repair.
- Candidate reranking.

The core claim must not be reduced to:

```text
fine-tuned model > untuned model
```

The intended comparison is:

```text
contextually trained Gemma 4 12B
vs.
prompt/RAG Gemma 4 12B
vs.
frozen larger Gemma 4
```

measured on both Correction Gain and Spillover Harm.

## 9. Model-selection bake-off before training

Before issue 013 begins full SFT, run a frozen bake-off on a development-only set.

### 9.1 Candidate models

Required:

```text
google/gemma-4-E4B-it
google/gemma-4-12B-it
```

Recommended frozen comparator:

```text
google/gemma-4-26B-A4B-it
```

### 9.2 Development set

Use approximately 96–150 feedback episodes or query tasks covering:

- Every pilot scenario family.
- Every implemented defect family.
- Applicable cases.
- Non-applicable near twins.
- Missing-context cases.
- Ambiguous cases.
- No records from the final held-out scenario families.

### 9.3 Metrics

Record at minimum:

- Response-envelope parse success.
- KQL extraction success.
- KQL parse success.
- KQL execution success.
- Immediate Correction Success.
- Non-applicable preservation.
- Interval recall.
- False alerts per device-day.
- Detection delay.
- First-attempt success.
- One-repair-loop success.
- Input tokens.
- Output tokens.
- Peak allocated VRAM.
- Peak reserved VRAM.
- Generation latency.

Do not select the main checkpoint using the final test set.

### 9.4 Keep-or-fallback decision

Keep 12B as the primary model when:

1. It loads and runs reproducibly in the pinned environment.
2. It does not exhibit severe structured-output or execution failure.
3. It is not at an obvious capability floor.
4. It is not at a ceiling that makes the adaptation effect impossible to measure.
5. QLoRA SFT can complete a local smoke run.
6. Adapter reload produces the same fixed-prompt output under deterministic decoding.

Use E4B as the primary model only when the 12B toolchain remains unstable after a documented engineering investigation. A stable smaller-model experiment is preferable to an irreproducible larger-model experiment.

## 10. Text-only use of the unified checkpoint

Gemma 4 target checkpoints are multimodal. This project is text-only.

Codex must:

- Load the official target checkpoint and processor.
- Supply only text conversations.
- Avoid image, audio, and video fields in the training records.
- Use the official chat template.
- Confirm which model class is supported by the pinned Transformers revision.
- Avoid manually applying LoRA to every linear module across the entire multimodal architecture.
- Inspect and record all trainable parameter names.

Google’s current QLoRA example loads the target with `AutoModelForMultimodalLM` and `AutoProcessor`, and notes that PEFT’s Gemma 4 defaults scope LoRA to the language-model layers when `target_modules` is omitted. The implementation should begin with that official behavior, then assert that the actual trainable modules are language-model modules.

Do not hardcode module names copied from Gemma 3, Llama, Qwen, or an older PEFT release.

## 11. Tokenizer and vocabulary policy

Gemma 4 has a large vocabulary. Avoid unnecessary tokenizer changes.

Do not add custom special tokens for fields such as:

```text
<KQL>
<APPLY_WHEN>
<DO_NOT_APPLY_WHEN>
<EVIDENCE>
```

Use ordinary text headings and JSON keys instead.

The default policy is:

- No tokenizer resize.
- No added vocabulary tokens.
- No training of `embed_tokens` or `lm_head` solely for new tokens.
- Preserve official BOS, EOS, PAD, role, and thinking-token behavior.

Google’s example saves `lm_head` and `embed_tokens` because its demonstration trains special tokens. CVF-IoTQL should omit that behavior unless the tokenizer is intentionally changed and the change is separately justified, tested, and recorded.

Codex must add a test that fails when the tokenizer vocabulary size changes unexpectedly.

## 12. Thinking-mode policy

The primary benchmark uses:

```text
enable_thinking = false
```

The model should produce a concise, auditable response rather than unrestricted hidden or exposed reasoning traces.

Required response fields are:

- Diagnosis.
- Applicable conditions.
- Preservation conditions.
- Evidence references.
- Revised executable KQL.
- Abstention flag and reason.

Thinking-enabled inference may be tested later as a preregistered inference ablation. It must not be mixed into the primary condition.

The experiment manifest must record:

```yaml
thinking_enabled: false
```

or:

```yaml
thinking_enabled: true
thinking_budget_or_generation_policy: ...
```

## 13. Response format

Use a stable JSON envelope. A recommended shape is:

```json
{
  "diagnosis": [
    "The fleet-wide aggregation hides a device-specific anomaly."
  ],
  "apply_when": [
    "Assets operate independently and DeviceId is reliable."
  ],
  "preserve_when": [
    "The measurement is physically aggregated and has no valid device-level interpretation."
  ],
  "evidence_ids": [
    "execution-summary-0042"
  ],
  "revised_kql": "IoTTelemetry | ...",
  "abstain": false,
  "abstain_reason": null
}
```

Requirements:

- Keep explanations short.
- Do not train unrestricted chain-of-thought.
- Score the KQL separately from the explanation.
- Store the raw response before parsing.
- Report first-pass JSON parsing and KQL extraction separately.
- Do not silently retry until a valid envelope appears.

### 13.1 Issue 011 envelope scope

The initial provider-neutral baseline uses the already frozen
`cvf-iotql-model-output-v1` envelope from `docs/DATA_AND_SCHEMAS.md` and Issue
010: `revised_query`, `change_summary`, `applicability_rationale`, `abstain`,
and `abstain_reason`. Diagnosis and applicability/preservation conditions are
retained in the reviewed input feedback and run provenance for this version.
The richer envelope above remains a proposed later schema version; providers
and parsers must not silently accept both shapes under one schema ID.

## 14. Dataset formats

### 14.1 SFT records

Use conversational records compatible with the official processor:

```json
{
  "messages": [
    {
      "role": "system",
      "content": "You refine KQL for causal IoT security analytics. Return the required JSON envelope."
    },
    {
      "role": "user",
      "content": "<schema, context, defective query, evidence, and feedback>"
    },
    {
      "role": "assistant",
      "content": "<accepted JSON envelope containing revised KQL>"
    }
  ],
  "episode_id": "iot-temp-0042",
  "split": "train",
  "record_type": "corrected_query_sft"
}
```

Train on the assistant completion only. Prompt tokens must be masked from the loss unless a documented experiment tests otherwise.

### 14.2 DPO records

Use:

```json
{
  "prompt": [
    {"role": "system", "content": "..."},
    {"role": "user", "content": "..."}
  ],
  "chosen": [
    {"role": "assistant", "content": "<preferred JSON and KQL>"}
  ],
  "rejected": [
    {"role": "assistant", "content": "<plausible but behaviorally wrong JSON and KQL>"}
  ],
  "episode_id": "iot-temp-0042",
  "pair_type": "applicable_correction"
}
```

Required `pair_type` values include:

```text
applicable_correction
non_applicable_preservation
malicious_case_preservation
missing_context_abstention
schema_semantics
```

Chosen and rejected completions should be similar in length where practical. Do not let simple verbosity become a proxy for preference.

## 15. Local QLoRA SFT profile

The following is a **starting profile**, not a guaranteed optimal configuration.

```yaml
model:
  id: google/gemma-4-12B-it
  revision: <pin exact revision>
  trust_remote_code: false
  thinking_enabled: false

quantization:
  load_in_4bit: true
  bnb_4bit_quant_type: nf4
  bnb_4bit_use_double_quant: true
  bnb_4bit_compute_dtype: bfloat16_if_supported_else_float16
  bnb_4bit_quant_storage: same_as_compute_dtype

peft:
  method: lora
  task_type: CAUSAL_LM
  rank: 16
  alpha: 16
  dropout: 0.05
  bias: none
  target_modules: null
  add_special_tokens: false
  train_embeddings: false

training:
  max_length: 2048
  per_device_train_batch_size: 1
  per_device_eval_batch_size: 1
  gradient_accumulation_steps: 16
  gradient_checkpointing: true
  use_cache: false
  optimizer: adamw_torch_fused
  learning_rate_candidates:
    - 0.0001
    - 0.0002
  epochs_candidates:
    - 1
    - 2
    - 3
  max_grad_norm: 1.0
  bf16: auto
  fp16: auto
  completion_only_loss: true
  save_adapter_only: true
```

Implementation rules:

- Use `torch.cuda.is_bf16_supported()` rather than assuming the environment supports BF16.
- Call `prepare_model_for_kbit_training()` unless a pinned-framework limitation is documented.
- Do not enable both BF16 and FP16.
- Disable `use_cache` during training.
- Log trainable and total parameter counts.
- Record peak CUDA allocated and reserved memory.
- Do not push artifacts to a public Hub by default.
- Keep adapters separate during development.
- Merge only in a separate, explicitly tested export step.

### 15.1 E4B smoke profile

Use the same basic profile with:

```yaml
model.id: google/gemma-4-E4B-it
training.max_length: 1024
training.max_steps: 10
training.per_device_train_batch_size: 1
training.gradient_accumulation_steps: 1
```

The smoke dataset should contain enough examples to exercise:

- Normal correction.
- Non-applicable preservation.
- Abstention.
- KQL extraction.

It is not intended to produce a useful research adapter.

## 16. Local DPO profile

All DPO branches must begin from the same SFT adapter checkpoint.

Recommended starting profile:

```yaml
model:
  base_id: google/gemma-4-12B-it
  sft_adapter: <exact immutable adapter path or revision>
  thinking_enabled: false

preference:
  trainer: trl.DPOTrainer
  loss_type: sigmoid
  beta_candidates:
    - 0.05
    - 0.10
    - 0.20
  learning_rate: 0.00001
  max_length: 2048
  per_device_train_batch_size: 1
  per_device_eval_batch_size: 1
  gradient_accumulation_steps: 16
  gradient_checkpointing: true
  use_cache: false
  precompute_ref_log_probs: true
  padding_free: false
  activation_offloading: false
```

Notes:

- TRL documents approximately `1e-5` as a typical adapter-training DPO learning rate. Treat it as a starting point and tune only on development data.
- TRL’s default DPO `beta` is 0.1.
- `precompute_ref_log_probs=true` reduces training memory because the reference model need not remain resident during training.
- `padding_free=true` may reduce memory but currently requires a verified FlashAttention 2 or 3 path. Keep it disabled until an integration test confirms correctness.
- `activation_offloading=true` is an OOM fallback, not the first default.
- Do not combine incompatible TRL options without a test. For example, current TRL documentation lists restrictions around `precompute_ref_log_probs`, Liger kernels, and synchronized reference models.

## 17. Contextual preference branches

Create three controlled branches from one SFT checkpoint.

### Branch A: ordinary DPO

Contains:

- Accepted corrected query versus original defective query.
- Accepted corrected query versus a syntactically valid but behaviorally unchanged query.

Excludes explicit non-applicable and preservation pairs.

### Branch B: contextual DPO

Adds:

- Applicable cases.
- Non-applicable near twins.
- Context-specific threshold and window constraints.
- Correct abstention when required context is missing.

### Branch C: contextual DPO plus preservation

Adds explicit pairs where the chosen response preserves existing correct behavior and the rejected response imports an earlier correction into the wrong context.

All branches must use:

- The same base model revision.
- The same SFT adapter revision.
- The same training/validation split.
- The same candidate budget.
- Comparable token budgets.
- At least three training seeds for final reporting.

## 18. OOM and instability escalation ladder

Codex must follow this order before recommending rented hardware.

### Step 1: measure rather than guess

Capture:

- GPU model.
- Driver and CUDA runtime.
- PyTorch version.
- Compute dtype.
- Model revision.
- Quantization settings.
- Sequence lengths.
- Adapter rank.
- Trainable parameter count.
- Peak allocated VRAM.
- Peak reserved VRAM.
- CPU RAM.
- Time per training step.

### Step 2: reduce avoidable memory

In order:

1. Ensure batch size is one.
2. Enable gradient checkpointing.
3. Disable `use_cache`.
4. Reduce maximum sequence length from 2048 to 1536, then 1024.
5. Keep completions concise.
6. Evaluate in a separate process rather than concurrently with training.
7. Precompute DPO reference log probabilities.
8. Reduce LoRA rank from 16 to 8 only if needed.
9. Enable activation offloading only if the speed cost is acceptable.
10. Verify a compatible memory-efficient attention implementation.

### Step 3: distinguish memory failure from software failure

Do not classify these as simple OOM cases without diagnosis:

- Unsupported model class.
- Quantization kernel incompatibility.
- Processor/chat-template mismatch.
- NaN loss.
- Adapter applied to the wrong modules.
- Incorrect gradient dtypes.
- Broken checkpoint resume.
- DPO truncation removing the KQL completion.

### Step 4: rent only after the configuration is frozen locally

Do not use rented GPU time to debug data formatting, model loading, tokenizer behavior, or experiment-manifest logic.

## 19. When to rent a larger GPU

### A larger GPU is not initially required for

- E4B QLoRA.
- 12B frozen evaluation.
- 12B QLoRA SFT smoke tests.
- Short-context 12B DPO smoke tests.
- Quantized frozen evaluation of 26B A4B or 31B, subject to actual runtime checks.
- Dataset, feedback compiler, and evaluator development.

### Rent 48 GB-class hardware when

- The required 12B DPO context does not fit after the documented local memory ladder.
- CPU offloading makes the run impractically slow.
- Three-seed final experiments need more throughput.
- Higher-precision final inference is scientifically useful.

### Rent 80 GB-class hardware when

- PEFT training of 26B A4B or 31B is explicitly added to the research design.
- Longer preference sequences are demonstrably necessary.
- Online policy optimization with repeated rollouts is added.
- A less aggressively quantized confirmatory run is required.

A rental request must include:

```text
exact blocked experiment
local profile and failure evidence
peak memory before failure
changes already attempted
scientific reason the blocked run is necessary
estimated run matrix
artifact and checkpoint plan
```

## 20. Framework and dependency policy

At the time this document was prepared, Google’s official Gemma QLoRA guide specified:

```text
transformers >= 5.10.1
peft >= 0.19.0
trl
bitsandbytes
accelerate
datasets
evaluate
protobuf
sentencepiece
```

These are moving dependencies. Codex must not leave them unbounded in the final environment.

Required workflow:

1. Create a dedicated model-training dependency group.
2. Test the smallest E4B smoke run.
3. Record the exact working versions.
4. Lock them.
5. Record the CUDA and PyTorch build.
6. Record the container digest when containers are used.
7. Re-run smoke training from a clean environment.

Do not automatically upgrade the training stack during a multi-seed experiment.

## 21. Repository additions

When issues 011–015 begin, add or adapt the following structure:

```text
configs/
├── models/
│   ├── gemma4_e4b_smoke.yaml
│   ├── gemma4_12b_primary.yaml
│   └── gemma4_26b_frozen.yaml
├── training/
│   ├── gemma4_12b_sft.yaml
│   ├── gemma4_12b_dpo.yaml
│   └── gemma4_12b_contextual_dpo.yaml
└── inference/
    ├── gemma4_primary.yaml
    └── gemma4_thinking_ablation.yaml

src/cvf_iotql/models/
├── base.py
├── gemma4.py
├── formatting.py
├── structured_output.py
└── memory.py

src/cvf_iotql/training/
├── datasets.py
├── sft.py
├── dpo.py
├── adapters.py
└── manifests.py

scripts/
├── model_preflight.py
├── run_frozen_bakeoff.py
├── train_sft.py
├── train_dpo.py
└── verify_adapter.py

tests/
├── unit/
│   ├── test_gemma4_model_ids.py
│   ├── test_gemma4_formatting.py
│   ├── test_completion_masking.py
│   ├── test_preference_records.py
│   └── test_structured_output.py
└── integration/
    ├── test_gemma4_e4b_smoke.py
    └── test_gemma4_adapter_reload.py
```

Do not add all of this in one large change. Implement one backlog issue at a time.

## 22. Required model-provider behavior

The Gemma provider must expose a backend-neutral interface such as:

```python
class ModelProvider(Protocol):
    def generate(self, request: GenerationRequest) -> GenerationResult: ...
    def count_tokens(self, request: GenerationRequest) -> TokenCount: ...
    def describe(self) -> ModelDescriptor: ...
```

`GenerationResult` must retain:

- Raw response text.
- Parsed thinking text, if enabled.
- Parsed final answer.
- Extracted KQL.
- Input token count.
- Output token count.
- Stop reason.
- Seed and decoding configuration.
- Retry number.
- Candidate number.
- Latency.
- Peak inference memory when available.

The provider must not execute KQL. Query execution remains in the Kusto backend and evaluator layers.

## 23. Preflight commands

The implementation should expose commands equivalent to:

```bash
python -m cvf_iotql model preflight \
  --config configs/models/gemma4_e4b_smoke.yaml

python -m cvf_iotql model preflight \
  --config configs/models/gemma4_12b_primary.yaml

python -m cvf_iotql train sft \
  --config configs/training/gemma4_12b_sft.yaml \
  --max-steps 10

python -m cvf_iotql train dpo \
  --config configs/training/gemma4_12b_dpo_seed_14001.toml \
  --run-id <unique-run-id> \
  --max-steps 1

python -m cvf_iotql model verify-dpo-adapter \
  --config configs/training/gemma4_12b_dpo_seed_14001.toml \
  --adapter <path> \
  --run-id <unique-verification-id>
```

Suggested Make targets:

```text
make smoke-gemma4-e4b
make preflight-gemma4-12b
make smoke-sft-gemma4-12b
make validate-dpo-configs
make smoke-dpo-gemma4-12b
make verify-gemma4-adapter
make verify-dpo-adapter
```

## 24. Acceptance gates before full SFT

Issue 013 may begin a full SFT experiment only when:

- The exact model revision is pinned.
- The official chat template is hashed and recorded.
- Thinking is explicitly disabled for the primary condition.
- No `-assistant` checkpoint is used as the target.
- Tokenizer vocabulary size is unchanged.
- Trainable modules have been inspected and recorded.
- An E4B backward-pass smoke test succeeds.
- A 12B backward-pass smoke test succeeds.
- Completion masking is unit-tested.
- A saved adapter reloads successfully.
- Raw and parsed outputs are retained.
- The Kusto evaluator scores the reloaded model’s fixed development outputs.
- The final test set remains inaccessible to training and model selection.

Issue 013 implementation note (2026-07-17): D-028 freezes
`gemma4-12b-sft-engineering-start-v1` after one raw-first strict candidate and
the precommitted train-family native gate passed. The machine-readable binding
is `configs/training/gemma4_12b_sft_frozen.toml`. It labels the checkpoint as a
ten-step, three-record, one-family engineering smoke artifact; this gate does
not support an effectiveness, generalization, production, or performance
claim.

## 25. Acceptance gates before full DPO

Issue 014 may begin a full preference experiment only when:

- SFT adapter revision is frozen.
- Chosen/rejected records pass schema validation.
- Chosen and rejected completions are behaviorally validated.
- Pair types are recorded.
- Protected split boundaries are enforced.
- DPO truncation tests show that the KQL completion is retained.
- Reference log probabilities can be precomputed and reloaded.
- One 12B DPO optimizer step completes without NaN or OOM.
- Adapter reload and generation succeed after the smoke run.
- Ordinary DPO excludes preservation examples.

Issue 014 implementation note (2026-07-17): D-032 freezes the completed
v2 seed-14001 ordinary-DPO engineering gate. Three strict profiles bind the
same exact D-028 SFT checkpoint and differ only by seed and profile identity.
The smoke selected the three train-split `applicable_correction` pairs for
QD-01, QD-02, and QD-10, with zero preservation and transfer records. Chosen
and rejected query hashes were verified against active native execution
evidence outside model-visible text; validation, test, and hidden-label content
were unavailable to training.

The sole completed run performed one optimizer step, retained an unchanged
exact-storage fixed-reference tensor, persisted and reloaded all three finite
reference chosen/rejected log-probability pairs, and passed an exact
prompt-prefix/no-truncation audit under the frozen 2048-token limit. The saved
adapter reloaded for one raw-first candidate with zero retries and repairs; the
unchanged parser and static validator returned `static_valid_not_executed`.
The candidate was not sent to Kusto or scored against hidden labels.

Two earlier immutable zero-step attempts document a transient Arrow-cache
lifecycle failure and a byte-level reference-storage mismatch. Their fixes
were preregistered in D-030 and D-031 before any Issue 014 model output. The
completed run is a three-pair, one-family mechanics smoke, not a full ordinary
DPO experiment, comparative result, generalization claim, production claim,
or performance benchmark.

## 26. Acceptance gates before contextual DPO

Issue 015 may begin only when:

- Every feedback principle has applicable and non-applicable examples.
- Preservation pairs retain their source episode and provenance.
- A configuration flag can reduce contextual DPO to the ordinary DPO baseline.
- Pair counts by scenario, mutation, and context are reported.
- Near-twin leakage checks pass.
- The same SFT checkpoint initializes every preference branch.

Issue 015 implementation note (2026-07-18): D-033 froze three contextual
profiles, exact ordinary reduction, nine balanced train pairs, source/data/
rendering hashes, and one seed-14001 attempt before model output. Each train
source episode contributes one applicable correction, one feedback-free
malicious-preservation pair, and one non-applicable near twin. Native evidence
and hidden anomaly behavior validate orientation outside model-visible rows;
the non-applicable pair prefers the original query and rejects importing the
active correction.

D-034 closes the bounded mechanics gate. The sole one-step run started from
the same D-028 SFT adapter as Issue 014, retained an unchanged exact fixed
reference, persisted and reloaded nine finite reference records, passed the
2048-token no-truncation audit, and saved a reversible local adapter. Its sole
raw-first QD-02 non-applicable candidate reloaded through the common provider
with one candidate, zero retries, and zero repairs; strict parsing and static
KQL validation passed. The candidate was not sent to Kusto or scored against
hidden labels. These nine one-family pairs do not constitute the full
three-seed contextual experiment or evidence of Correction Gain, Spillover
Harm, preservation quality, generalization, or performance.

Research-integrity amendment (2026-07-18): D-035 reclassifies every completed
Issue 013–015 adapter as historical engineering evidence, with scientific-use
and corrected-experiment warm-start eligibility both false. The approved
feedback catalog remains immutable. A separate operational projection removes
evaluator-specific language from all seven episodes, while a separate contract
retains mutation, fixture, context, native-evidence, and expected-behavior
custody outside model text. Corrected SFT, ordinary DPO, contextual DPO,
preservation, and RAG inputs derive from one immutable train artifact; the
trainer cannot load validation, final test, or runtime native evidence.

The 015R engineering smoke must use the same pinned Gemma 4 12B base revision
and D-023 generation budget, but it starts through a new corrected train-only
SFT adapter rather than any historical adapter. It runs under new IDs from a
clean committed Git tree, attempts no full multi-seed study, opens no final-test
artifact, and cannot be reported as model-quality evidence.

D-036 through D-038 record that bounded smoke. The corrected SFT and contextual
stages each completed one optimizer step, saved reversible adapters, and bound
clean commit/tree/source identities plus explicit train custody. The ordinary
profile was retained only as the exact disabled-contextual baseline and was not
optimized. The sole 768-token-budget candidate parsed and executed through the
common provider/native evaluator, but it incorrectly applied a finer time bin
to a non-applicable hourly-reporting near twin. It receives no preservation or
behavioral credit. The new adapters remain engineering-only; prior Issue
013–015 adapters remain historical-only, and no adapter from this work is a
generally approved scientific warm start.

Prompt-contract amendment (2026-07-18): D-041 rejects the combined v1 review
packet, without changing its bytes or the operational projection, because raw
scenario-family values disclosed construction roles. The successor train input
renders neutral operational tasks. Six selected rows are
`feedback_conditioned` and carry the exact five-field operational projection;
three compiled-transfer rows are `feedback_free_transfer` and deliberately
carry no analyst feedback. The contract itself is evaluator-only. The official
Gemma processor-rendered framework SHA-256 is
`f50fd3dca07363316884cc9b0b315480c6d336e84a92b597368265d5b4a71d2a`.
This is an input identity, not a training or model-quality result. No Gemma
adapter was trained for the amendment, and all existing adapters remain
engineering-only.

## 27. Evaluation and reporting requirements

For each model condition, report:

### Generation reliability

- JSON parse rate.
- KQL extraction rate.
- Repetition or malformed-output rate.
- First-attempt success.
- Repair-attempt success.

### Query validity

- KQL parse success.
- KQL execution success.
- Output-schema validity.

### Security and anomaly behavior

- Correction Gain.
- Spillover Harm.
- Interval precision and recall.
- False alerts per device-day.
- Detection delay.
- Malicious-case preservation.
- Abstention accuracy.

### Compute

- Model revision.
- Quantization.
- Adapter rank.
- Sequence lengths.
- Trainable parameters.
- Peak training VRAM.
- Training tokens.
- Optimizer steps.
- Wall-clock training time.
- Inference latency.

Do not combine all results into one opaque score.

## 28. Failure cases to monitor

The Gemma-specific implementation review should check for:

- Accidental use of an MTP `-assistant` checkpoint.
- Chat-template mismatch.
- Thinking tokens appearing in the final JSON when thinking is disabled.
- Truncated KQL.
- Training loss applied to prompt tokens.
- Tokenizer resize without explicit approval.
- Embedding or output-head training caused by unnecessary special tokens.
- LoRA adapters attached to unintended multimodal modules.
- Adapter reload changing the processor or chat template.
- Silent retries hiding malformed first attempts.
- DPO preference pairs where chosen is simply longer or more verbose.
- DPO pairs with invalid rejected syntax when the intended test is contextual semantics.
- Training/test contamination through critique retrieval.
- Hidden labels entering the model prompt.

## 29. Recommended experiment sequence

```text
A. E4B frozen preflight
B. 12B frozen preflight
C. E4B 10-step QLoRA smoke
D. 12B 10-step QLoRA smoke
E. Frozen E4B/12B/26B development bake-off
F. 12B corrected-query SFT
G. 12B ordinary DPO smoke and full run
H. 12B contextual DPO smoke and full run
I. 12B contextual DPO + preservation
J. Three-seed final 12B study
K. E4B smaller-capacity ablation
L. Frozen 26B A4B upper-bound comparison
M. One cross-family replication of the winning method
```

Do not start with 26B or 31B training.

## 30. Copy-ready Codex prompt

Use this when the repository reaches the model/training phase.

```text
Goal

Implement the Gemma 4 model foundation for CVF-IoTQL, covering the frozen
provider, model preflight, E4B smoke QLoRA, and 12B smoke QLoRA. Do not run a
full research training experiment and do not implement contextual DPO yet.

Required reading

Read AGENTS.md, PROJECT_BRIEF.md, PLANS.md, BACKLOG.md,
docs/RESEARCH_PROTOCOL.md, docs/EVALUATION_PLAN.md,
docs/EXPERIMENT_MANIFEST_TEMPLATE.md, and
docs/GEMMA4_MODEL_STRATEGY.md in full. Create or update an ExecPlan before
editing implementation code.

Model decisions

- Development model: google/gemma-4-E4B-it
- Primary model: google/gemma-4-12B-it
- Do not use any model ID ending in -assistant as the target model. Those are
  speculative-decoding drafters.
- Primary inference uses enable_thinking=false.
- Use the official Gemma chat template and processor.
- Do not add custom vocabulary tokens.
- Do not resize the tokenizer.
- Do not train lm_head or embed_tokens unless a separately reviewed change
  intentionally modifies the tokenizer.

Requirements

1. Add typed model configuration and descriptor models.
2. Add model-ID validation that rejects -assistant target checkpoints.
3. Implement a Gemma 4 provider that preserves raw output, parsed output,
   token counts, stop reason, decoding configuration, and latency.
4. Implement official chat-template formatting with thinking disabled.
5. Implement the required JSON response-envelope parser and KQL extractor.
6. Add a preflight command that records model revision, processor revision,
   vocabulary size, trainable modules, dtype, quantization, and peak VRAM.
7. Add QLoRA loading using 4-bit NF4, double quantization, and BF16 when
   torch.cuda.is_bf16_supported() returns true.
8. Use PEFT's Gemma 4 language-model defaults initially; inspect and record
   every trainable parameter name rather than hardcoding another model
   family's module list.
9. Add completion-only SFT masking tests.
10. Add an E4B smoke run that performs at least one backward and optimizer
    step and saves an adapter.
11. Add a 12B smoke run with a small local dataset and a configurable maximum
    number of steps.
12. Add adapter reload verification on fixed development prompts.
13. Record peak allocated and reserved CUDA memory.
14. Keep all model artifacts local by default; do not push to a public Hub.
15. Do not use final-test records in any smoke run or model selection.
16. Do not implement full DPO in this issue, but define clean interfaces for
    the later preference trainer.

Starting local profile

- max_length: 2048 for 12B; 1024 for E4B smoke
- per_device_train_batch_size: 1
- gradient_accumulation_steps: 16 for 12B
- gradient_checkpointing: true
- use_cache: false
- LoRA rank: 16
- LoRA alpha: 16
- LoRA dropout: 0.05
- SFT learning-rate candidates: 1e-4 and 2e-4
- completion-only loss: true

Done when

- Model-ID validation tests pass.
- The official Gemma template is used and its hash is recorded.
- Thinking is disabled in the primary configuration.
- Tokenizer vocabulary size remains unchanged.
- The E4B smoke training succeeds and its adapter reloads.
- The 12B smoke configuration completes at least one optimizer step on the
  available GPU, or leaves a well-diagnosed, reproducible failure with peak
  memory evidence and the attempted mitigation steps.
- A reloaded adapter generates a parseable response envelope and executable
  KQL on a development fixture.
- Relevant formatting, linting, typing, unit tests, and smoke checks were
  actually run.
- The final report lists exact versions, revisions, commands, peak memory,
  artifacts, failures, and remaining risks.

Do not claim that a configuration fits based on inference-memory estimates.
Do not claim a research improvement from smoke-training outputs.
```

## 31. Official sources

Recheck these sources immediately before pinning the training environment:

1. Gemma 4 overview and inference-memory estimates  
   https://ai.google.dev/gemma/docs/core

2. Gemma 4 model card and architecture table  
   https://ai.google.dev/gemma/docs/core/model_card_4

3. Official Gemma QLoRA text-to-SQL guide  
   https://ai.google.dev/gemma/docs/core/huggingface_text_finetune_qlora

4. Gemma 4 thinking-mode guide  
   https://ai.google.dev/gemma/docs/capabilities/thinking

5. Gemma 4 Multi-Token Prediction and `-assistant` drafter explanation  
   https://ai.google.dev/gemma/docs/mtp/mtp

6. Hugging Face TRL DPO trainer documentation  
   https://huggingface.co/docs/trl/dpo_trainer

7. Primary 12B model page  
   https://huggingface.co/google/gemma-4-12B-it

## 32. Final project decision

Unless a preflight gate fails, CVF-IoTQL should proceed with:

```text
Gemma 4 E4B
    pipeline development and capacity ablation

Gemma 4 12B
    primary SFT, ordinary DPO, contextual DPO, and preservation study

Gemma 4 26B A4B
    frozen larger-model comparator

one non-Gemma 8–12B model
    replication of the winning method
```

The local RTX 5090 is the default training environment. Larger rented hardware is a later optimization or confirmatory resource, not an initial project dependency.
