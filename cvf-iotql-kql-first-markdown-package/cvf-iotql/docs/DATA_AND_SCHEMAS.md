# Data and Schema Specification

## 1. Design principles

The data model must support:

- Native KQL execution.
- Deterministic synthetic generation.
- Separate device event time and ingestion time.
- Explicit units and data quality.
- Hidden anomaly intervals.
- Contextual verbal feedback.
- Matched applicable and non-applicable cases.
- Reproducible experiment manifests.

The model should remain small enough for the pilot while avoiding irreversible assumptions.

## 2. Query-visible telemetry table

Use a long-format table called `IoTTelemetry`.

Suggested Kusto schema:

```kusto
.create table IoTTelemetry (
    EventTime: datetime,
    IngestionTime: datetime,
    DeviceId: string,
    AssetType: string,
    AssetRole: string,
    SiteId: string,
    ProductionLine: string,
    Metric: string,
    Value: real,
    Unit: string,
    OperatingMode: string,
    ControlSetpoint: real,
    MaintenanceWindowActive: bool,
    FirmwareVersion: string,
    NetworkZone: string,
    DataQuality: string,
    SequenceNumber: long,
    ScenarioId: string
)
```

### Field semantics

| Field | Meaning | Required rule |
|---|---|---|
| `EventTime` | Time observed at the device or trusted gateway | UTC; primary analytical time |
| `IngestionTime` | Time accepted by the analytics backend | UTC; never silently substituted for event time |
| `DeviceId` | Stable synthetic device identifier | No hidden label information |
| `AssetType` | Device family such as sterilizer or pump | Controlled vocabulary |
| `AssetRole` | Functional role | May differ from asset type |
| `SiteId` | Synthetic site identifier | Used for environment holdouts |
| `ProductionLine` | Optional line or process grouping | Empty string rather than null only if documented |
| `Metric` | Long-format metric name | Controlled vocabulary |
| `Value` | Numeric observation | Meaning determined by `Metric` and `Unit` |
| `Unit` | Explicit physical or count unit | Required for numeric physical metrics |
| `OperatingMode` | Current operating state | May be missing or stale in dedicated scenarios |
| `ControlSetpoint` | Relevant target value | Null when not applicable |
| `MaintenanceWindowActive` | Whether approved maintenance is active | Must not imply universal benignity |
| `FirmwareVersion` | Synthetic version | Used for context shifts |
| `NetworkZone` | Synthetic security zone | Controlled vocabulary |
| `DataQuality` | Good, missing-context, stale, duplicated, etc. | Never a hidden anomaly label |
| `SequenceNumber` | Device or stream sequence | Used for gaps and duplicates |
| `ScenarioId` | Scenario grouping identifier | Must not encode anomaly type or label |

## 3. Optional query-visible context table

For context that changes less frequently, use a separate `DeviceContext` table.

```kusto
.create table DeviceContext (
    DeviceId: string,
    EffectiveFrom: datetime,
    EffectiveTo: datetime,
    AssetType: string,
    AssetRole: string,
    SiteId: string,
    ProductionLine: string,
    ExpectedSampleIntervalSeconds: int,
    TimezoneName: string,
    Criticality: string,
    ApprovedMaintenancePolicyId: string,
    ContextVersion: string
)
```

Queries that join this table must respect effective-time validity. A timeless join to the newest row can create leakage or stale-context errors.

## 4. Hidden anomaly labels

Store labels outside the query-visible database or in an inaccessible evaluation namespace.

Suggested record:

```json
{
  "label_id": "label-000042",
  "scenario_id": "state-temp-0042",
  "device_id": "sterilizer-07",
  "anomaly_start": "2026-01-14T10:25:00Z",
  "anomaly_end": "2026-01-14T10:34:30Z",
  "anomaly_type": "heater_stuck_on_during_cooling",
  "severity": "high",
  "root_cause": "injected_control_manipulation",
  "expected_detection": true,
  "tolerance_before_seconds": 0,
  "tolerance_after_seconds": 60,
  "generator_version": "scenario-gen-0.1",
  "seed": 170042
}
```

### Label invariants

- Labels must never be copied into `IoTTelemetry`.
- `ScenarioId` must not reveal label state through naming conventions visible to the model.
- Query prompts must not contain anomaly start or end times except when the task explicitly provides execution evidence from a training split.
- Evaluation joins occur outside the generated query.
- Tolerances must be fixed before final evaluation.

