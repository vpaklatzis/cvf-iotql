# Engineering Plan

## 1. Target repository structure

```text
cvf-iotql/
├── AGENTS.md
├── PROJECT_BRIEF.md
├── PLANS.md
├── BACKLOG.md
├── DECISION_LOG.md
├── README.md
├── pyproject.toml
├── Makefile
├── docker-compose.yml
├── configs/
│   ├── backends/
│   ├── baselines/
│   ├── data/
│   ├── evaluation/
│   ├── feedback/
│   ├── models/
│   ├── scenarios/
│   └── training/
├── docs/
├── plans/
├── src/cvf_iotql/
│   ├── cli.py
│   ├── config.py
│   ├── domain/
│   │   ├── telemetry.py
│   │   ├── scenarios.py
│   │   ├── feedback.py
│   │   ├── queries.py
│   │   └── manifests.py
│   ├── generation/
│   │   ├── time_series.py
│   │   ├── operating_states.py
│   │   ├── anomaly_injection.py
│   │   └── missingness.py
│   ├── backends/
│   │   ├── base.py
│   │   └── kql/
│   │       ├── client.py
│   │       ├── schema.py
│   │       ├── execution.py
│   │       └── validation.py
│   ├── mutations/
│   │   ├── aggregation.py
│   │   ├── temporal.py
│   │   ├── missing_data.py
│   │   └── context.py
│   ├── feedback/
│   │   ├── catalog.py
│   │   ├── policy.py
│   │   ├── quality.py
│   │   ├── compiler.py
│   │   └── preferences.py
│   ├── baselines/
│   │   ├── config.py
│   │   ├── cases.py
│   │   ├── prompts.py
│   │   ├── retrieval.py
│   │   ├── evaluator.py
│   │   ├── artifacts.py
│   │   ├── runner.py
│   │   └── serialization.py
│   ├── retrieval/
│   │   ├── config.py
│   │   ├── models.py
│   │   ├── index.py
│   │   └── serialization.py
│   ├── models/
│   │   ├── provider.py
│   │   ├── parsing.py
│   │   └── adaptation.py
│   └── evaluation/
│       ├── validity.py
│       ├── point_metrics.py
│       ├── interval_metrics.py
│       ├── contextual_metrics.py
│       └── reporting.py
├── scripts/
│   ├── initialize_kusto.py
│   ├── generate_dataset.py
│   ├── ingest_dataset.py
│   ├── run_baseline.py
│   ├── train_adapter.py
│   └── evaluate.py
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── kusto/
│   └── fixtures/
├── data/
│   ├── README.md
│   ├── annotations/
│   ├── generated/
│   ├── labels/
│   └── schemas/
├── experiments/
│   ├── manifests/
│   ├── outputs/
│   └── README.md
└── reports/
    ├── figures/
    └── tables/
```

Generated data and experiment outputs should normally be ignored by Git, except for small synthetic fixtures and explicit release artifacts.

## 2. Architecture

```text
Scenario configuration
→ deterministic generator
→ query-visible telemetry + hidden labels
→ Kusto ingestion
→ candidate KQL execution at an explicit analysis cutoff
→ normalized prediction intervals
→ hidden-label evaluator
→ immutable result records
```

Model adaptation is a separate layer:

```text
Feedback episodes
→ feedback compiler
→ SFT/preference records
→ versioned adapter
→ candidate generation
→ same native evaluator
```

## 3. Core interfaces

### Backend interface

```python
class QueryBackend(Protocol):
    def initialize(self) -> None: ...
    def ingest(self, dataset: "DatasetArtifact") -> "IngestionResult": ...
    def execute(self, query: str, *, database: str) -> "QueryResult": ...
    def validate(self, query: str) -> "ValidationResult": ...
    def healthcheck(self) -> "HealthStatus": ...
```

The interface should expose semantic results, not SDK-specific objects.

### Scenario generator interface

```python
class ScenarioGenerator(Protocol):
    def generate(self, config: "ScenarioConfig", seed: int) -> "GeneratedScenario": ...
```

`GeneratedScenario` contains separate query-visible and hidden-label artifacts.

### Mutation interface

```python
class QueryMutation(Protocol):
    code: str
    def applicable(self, query: str, context: "EpisodeContext") -> bool: ...
    def apply(self, query: str, seed: int) -> "MutatedQuery": ...
```

Each mutation returns its diagnosis and expected behavioral effect.

### Evaluator interface

```python
class Evaluator(Protocol):
    def evaluate(
        self,
        prediction: "QueryResult",
        labels: "HiddenLabelSet",
        policy: "EvaluationPolicy",
    ) -> "EvaluationResult": ...
```

## 4. Kusto harness design

The local Kusto emulator should run as a Docker container on port 8080 and be used only for:

- Query correctness.
- Integration tests.
- Management-command tests.
- Local ingestion and schema validation.

The harness should provide:

- Explicit start and stop commands.
- Health check.
- Database creation or attachment.
- Table creation.
- File-based ingestion.
- Query execution with timeout.
- Causal replay checkpoints with explicit `analysis_start` and `analysis_end`.
- Clean-container test mode.
- Error normalization.

Do not rely on container state that is not represented in scripts or mounted test data.

## 5. Docker configuration expectations

A later `docker-compose.yml` should:

- Use `mcr.microsoft.com/azuredataexplorer/kustainer-linux:latest` or a deliberately pinned supported tag.
- Set `ACCEPT_EULA=Y` only after the user has accepted the license terms.
- Allocate at least the documented minimum memory and preferably 4 GB for development.
- Map host port 8080 to container port 8080.
- Mount a local `.kusto-data/` directory when persistence is required.
- Bind only to the local development interface where possible.
- Include a health-check script using the management endpoint.

See [`KUSTO_SETUP.md`](KUSTO_SETUP.md).

## 6. Data ingestion strategy

For the emulator, prefer reproducible local-file ingestion:

1. Generate CSV or JSONL files under a run-specific directory.
2. Mount that directory into `/kustodata` or another fixed path.
3. Create tables with committed KQL management scripts.
4. Ingest through supported local ingestion commands.
5. Record table row counts and content hashes.

Do not depend on IoT Hub, Event Hubs, or managed ingestion in emulator tests.

## 7. KQL validation

Use layered validation:

1. Output-envelope schema validation.
2. Static query policy checks.
3. Native execution in Kusto.
4. Result-schema validation.
5. Behavioral evaluation.

Static checks should reject or flag:

- Management commands in generated query fields.
- Access to hidden-label paths or tables.
- Missing time constraints where required.
- Unsupported external data sources.
- Obvious unbounded result expansion.
- Missing or ineffective causal time cutoff in primary evaluation mode.

Static checks are guardrails, not substitutes for execution.

## 8. Feedback coverage and compiler boundary

Feedback catalogs declare both represented and explicitly deferred mutation
codes. The current pilot scope is seven episodes across six oracle-supported
mutation families, with one QD-07 abstention; QD-08 is deferred to issue 022 by
the human-approved decision `adr-defer-qd-08-v1`. This is scoped coverage, not
the complete planned mutation taxonomy.

The canonical Issue 009 review candidate is schema v2. Every episode binds one
hashed active context and three hashed native-evidence cases. The QD-07
abstention uses a dedicated missing-or-stale-state context governed by
`operating-mode-freshness-pilot-v1`. Native evidence records both accepted and
defective execution results for active, non-applicable, and malicious
preservation roles; hidden labels are never ingested. Causal Kusto execution
uses half-open EventTime attribution together with
`IngestionTime <= analysis_end` as the availability cutoff.

Human acceptance is stored in a separate review-state snapshot as a structured
review of the complete candidate hash and every episode hash. It does not
convert `llm_draft` provenance into human authorship or overwrite the original
draft confidence. Two independent accepting analyst reviews are recorded in
the r2 state, satisfying the frozen policy without adjudication.

During Issue 010 compilation, every requested mutation code resolves
against the exact machine-valid catalog and quality report to either a
release-eligible episode or a structured deferral. An unresolved code fails
closed. A deferred code is reported as deferred and produces no feedback,
prompt, or training record.