## 5. Operating-state intervals

Store canonical state schedules used by the generator:

```json
{
  "device_id": "sterilizer-07",
  "state": "cooling",
  "start": "2026-01-14T10:20:00Z",
  "end": "2026-01-14T10:40:00Z",
  "source": "scenario_oracle",
  "visible_to_query": true
}
```

A scenario may intentionally make the state missing, delayed, or stale. The hidden oracle still retains the true state for evaluation.

## 6. Query-refinement episode

```json
{
  "episode_id": "episode-000042",
  "backend": "kql",
  "task": "refine_time_series_anomaly_query",
  "schema_profile": "adx_iot_telemetry_v1",
  "scenario_family": "state_dependent_temperature",
  "mutation_family": "missing_operating_state_context",
  "context": {
    "site_id": "plant-a",
    "asset_type": "sterilizer",
    "asset_role": "thermal_process_unit",
    "expected_sample_interval_seconds": 30,
    "available_operating_mode": true,
    "timezone": "UTC"
  },
  "analysis_start": "2026-01-14T00:00:00Z",
  "analysis_end": "2026-01-14T10:35:00Z",
  "query_before": "IoTTelemetry | ...",
  "execution_evidence": {
    "query_valid": true,
    "false_alert_interval_ids": ["normal-cycle-018"],
    "missed_anomaly_interval_ids": ["label-000042"],
    "false_alerts_per_device_day": 4.8,
    "median_detection_delay_seconds": null,
    "representative_result_ids": ["result-102", "result-201"]
  },
  "feedback": {
    "critique": "The query treats the normal sterilization phase as anomalous and combines devices...",
    "diagnosis": [
      "missing_operating_state_context",
      "wrong_grouping"
    ],
    "apply_when": [
      "asset type is sterilizer",
      "operating mode is present and fresh"
    ],
    "do_not_apply_when": [
      "temperature remains elevated during cooling",
      "operating mode is missing or stale",
      "the asset is refrigeration equipment"
    ],
    "desired_changes": [
      "partition by DeviceId",
      "condition the baseline on OperatingMode",
      "do not globally raise the temperature threshold",
      "preserve missing values rather than coercing them to zero"
    ],
    "analyst_confidence": 0.9
  },
  "query_after": "IoTTelemetry | ...",
  "expected_behavior": {
    "must_detect_label_ids": ["label-000042"],
    "must_not_alert_interval_ids": ["normal-cycle-018"],
    "may_abstain": false
  },
  "provenance": {
    "feedback_source": "human_reviewed",
    "annotator_id": "annotator-hash-12",
    "reviewer_id": "reviewer-hash-03",
    "policy_version": "feedback-policy-v1",
    "created_at": "2026-07-16T00:00:00Z"
  }
}
```

The JSON above is a logical research episode spanning both public annotation
input and private evaluator state; it is not the Issue 009 on-disk annotation
schema. In particular, `execution_evidence` and `expected_behavior` may contain
private interval IDs and must never be copied wholesale into model-visible
feedback.

Issue 009 materializes only the public annotation slice in the canonical
`data/annotations/pilot-feedback-review-candidate-v2.json`; the v1 drafts are
retained as immutable source provenance. The first human decision is appended
only in the candidate-derived
`data/annotations/pilot-feedback-review-state-v2-r1.json`. The independent
decision is appended in `pilot-feedback-review-state-v2-r2.json`; the candidate
and r1 snapshot remain unchanged. Public evidence references remain
limited to allowlisted mutation codes, canonical query fixture IDs, and public
context-case IDs. Query text is represented by versioned fixture IDs and
normalized hashes. Each v2 episode also stores a hashed active context and
three hashed references into the private native execution report for active,
non-applicable, and malicious-preservation behavior. The report holds result
IDs/hashes and evaluator behavior; those private outcomes are not copied into
model-visible feedback.

Hidden interval IDs, anomaly boundaries, raw device IDs, and final-test
outcomes remain in private evaluator artifacts under
`tests/fixtures/evaluation/` or generated `data/labels/`. Only `IoTTelemetry`
is ingested by the feedback evidence harness. The typed schema supports either
a corrected-query reference or an abstention target with missing context,
never both. The QD-07 abstention active context is
`case-state-missing-or-stale-abstention-v1` and its context hash incorporates
`operating-mode-freshness-pilot-v1`.