The implemented typed compiler preserves semantic targets, source feedback,
public and opaque native-evidence bindings, active and missing context,
causal-time bounds, original draft provenance, independent review attestations,
and canonical query/mutation hashes. Prompt assembly omits hidden labels,
final-test outcomes, private evaluator results, and deferred content. It emits
strict SFT, preference, feedback-free transfer, and near-twin preservation
records plus a hash-bound manifest.

`pilot-scenario-family-split-v1` assigns device-rate, state-temperature, and
missingness source fixtures to train, validation, and test respectively. The
compiler audits seed, source-fixture, and scenario protected groups together
with exact/approximate model-visible duplicates. The current seven episodes
produce 27 non-duplicate records: the correction and abstention QD-07 seeds
have the same feedback-free malicious-preservation transfer payload, so one
copy is retained rather than disguised by provenance-only differences. No
model provider, optimizer, or training loop is part of Issue 010.

## 9. Scenario generation

The generator should combine:

- Deterministic state schedules.
- Baseline curves.
- Seasonal components.
- Trend components.
- Device-specific offsets.
- Controlled noise.
- Sampling jitter.
- Missingness and late-arrival models.
- Anomaly injections.

Generation must return:

```text
Telemetry artifact
Context artifact
Hidden-label artifact
Scenario metadata
Content hashes
```

## 10. Testing strategy

### Unit tests

- Domain-model validation.
- Seed reproducibility.
- Unit conversion.
- Interval arithmetic.
- Mutation transformations.
- Metric edge cases.
- Feedback compiler output.

### Integration tests

- Start clean emulator.
- Initialize database and tables.
- Generate small scenario.
- Ingest telemetry.
- Execute known-good query.
- Normalize results.
- Compare with hidden labels.

### Research-integrity tests

- Hidden-label columns absent from telemetry.
- Split groups do not overlap.
- RAG index excludes test feedback.
- Normalized query duplicates do not cross splits.
- Final-test labels are unavailable to candidate selection.

### Smoke tests

A single command should exercise the smallest end-to-end path:

```text
generate → ingest → execute → evaluate → write manifest
```

## 11. Configuration

All experiment-affecting values should be configuration-driven:

- Backend endpoint and database.
- Scenario parameters.
- Seeds.
- Time ranges.
- Bins and tolerance.
- Model identifier.
- Generation settings.
- Training settings.
- Evaluation policy.

Resolved configuration should be saved with every run.

## 12. Logging and artifacts

Log:

- High-level stage transitions.
- Query identifier and hash, not unrestricted sensitive content in production extensions.
- Backend error category.
- Row counts.
- Execution status.
- Artifact paths.

Do not log credentials or unrestricted private telemetry.

Every run should create:

```text
resolved-config.yaml
manifest.json
queries/
raw-results/
normalized-results/
metrics.json
logs/
```

## 13. Reproducibility

Record:

- Git commit.
- Dirty-tree state.
- Python and dependency lock versions.
- Container image digest where possible.
- Dataset and split hashes.
- Model and adapter identifiers.
- Seeds.
- Evaluator version.

## 14. Model-provider boundary

Model code must not be embedded in the evaluator. Issue 011 implements a
provider-neutral interface with `generate`, `count_tokens`, and `describe`.
Requests retain exact messages, response schema, seed, candidate/retry
ordinals, and decoding settings. Results retain raw and final response text,
optional thinking text, token counts, stop reason, candidate/retry/seed/decoding
identity, and optional invocation provenance. The provider has no KQL
validation or execution method.

Issue 011 derives one paired baseline case from each release-ready SFT seed
prompt. The adapter retains public episode, split, scenario, mutation, and
protected-group identities plus the compiler-approved model-visible prompt. It
deliberately discards chosen/rejected targets, opaque native evidence, and
private expected behavior.

Frozen and prompt-only run through the same interface and
`pilot-baseline-generation-v1` policy. Frozen omits current feedback;
prompt-only includes the exact reviewed `diagnosis`, `critique`, `apply_when`,
`do_not_apply_when`, and `desired_changes`. The policy fixes one candidate,
zero provider retries, zero syntax-repair attempts, deterministic non-sampling
decoding, 768 maximum output tokens, thinking disabled, and sole-candidate
no-rerank selection. D-023 records the generation-attempt and selection
amendment before any model output or final-test inspection.

The enforced order is provider return, atomic raw artifact write and hash
verification, strict first-pass JSON parsing/KQL extraction, then optional
candidate execution. Recorder failure stops before parsing or execution.
Malformed responses, provider errors, abstentions, and execution errors remain
distinct machine-readable states. Hidden-label evaluation stays downstream and
private.

Issue 012 adds `pilot-feedback-retrieval-v1`, a deterministic train-only public
feedback index, and provenance-aware RAG prompts. Index construction selects
only release-ready SFT records whose D-022 split is `train`; document schemas
reject non-train content. The scorer uses lowercase token-set Jaccard over the
public source task/context/query projection, excludes the current episode,
retains at most two positive matches, and breaks ties by episode ID. Retrieval
traces bind the policy/index/query hashes and selected episode IDs, ranks, and
scores. Retrieved prompts include prior source context/query and reviewed
feedback scope but omit current feedback, compiler targets, native evidence,
expected behavior, and hidden labels.

`run_baseline_suite` runs frozen, prompt-only, and RAG through one provider,
D-023 budget, raw recorder, and optional native evaluator. V2 raw artifacts
include retrieval and planned causal evaluator context before parsing or
execution. Strict final manifests retain source/split/model/generation/
retrieval/evaluator provenance and every attempt outcome. The native evaluator
uses explicit UTC half-open analysis bounds, forwards the fixed timeout,
normalizes backend errors, and does not expose result rows to inference.

Issue 016 composes that raw-first runner with a detached selection layer rather
than changing provider or native-execution semantics. D-043 and candidate v3
are preserved as historical engineering artifacts. D-044 adds a version-2
terminal-valid selector: executable queries and well-formed abstentions are
both terminal-valid, response form is neutral, and mixed valid sets resolve by
candidate number. Query complexity is considered only in query-only valid
sets. If all candidates fail, the operational selection and query are null,
behavioral credit is ineligible, and every candidate remains available in a
separate deterministic diagnostic order.

The primary selector never receives behavior evidence, native rows, accepted
queries, evaluator tolerances, correction/spillover scores, hidden labels, or
test evidence. A distinct development-only policy accepts complete
query-hash-bound scores from train or validation; it is explicitly ineligible
for scientific checkpoint selection, early stopping, hyperparameter selection,
and final-test candidate selection. Native Kusto integration records
correctness outcomes, not execution timings or performance comparisons.

The D-044 provider preflight uses the exact approved first feedback-conditioned
train prompt and base `google/gemma-4-12B-it` revision
`12ace6d648d72bd41519e140f1185f34d38c7e3d`. It records every raw response
before parsing, executes parsed queries once over a rate-family-only visible
fixture, reloads every artifact, and recomputes selection. The detached
attestation records model/tokenizer, chat-template, quantization, framework,
prompt, source, native-fixture, run, raw-output, and selection hashes. It is
engineering-only and supplies no behavioral claim.

The local `validate-baselines` command verifies both policy hashes, seven cases,
and the three-document train index without contacting a model. Unit tests use
deterministic provider/backend doubles. A concrete Gemma/provider adapter,
checkpoint preflight, actual model invocation, execution-backed behavioral
result, and parameter adaptation remain separate work.

## 15. Adaptation boundary

Training components consume compiled records and produce versioned adapters.
They must not have access to final-test hidden labels.

Issue 013 implements the first reversible path as completion-only Gemma 4
QLoRA. The development and primary targets are exact E4B and 12B instruction
checkpoint revisions. Model configuration rejects mutable revisions,
`-assistant` speculative-decoding targets, thinking-enabled profiles,
tokenizer mutation, public publication, and trainable embedding/output-head or
non-language-model modules. The official processor and chat template are used
with `enable_thinking=false`; their identities and unchanged vocabulary size
are recorded.