Analyst reviews are separate from episodes. They bind the complete candidate
hash and every episode hash while retaining the source `llm_draft` provenance,
draft confidence, and draft status. Human-approved confidence belongs to the
review attestation, not the source episode. The current review state has two
independent accepting analyst attestations at confidence `0.8`, satisfying the
frozen release policy for all seven episodes.

The catalog root also carries redundant, machine-validated scope metadata:

```json
{
  "coverage": {
    "implemented_mutation_codes": [
      "QD-01",
      "QD-02",
      "QD-05",
      "QD-07",
      "QD-09",
      "QD-10"
    ],
    "deferred_mutation_codes": [
      {
        "mutation_code": "QD-08",
        "reason": "No maintenance-aware behavioral oracle exists in the frozen pilot dataset.",
        "tracking_issue": "022",
        "decision_id": "adr-defer-qd-08-v1"
      }
    ],
    "episode_count": 7,
    "unique_mutation_family_count": 6,
    "abstention_episode_count": 1
  }
}
```

The loader rejects mismatches between these counts/codes and the episode
records. “Implemented” here means represented by an episode body; it does not
by itself imply human approval or release eligibility. The r2 review state
separately satisfies those gates. The Issue 010 compiler resolves each
requested mutation code to at least one release-eligible episode or to an
explicit deferral. Codes in neither category fail closed; deferred codes
produce no feedback, prompt, or training records.

The Issue 010 compiler preserves the episode's semantic target, public and
opaque native-evidence bindings, active or missing context, explicit
causal-time bounds, original draft provenance, human review attestations, and
canonical query/mutation hashes. Prompt construction excludes hidden labels,
final-test outcomes, private evaluator results, and deferred mutation content.

## 7. Model input envelope

A model prompt should contain only the information needed for the task:

```json
{
  "task": "refine_kql_query",
  "schema": "...",
  "operational_context": {
    "title": "...",
    "operational_task": "...",
    "observable_conditions": []
  },
  "query_parameters": {"analysis_start": "datetime", "analysis_end": "datetime"},
  "query_before": "...",
  "execution_summary": {},
  "analyst_feedback": {},
  "output_contract": {
    "revised_query": "string|null",
    "change_summary": ["string"],
    "applicability_rationale": "string",
    "abstain": "boolean",
    "abstain_reason": "string|null"
  }
}
```

Do not supply hidden labels, generator internals, or final-test expected results.

Schema-v2 operational train prompts never render `scenario_family`. They use a
neutral human-readable `operational_task`; source scenario, split, mutation,
fixture, evidence, context-role, and prompt-contract metadata remain outside the
model envelope. The evaluator-only prompt contract is one of:

- `feedback_conditioned`, which requires the exact source-bound `diagnosis`,
  `operational_critique`, `apply_when`, `do_not_apply_when`, and
  `desired_changes` object;
- `feedback_free_transfer`, which requires `analyst_feedback` and every
  constituent feedback field to be absent while retaining the operational task,
  observable constraints, query, schema, and causal-time contract.

The transfer omission is intentional experimental design, not incomplete
annotation. Rendering the originating feedback would change the condition from
feedback transfer to current-feedback conditioning.

## 8. Model output envelope

```json
{
  "revised_query": "let startTime = ...; IoTTelemetry | ...",
  "change_summary": [
    "Partitioned the time series by DeviceId",
    "Conditioned the baseline on current OperatingMode"
  ],
  "applicability_rationale": "The exception is limited to sterilizers with fresh state telemetry.",
  "abstain": false,
  "abstain_reason": null
}
```

The query is evaluated independently from the rationale.

Issue 011 freezes this exact five-field envelope as
`cvf-iotql-model-output-v1`. The parser accepts one JSON object only: no
Markdown fences, prose wrapper, missing/extra fields, type coercion, or syntax
repair. A non-abstaining response requires a non-empty query and a null
`abstain_reason`; an abstention requires a null query and non-empty reason.
The extracted KQL receives its own SHA-256 and remains separate from the
rationale.

### Baseline raw-output artifact

Every successful provider return is written before parsing or execution as a
schema-v1 `raw_model_output` artifact. The machine record contains:

- run, method, public case, source episode, split, and protected-group IDs;
- generation policy ID/version/hash;
- immutable provider/model/tokenizer descriptor and context limit;
- exact system/user messages, response-schema ID, seed, candidate/retry
  ordinals, and decoding settings;
- exact raw response, provider final-answer text, optional thinking text,
  token counts, stop reason, optional invocation provenance, and raw-response
  SHA-256.

The local recorder atomically writes canonical JSON, reloads it through the
strict schema, verifies the raw-response hash, and refuses inconsistent
overwrites. A recorder failure prevents parsing and execution.

### Baseline attempt and run record

Each attempt records one of `preflight_error`, `provider_error`, `parse_error`,
`abstained`, `parsed_not_executed`, `executed`, or `execution_error`. Parse and
execution failures retain the raw artifact reference; provider failures with
no response retain normalized error and retry disposition. Run records bind
the same source episode/split/protected groups to the complete fixed budget,
provider descriptor, and contiguous candidate/retry attempts. They do not
contain hidden labels, query result rows, or behavioral credit.

### Scientific candidate diagnostics

Candidate v5 adds schema-v1 descriptive custody diagnostics required in every
future scientific run and selection manifest. The first-class counters are:

- configured candidates and provider responses;
- unique raw responses;
- parsed candidates, parsed queries, and unique parsed queries;
- terminal-valid candidates, executable queries, and abstentions;
- invalid candidates;
- duplicate raw-response and duplicate-query groups.

The same block records candidate 1, first terminal-valid, and primary-selected
identities. Each candidate row binds candidate number, forwarded generation
seed, request ID, raw-response hash when available, query hash when available,
parse and output-schema disposition, static-validation disposition,
native-execution disposition, terminal kind, and terminal validity. One common
environment SHA-256 binds the pinned model/tokenizer/framework/source identity.

For an all-failed run, `selected_candidate_id`,
`selected_candidate_number`, `selected_terminal_kind`,
`selected_raw_response_sha256`, `selected_query`, and
`selected_query_sha256` are null and `behavioral_credit_eligible=false`.
Every candidate row and failure remains preserved, including deterministic
failed-candidate order and its highest-ranked diagnostic failure. A valid
abstention has a selected candidate and raw-response hash but no selected query
or query hash.

Diagnostics are downstream custody metadata. Their schema requires false
flags for hidden-label, expected-interval, native-row, accepted-query,
evaluator-tolerance, correction/spillover, precision/recall/false-alert, and
test-behavior inputs. The block is not model-visible and is not an input to the
primary selector.

The frozen prompt omits `analyst_feedback`; the prompt-only condition includes
the exact reviewed current-feedback object. All other case content and
generation controls are shared. Chosen/rejected compiler targets, native
evidence payloads, hidden interval IDs, and final-test expected outcomes are
never copied into either provider request.

## 9. Feedback compiler outputs

Every JSONL object uses schema version 1 and includes `record_id`,
`record_type`, `dataset_id`, `dataset_version`, `split`, source scenario and
mutation identities, `source_feedback_episode_id`, protected group IDs, an
exact typed `source_feedback` snapshot, the model-visible `prompt`, structured
chosen/rejected outputs, and immutable compiler provenance. Transfer prompts
omit analyst feedback while retaining its source episode and provenance in
metadata.

### SFT record

```json
{
  "prompt": "<context + defective query + evidence + critique>",
  "chosen": "<accepted corrected output envelope>",
  "source_feedback_episode_id": "episode-000042",
  "split": "train"
}
```

### Preference record

```json
{
  "prompt": "<same prompt>",
  "chosen": "<correct contextual revision>",
  "rejected": "<plausible unsafe or ineffective revision>",
  "rejection_reason": "global_threshold_overgeneralization",
  "source_feedback_episode_id": "episode-000042"
}
```

### Transfer record

```json
{
  "prompt": "<malicious-preservation context without analyst feedback>",
  "chosen": "<contextually correct native-KQL output>",
  "rejected": "<deterministic behaviorally defective native-KQL output>",
  "source_feedback_episode_id": "episode-000042"
}
```

### Preservation record

```json
{
  "prompt": "<near-twin context without applicable condition>",
  "chosen": "<preserve correct behavior or abstain>",
  "rejected": "<imports previous exception>",
  "source_feedback_episode_id": "episode-000042"
}
```