The SFT dataset builder recompiles the Issue 010 records, verifies the
compiler/config/source hashes, and selects only `record_type=sft` records in
the D-022 `train` split. It creates canonical system/user/assistant
conversations from model-visible fields. Prompt, template-header, and padding
tokens receive labels of `-100`; a truncated example with no supervised
completion fails closed. Native evidence, expected hidden behavior, anomaly
interval IDs, and validation/test records are unavailable to tokenization.

Preflight performs no optimizer step. It loads NF4 double-quantized weights,
selects BF16 only when the CUDA runtime reports support, prepares k-bit
training, applies PEFT's Gemma 4 language-model defaults, and inspects every
trainable parameter. SFT writes only local adapter weights. Both successful
and failed runs receive immutable manifests binding the base/processor
revision, model and training configuration hashes, exact training dataset and
source records, template/vocabulary identity, framework/CUDA environment,
trainable names/counts, optimizer steps, adapter tree hash, and measured peak
allocated/reserved memory.

PEFT `0.19.1` does not register the 12B checkpoint's `gemma4_unified` root
type. D-026 permits only PEFT's exact installed Gemma 4 language-scoped q/v
expression for that allowlisted type. The resolved policy/expression and every
trainable name are recorded; registry drift, another model type, broad
unscoped suffixes, and any non-language-model target fail closed.

Adapter verification reloads the exact base/adapter pair, writes raw model
output before strict response parsing, and records parse, static KQL, and
optional native-execution dispositions separately. A smoke optimizer step or
loss is engineering evidence only; it is not a model-quality result. The
current three-record, one-family train partition is too small for substantive
SFT and must not be enlarged with validation or final-test records.

Issue 014 implements ordinary preference optimization from the exact frozen
Issue 013 SFT adapter. Three strict seed profiles select only train-split
`preference` records whose chosen and rejected KQL hashes match active native
evidence. The projection rejects preservation, transfer, validation, test,
duplicate, split-contaminated, or hidden-label-bearing inputs before framework
dataset creation. Model-visible rows contain only the reviewed public prompt
and plausible accepted/defective structured outputs.

The exact no-thinking processor renders prompts before TRL receives them. An
independent token audit requires the rendered prompt to be a complete prefix
of both prompt-plus-completion sequences, requires positive completions, and
forbids truncation. Run-local Arrow materialization gives reference
precomputation a stable cache. The fixed `ref` adapter receives exact detached
storage copies of the initial train adapter before any reference forward pass;
names, shapes, dtypes, bytes, hashes, and frozen status are inspected. Finite
record-bound reference log probabilities are persisted, strictly reloaded,
reattached for training, and bound into the immutable run manifest.

Successful and failed DPO runs record exact source/configuration/checkpoint
hashes, pair counts and types, token audit, fixed-reference identity,
reference-value artifact, trainable inspection, diagnostics, optimizer steps,
measured CUDA memory, and adapter tree hash. Raw reload output is stored before
the unchanged strict parser and static KQL validation. D-032 closes the bounded
one-step mechanics gate with zero preservation records and one statically valid
but unexecuted reload candidate. It records no behavioral or performance
result; the current three-pair, one-family train partition is not a substantive
experiment.

Issue 015 implements contextual preference plus preservation from the same
frozen Issue 013 SFT adapter. Three seed-specific profiles bind the
corresponding ordinary profile and use distinct method/seed output roots. The
enabled projection selects nine train-only rows: equal triplets of applicable
correction, feedback-free malicious preservation, and non-applicable near-twin
preservation. It validates role-specific native evidence and chosen/rejected
orientation outside framework rows. In particular, the non-applicable pair
prefers the original query and rejects importing the active correction.

Context, prompt, source, protected-group, split, evidence, and hidden-label
audits fail closed. With `contextual_enabled=false`, resolution delegates to
the ordinary Issue 014 builder and reproduces its exact records and semantic
hash. Contextual training reuses the same rendering, token, Arrow,
fixed-reference, reference-round-trip, and adapter-save mechanics. Its
manifest additionally records the exact Python source-tree hash, contextual
objective and weights, ordinary binding, and counts by record type, pair type,
context role, scenario, and mutation.

D-034 closes one seed-14001, one-step engineering smoke: all nine references
round-tripped, the fixed reference stayed unchanged, no sequence truncated,
and a reversible adapter was saved. One non-applicable raw-first candidate
reloaded through the common provider and was statically valid; it was not
natively executed or behaviorally scored. This is mechanics evidence over one
scenario family, not a full three-seed effectiveness result.

Post-audit remediation 015R (D-035) preserves that run byte-for-byte but
classifies it, and all earlier Issue 013–015 adapters, as historical-only and
warm-start-ineligible. Corrected model input is compiled offline into separate
train, validation, and test artifacts. Runtime training receives one explicit
train artifact and does not load the approved catalog, validation/test
artifacts, or native-evidence report. The train artifact binds a seven-record
operational-feedback projection and a separate evaluator contract; only the
projection's diagnosis, operational critique, applicability, preservation
conditions, and desired changes can enter model text.

Schema and semantic lint remove benchmark terms and protected identifiers,
including evaluator case/evidence/fixture IDs, mutation codes, hashes, policy
IDs, exact tolerances, and split labels. Native hashes and role bindings remain
outside framework rows. Corrected SFT, ordinary DPO, contextual DPO, and RAG
builders consume only train-scoped records. Retrieval traces retain episode IDs
and scores for audit, but those values are no longer rendered into the prompt.
Future training manifests fail closed unless launched from a clean commit and
record the Git tree, Python source hash, dirty flag, explicit train custody, and
negative validation/test/runtime-evidence access attestations.

D-036 through D-038 complete the bounded 015R engineering rerun. The corrected
SFT bootstrap and contextual stage each completed one optimizer step under new
clean-source run IDs. The remediation-only frozen checkpoint explicitly records
that it has no behavioral gate, no scientific eligibility, and no general
warm-start eligibility. One raw-first contextual candidate parsed and executed
against 288 query-visible rows from the synthetic train family; hidden labels
were neither written nor ingested. Execution validity did not imply contextual
correctness: the candidate changed the time bin in a non-applicable hourly
batch-reporting near twin and receives no preservation or behavioral credit.
No full seed matrix or final-test evaluation was run.

015G closes the remaining pre-experiment engineering mechanics without
authorizing science. Its query-visible-only Kusto fixture writes and ingests
one deterministic telemetry CSV, verifies the exact table count, creates no
hidden-label artifact, and detaches the disposable database. The corrected
ordinary-DPO branch completed one optimizer step from the same corrected SFT
source, preserved its fixed reference, saved/reloaded, recorded one raw output
before parsing, and executed the parsed candidate once under the frozen
one-candidate, zero-retry, zero-repair, 768-token budget.

Preference diagnostics preserve both passes and failures. The QD-02 one-step,
one-pair-overfit, and all-nine-row-overfit records moved their measured margins
in the intended direction and reproduced them after reload. A strict six-row
contextual one-step diagnostic moved one QD-01 preservation margin in the wrong
direction and therefore failed; no tolerance or expected output was changed.

The train-family preservation matrix runs six public non-applicable cases over
four engineering checkpoints with the same generation budget and native
evaluator. It retained 24 raw outputs and awarded zero exact-preservation credit
to all 24. Execution validity is not preservation credit. The matrix is
engineering-only, inspected, and barred from scientific comparison, warm-start
use, checkpoint selection, and paper claims. The full artifact/hash inventory
is `experiments/attestations/issue-015-pre-experiment-gates-v1.json`.

The scientific protocol candidate and operational-projection review packet are
committed and hash-bound. Training launch remains blocked on a versioned human
approval of the exact packet, and the protected final-test artifact remains
unopened.