The frozen pilot compiles 27 non-duplicate records: seven SFT, seven
preference, six transfer, and seven preservation. The QD-07 correction and
abstention seeds produce the same feedback-free transfer prompt and outputs,
so only the first deterministic copy is retained. No synthetic metadata is
added merely to make identical examples look distinct.

`manifest.json` binds the exact compiler configuration, release-ready catalog,
feedback policy, native-evidence report, split policy, records filename and
SHA-256, duplicate-similarity threshold, requested-code resolutions, total
record count, and counts by record type, source scenario, mutation code, and
split. Every count dimension must sum to the record total. `records.jsonl` and
the manifest round-trip through strict typed schemas before publication to the
local output directory.

The Issue 015H successor does not rewrite those Issue 010 records or their
split membership. It derives one train-only schema-v2 artifact from the
immutable schema-v1 train artifact and the unchanged operational projection.
Structured lint reconstructs conditioned projection hashes, rejects feedback
on transfer rows, rejects role-bearing operational task text and evaluator
identifiers, and rejects identical model-visible prompts with incompatible
targets. QD-05, QD-07, and QD-09 remain outside train according to
`pilot-scenario-family-split-v1`.

## 10. Identifier policy

Identifiers should be opaque and non-semantic where model leakage is possible.

Recommended formats:

```text
scenario-<uuid-or-random>
episode-<uuid-or-random>
label-<uuid-or-random>
device-<random>
```

Do not use IDs such as `heater-stuck-on-positive-01` in query-visible data.

## 11. Time policy

- Store timestamps in UTC.
- Preserve original timezone metadata separately when needed.
- Define interval boundaries as half-open: `[start, end)`.
- Record clock drift and late arrival as explicit generation parameters.
- Never calculate a historical baseline using observations after `analysis_end` unless the scenario is explicitly retrospective.
- Primary evaluation queries must expose or accept a reproducible analysis cutoff.

## 12. Unit policy

- Every physical metric has an explicit unit.
- The generator stores canonical values and deterministic conversions.
- Unit changes are scenario attributes, not silent preprocessing.
- Queries comparing incompatible units should fail a semantic check or produce a known defect.

## 13. Missingness policy

Distinguish:

- Device did not emit a sample.
- Sample was emitted but delayed.
- Sample was emitted and dropped.
- Value is genuinely zero.
- Context field is absent.
- Context field is stale.

Do not use one null-handling rule for all cases.

## 14. Dataset provenance

Every generated dataset version must record:

```text
Generator Git commit
Generator configuration hash
Seed or seed set
Schema version
Scenario catalog version
Label version
Generation timestamp
Row counts by table
Content hashes
Split version
```

## 15. Leakage audit

Issue 012 represents the RAG corpus as a versioned `FeedbackIndex`. Each
document contains only its approved episode/hash, source record/fixture
provenance, train split, public scenario/query context, and the reviewed
`diagnosis`, `critique`, `apply_when`, `do_not_apply_when`, and
`desired_changes`. Corrected/rejected outputs, private expected behavior,
native execution evidence, reviewer identities, hidden anomaly interval IDs,
and generator internals are not index fields.

Each RAG request records a `RetrievalTrace` with the policy, index, and current
query hashes; exact excluded current episode; requested top-k; and ordered
episode IDs, ranks, and deterministic scores. Frozen and prompt-only manifests
carry an explicit retrieval-disabled disposition. V2 raw artifacts contain the
same trace before parsing or execution, and final run manifests retain it with
all attempt outcomes.

Before training or evaluation, check:

- Hidden label columns are absent from query-visible files.
- IDs do not encode anomaly type.
- Prompt text does not mention held-out expected outcomes.
- Near-twin pairs do not cross train and test through shared templates unless explicitly intended.
- Normalized KQL duplicates do not cross splits.
- RAG indexes contain release-ready training feedback only, exclude the current
  episode, and contain no validation or test feedback.
- Generated synthetic variations do not preserve unique test phrases.

## 16. Data retention and privacy

The pilot should contain only synthetic data. If sanitized laboratory telemetry is later added:

- Remove names, hostnames, IP addresses, credentials, and organization-specific identifiers.
- Separate data access from model-training access.
- Document retention and deletion.
- Test for memorization or membership inference where appropriate.
- Never commit restricted telemetry to the repository.