015H (D-041) preserves that packet as a rejected historical candidate and
introduces a schema-v2 train-only prompt compiler. Each record carries an
evaluator-only `feedback_conditioned` or `feedback_free_transfer` contract.
The renderer never receives that contract, a scenario family, pair/context
role, mutation, fixture, evidence, split, or accepted-query identifier. It
receives a neutral `operational_task`, observable constraints, the KQL task,
and causal-time contract. Conditioned rows additionally receive the exact
hash-bound operational projection; transfer rows fail if any analyst-feedback
field is present.

The successor is derived only from the explicit v1 train artifact and unchanged
projection. It does not rebuild or open validation/test artifacts. Dataset-level
lint rejects identical canonical prompts with incompatible chosen/rejected
targets. A separate coverage builder resolves public approved episodes through
the canonical query-fixture catalog and frozen compiler split config, proving
QD-01/QD-02/QD-10 remain in train, QD-07/QD-09 in validation, and QD-05 in test.
The separate projection review and prompt-rendering review are approved through
the detached D-042 sidecars, closing 015H without changing either reviewed
candidate. Issue 016 first produced historical candidate v3, then D-044
corrected its abstention and all-failure semantics in candidate v4. Candidate
v4 freezes the common four-candidate label-blind inference policy and remains
an immutable unapproved source candidate. It is superseded for future review
by candidate v5; generating that candidate authorized no new adapter,
scientific training, validation selection, or final-test access.

Candidate v5 is the narrow protocol-completeness successor. It does not alter
the selector, generation budget, model stack, grouped split, training methods,
metrics, checkpoint selection, or final-test ceremony. Additive typed modules
derive candidate counts, duplicate groups, request identities, and complete
all-failure null summaries from immutable run/selection/raw records. A separate
selector-use policy rejects every behavior-aware scientific/final-test use,
seed selection or suppression, and final-test repair/replacement/substitution.
The v2 preflight-statistics attestation is rematerialized from preserved
artifacts; no Gemma replay, training, validation selection, or protected split
read occurs.

D-046 subsequently approves the exact candidate v5 through a detached sidecar
without changing any reviewed artifact. The additive approval validator binds
the v5 candidate, v4-to-v5 diff, review request, successor statistics, reviewer
identity and timestamp, plus the clean source commit/tree containing those
files. Content validation alone leaves training unauthorized; the scientific
training gate opens only when the sidecar is committed unchanged at `HEAD` and
the worktree is clean. The validator reads no protected split. Final-test
access and performance claims remain false and the separate two-person opening
ceremony is unchanged. The validator is invoked directly as
`python scripts/validate_issue_016_preregistration_approval.py`; the v5-bound
`Makefile` remains byte-identical.

## 16. SPL replication architecture

After KQL completion:

- Add `backends/spl/` implementing the same high-level interface.
- Reuse the scenario oracle and hidden labels.
- Write native SPL queries and mutations.
- Do not translate every KQL query mechanically.
- Record which feedback principle is backend-neutral versus KQL-specific.

## 17. Expected Make targets

```make
format-check
lint
typecheck
test
test-integration
validate-data
validate-feedback
compile-feedback
validate-baselines
validate-sft-configs
validate-dpo-configs
validate-contextual-dpo-configs
build-issue-016-preregistration
check-issue-016-preregistration
validate-issue-016-preregistration
build-issue-016-preflight-statistics
check-issue-016-preflight-statistics
validate-issue-016-preflight-statistics
preflight-gemma4-e4b
preflight-gemma4-12b
smoke-sft-gemma4-e4b
smoke-sft-gemma4-12b
smoke-dpo-gemma4-12b
smoke-contextual-dpo-gemma4-12b
verify-gemma4-adapter
verify-dpo-adapter
verify-contextual-dpo-adapter
kusto-up
kusto-down
smoke-kusto
generate-pilot
evaluate-pilot
reproduce-pilot
```

Targets must fail loudly and return nonzero status on failure.

## 18. CI sequence

Recommended CI stages:

1. Formatting and linting.
2. Type checking.
3. Unit tests.
4. Data-schema and leakage checks.
5. Optional x86_64 Kusto integration job.
6. Artifact manifest validation.

Do not require model API credentials for default pull-request checks.
