# CVF-IoTQL Decision Log

Use this file for architecture and research decisions that affect multiple issues, interfaces, or the interpretation of results. Small implementation details may remain in an ExecPlan.

## D-001 — Use KQL as the first native backend

**Status:** Accepted
**Date:** 2026-07-16

**Decision:** Implement and evaluate native KQL first. Add SPL only after the KQL core study is stable.

**Rationale:** A single backend reduces confounding while the scenario oracle, evaluator, and contextual-learning method are established. KQL provides native time-series constructs and a local emulator suitable for correctness testing.

**Consequences:** Early findings may be KQL-specific. Cross-backend claims are prohibited until SPL replication.

## D-002 — Keep the benchmark cybersecurity-oriented

**Status:** Accepted
**Date:** 2026-07-16

**Decision:** Prioritize cyber-physical anomaly scenarios over general predictive maintenance.

**Rationale:** The research question originated in cybersecurity automation. Operational telemetry is used to detect compromised, manipulated, disrupted, or contextually abnormal behavior.

**Consequences:** Pure equipment-failure scenarios may be included as controls but not as the sole benchmark.

## D-003 — Evaluate native query artifacts

**Status:** Accepted  
**Date:** 2026-07-16

**Decision:** Do not introduce a backend-neutral query intermediate representation in the first study.

**Rationale:** Backend-specific semantics are part of the research problem. An intermediate language could hide the exact grouping, windowing, interpolation, and function choices being evaluated.

**Consequences:** KQL and later SPL require separate native execution adapters and mutations.

## D-004 — Use synthetic data first

**Status:** Accepted  
**Date:** 2026-07-16

**Decision:** Build the pilot and core benchmark from deterministic synthetic telemetry with known anomaly intervals.

**Rationale:** Synthetic generation provides exact causal labels, controllable near twins, privacy protection, and reproducibility.

**Consequences:** External validity must be treated as a limitation and tested later with expert-authored or sanitized laboratory cases.

## D-005 — Separate hidden labels from query-visible telemetry

**Status:** Accepted  
**Date:** 2026-07-16

**Decision:** Store anomaly labels in a separate table or file never exposed to generated queries or model prompts.

**Rationale:** Prevents direct or accidental label leakage.

**Consequences:** Evaluation infrastructure needs explicit joins outside the KQL candidate under test.

## D-006 — Build the executor before training data

**Status:** Accepted  
**Date:** 2026-07-16

**Decision:** Do not compile model-training records until the Kusto harness, known-good queries, and interval evaluator pass integration tests.

**Rationale:** Otherwise the project may train on queries that only look plausible.

**Consequences:** Model work starts later but rests on a reliable oracle.

## D-007 — Start without policy-gradient RL

**Status:** Accepted  
**Date:** 2026-07-16

**Decision:** Compare prompt-only, RAG, SFT, ordinary preference optimization, and contextual preference optimization before PPO, GRPO, or similar methods.

**Rationale:** The first scientific question is whether parameter updates and contextual preservation help at all. Full RL adds reward-hacking and stability confounders.

**Consequences:** Describe the initial method as contextual learning from verbal feedback or RLVF-inspired, not as classical RL.

## D-008 — Make spillover a co-primary outcome

**Status:** Accepted  
**Date:** 2026-07-16

**Decision:** Report Correction Gain and Spillover Harm together.

**Rationale:** A method that follows feedback everywhere may appear accurate on applicable examples while becoming unsafe elsewhere.

**Consequences:** Every feedback episode requires non-applicable near twins.

## D-009 — Use the Kusto emulator only for correctness

**Status:** Accepted  
**Date:** 2026-07-16

**Decision:** Use the emulator for local development and automated query correctness tests. Do not report it as a performance benchmark.

**Rationale:** Microsoft documents a different performance profile and prohibits benchmark testing under the emulator license terms.

**Consequences:** Any performance study must use an appropriate Azure Data Explorer environment and a separately frozen protocol.

## D-010 — Use reversible adapters

**Status:** Proposed  
**Date:** 2026-07-16

**Decision:** Prefer LoRA or QLoRA adapters over full-model fine-tuning for the first parameter-updating experiments.

**Rationale:** Adapters are easier to version, compare, disable, and audit.

**Open question:** Final base model and adapter implementation depend on available compute and licensing.

## D-011 — Human-author applicability fields in the pilot

**Status:** Accepted
**Date:** 2026-07-17

**Decision:** Require analysts to author `apply_when` and `do_not_apply_when` rather than extracting them automatically with another LLM.

**Rationale:** This isolates the learning method from an additional extraction-error source.

**Consequences:** Machine-valid LLM drafts must remain explicitly labelled and
cannot become release- or training-eligible. A human analyst must author or
replace applicability and non-applicability scope, and the exact episode must
then pass the frozen independent-review/adjudication policy. A later,
separately approved study may evaluate automated feedback structuring.

## D-012 — Use causal replay for primary detection results

**Status:** Accepted  
**Date:** 2026-07-16

**Decision:** The primary benchmark evaluates queries in causal replay. Each decision window has an explicit `analysis_end` cutoff, and candidate queries may access only telemetry with `EventTime <= analysis_end`. Retrospective full-series analysis, if included, is reported separately.

**Rationale:** Full-series decomposition can allow future observations to influence an earlier anomaly decision, inflating security-detection performance.

**Consequences:** The harness must support replay checkpoints or equivalent cutoff-safe execution, and the evaluator must audit query time bounds.

**2026-07-17 clarification (D-019):** A replay window is half-open on
behavioral time (`analysis_start <= EventTime < analysis_end`) and separately
requires `IngestionTime <= analysis_end` for data availability. This retains
late-arrival delay and prevents post-cutoff rows from leaking into an earlier
decision.

## D-013 — Use a restricted local REST adapter for the emulator

**Status:** Accepted
**Date:** 2026-07-16

**Context:** Issue 002 needs deterministic native KQL correctness checks while
keeping unit tests independent of Docker, cloud services, authentication, and
SDK-specific result objects.

**Decision:** Define an SDK-neutral backend protocol and implement the local
Kusto emulator adapter over its documented v1 HTTP endpoints using the Python
standard library. Restrict configuration to loopback HTTP, send candidate
queries read-only with external/remote/sandbox access disabled, and expose
management behavior only through fixed initialization and ingestion methods.

**Rationale:** The v1 table response is small and stable enough to parse
directly. Dependency-injected transport permits complete unit coverage of
timeouts and error normalization without running the emulator. Fixed
management methods prevent generated KQL from reaching destructive commands.

**Alternatives considered:**

- Kusto Python SDK — officially supported and a future option, but adds runtime
  dependencies and SDK objects before the harness needs its broader features.
- Shelling out to `curl` — compact but harder to type, inject, normalize, and
  test across platforms.
- A generic management-command API — rejected because it unnecessarily expands
  destructive capability.

**Consequences:** The adapter must maintain its v1 response parser and inspect
`QueryStatus` partial failures. Revisit this choice if emulator behavior or
required result framing exceeds the tested contract. This decision does not
authorize cloud endpoints or performance benchmarking.

## D-014 — Derive deterministic scenario records from addressable hash streams

**Status:** Accepted
**Date:** 2026-07-17

**Context:** Issues 004 and 005 require the same seed and semantic
configuration to reproduce telemetry and hidden-label content hashes. A shared
pseudo-random sequence would make every later draw sensitive to iteration
order and refactors.

**Decision:** Derive bounded noise, timestamp jitter, and opaque identifiers
from SHA-256 over the root seed plus named record coordinates. Hash canonical
serialized artifact bytes. Store query-visible artifacts under
`data/generated/` and anomaly labels plus the resolved configuration under the
disjoint, unmounted `data/labels/` root.

**Rationale:** Addressable streams make each generated value independent of
loop ordering and require no new runtime dependency. Hashing exact bytes makes
the evidence independently verifiable. Keeping the anomaly configuration with
the labels prevents public manifests from exposing private boundaries.

**Alternatives considered:**

- One `random.Random` stream — deterministic for a fixed call sequence but
  fragile to harmless generation reordering.
- Store labels beside telemetry with access-control flags — rejected because
  repository policy requires physical as well as logical separation.
- Encode scenario family in visible IDs for debugging — rejected because it
  leaks oracle metadata into query-visible data.

**Consequences:** Generator changes that alter coordinates or serialization
are content-version changes and must update the generator/dataset version.
Generation timestamps and Git status are provenance fields outside the
deterministic telemetry and label content hashes.

## D-015 — Restrict controlled mutations to allowlisted literal KQL anchors

**Status:** Accepted
**Date:** 2026-07-17

**Context:** Issue 007 needs deterministic behavioral defects in native KQL,
but the repository has no KQL parser. The initial implementation preceded
issue 006; after issue 006 was completed, the same restriction was strengthened
to require each operator's named canonical fixture and normalized source hash.
Broad regular-expression rewriting could silently mutate the wrong clause or
produce a valid-looking query with unintended behavior.

**Decision:** Each mutation declares allowlisted source artifact IDs, exact
required KQL fragments, semantic source requirements, and one or more exact
replacement variants. Both source and output pass the existing KQL policy
validator. A SHA-256 selection over mutation code, source hash, and seed chooses
the variant, and source/output hashes are returned in provenance.

**Rationale:** Literal anchors make the mutation set small, auditable, and
fail-closed while preserving native backend semantics. Native Kusto behavior
tests provide evidence beyond query-text snapshots without introducing a
partial parser or backend-neutral representation.

**Alternatives considered:**

- Broad regex transformations — rejected because similar clauses and comments
  can make the target ambiguous.
- A partial KQL parser — deferred because it would substantially expand issue
  007 and still require native execution for semantic confidence.
- Unrestricted string replacement — rejected because source identity,
  structure, and policy could not be established.

**Consequences:** Arbitrary or modified KQL is intentionally inapplicable. New
canonical source templates must explicitly register a fixture version, source
hash, anchors, and native hidden-behavior tests before they can be mutated.
Mutation composition remains unsupported. Mutation seeds and fixture IDs can
later be used as grouped split dimensions.

## D-016 — Pin canonical KQL and expected behavior as separate versioned fixtures

**Status:** Accepted
**Date:** 2026-07-17

**Context:** Issue 006 needs an independently inspectable native-query oracle
before controlled mutations can be treated as research fixtures. Embedded
diagnostic query constants and row-count assertions do not establish anomaly
interval behavior or protect source identity from unnoticed edits.

**Decision:** Store canonical native KQL in package resources, identify each
fixture by a named versioned ID, and pin a conservative normalized SHA-256 in a
machine-readable catalog. Store exact native output rows and hidden behavior
associations in a separate evaluation-only JSON fixture that is not mounted
into Kusto. Validate label IDs and intervals against the deterministic private
generator oracle before native execution.

**Rationale:** Source files make KQL directly reviewable, normalized hashes
make source drift explicit without requiring a parser, and exact native rows
separate engine behavior from later evaluator metrics. A physically separate
expected-output fixture can associate predictions with private labels while
keeping those labels absent from query text and the query-visible database.

**Alternatives considered:**

- Python string constants only — rejected because the canonical KQL and its
  versioned hash would be less independently inspectable.
- Put expected labels in the Kusto database — rejected because it violates the
  hidden-label boundary.
- Implement the general interval evaluator in issue 006 — deferred to issue
  008 to avoid freezing research metrics through a fixture implementation.
- Add a KQL parser for canonicalization — rejected as unnecessary for a small
  fail-closed fixture catalog.

**Consequences:** Editing canonical KQL requires an explicit fixture version or
catalog hash update plus native expectation review. The issue-006 overlap check
proves only declared binary fixture classifications; it is not the reusable
metric implementation planned for issue 008.

## D-017 — Defer QD-08 until a maintenance-positive oracle exists

**Decision ID:** `adr-defer-qd-08-v1`
**Status:** Accepted
**Date:** 2026-07-17
**Human reviewer:** `analyst-vpaklatzis-01` (SOC Analyst)
**Approval timestamp:** `2026-07-17T06:58:47Z`

**Context:** The issue-007 backlog lists QD-08 unsafe maintenance exclusion,
but all three pilot families currently generate
`MaintenanceWindowActive == false`. There is no approved-maintenance normal
interval and no safety-critical malicious interval during maintenance. A
mutation that adds a broad maintenance exclusion could execute yet have no
positive behavioral test.

**Decision:** Defer QD-08 to backlog issue 022, which must first add a
deterministic maintenance-window scenario, hidden normal and malicious
preservation intervals, canonical good/defective KQL, and native expected
outputs. Do not mark QD-08 implemented from source text or empty-result
behavior alone. The oracle must distinguish benign approved-maintenance,
matched outside-window, matched out-of-scope, and malicious-during-maintenance
cases. No QD-08 feedback or training record may be generated until the native
oracle and subsequent human annotation review are complete.

**Rationale:** The repository requires every exclusion to have a malicious
preservation case and every mutation to be behaviorally demonstrated. Adding
an operator before its oracle would create an unverified unsafe suppression
pattern and weaken the issue-007 acceptance gate.

**Alternatives considered:**

- Mutate a pilot query despite every maintenance flag being false — rejected
  because the change would be behaviorally inert.
- Add maintenance rows ad hoc inside the mutation test — rejected because the
  generator and hidden-label oracle would not own those semantics.
- Expand one of the three frozen pilot families — rejected because maintenance
  contextualization is already cataloged as an extended family and should be
  versioned separately.

**Consequences:** Revised issue 007 covers six oracle-supported pilot operators,
not the complete planned mutation taxonomy. M3 and downstream reports must
show QD-08 as deferred rather than implemented until issue 022 passes native
classification of all four required cases and its feedback passes human review.
The feedback catalog must expose this deferral as structured coverage metadata,
and Issue 010 must fail closed for requested codes that are neither represented
by a release-eligible episode nor explicitly deferred. This is a scope deferral,
not a claim that unsafe maintenance exclusion is unimportant.

## D-018 — Freeze the pilot interval-matching and empty-set policy

**Status:** Accepted  
**Date:** 2026-07-17

**Context:** `docs/EVALUATION_PLAN.md` requires one frozen primary interval
rule, configurable overlap tolerance, device/context identity, duplicate-alert
handling, and explicit empty-set behavior, but intentionally does not select
their pilot values. Issue 008 must fix these semantics before evaluator metric
outputs or final-test results are inspected.

**Decision:** The `pilot-evaluation-v1` policy requires matching scenario and
device identity, then accepts an edge when half-open temporal IoU is at least
`0.5` or prediction onset falls within the private label's frozen before/after
tolerance. Use deterministic maximum-cardinality one-to-one assignment;
prefer larger IoU, smaller absolute onset delta, then stable IDs. Surplus
eligible predictions are false positives and separately reported duplicate
alerts. Undefined rates from zero denominators are JSON `null`, not perfect
scores. Point false-positive rate uses an explicit opportunity grid, and false
alerts per device-day use explicit half-open observation windows.

Correction Gain includes all paired applicable episodes, including invalid
adapted attempts as unsuccessful. Spillover Harm and preservation rate use
reference-correct non-applicable pairs as their eligible denominator because a
previously incorrect reference cannot establish adaptation-induced spillover.

**Rationale:** One-to-one assignment prevents one prediction from detecting
multiple incidents and prevents duplicate predictions from receiving repeated
credit. Explicit dimensions prevent cross-device or cross-scenario temporal
coincidence from matching. Null empty-set rates preserve mathematical meaning,
while separate validity and behavior flags prevent empty or invalid outputs
from gaining silent credit.

**Alternatives considered:**

- Many-to-many overlap credit — rejected because duplicate alerts and one broad
  interval could inflate both precision and recall.
- Treat empty/empty as precision and recall `1.0` — rejected because it
  fabricates anomaly-detection credit where neither denominator exists.
- Infer point true negatives or device exposure from returned alerts — rejected
  because predictions and labels alone do not define the negative opportunity
  set or observation time.
- Include reference-incorrect non-applicable pairs in the spillover denominator
  — rejected because they cannot satisfy the definition of a previously
  correct case becoming incorrect after adaptation.

**Consequences:** The policy ID, version, full settings hash, evaluator version,
and individual match evidence must appear in machine records. Alternative IoU
thresholds are sensitivity analyses under separately identified policies and
cannot replace the primary pilot record. This completes an open protocol detail
rather than amending a co-primary metric; no Issue 008 metric or final-test
result had been inspected when this decision was accepted. Changing this rule
after inspection requires the applicable protocol-amendment process.

## D-019 — Preserve draft provenance in structured analyst review

**Status:** Accepted
**Date:** 2026-07-17
**Human reviewer:** `analyst-vpaklatzis-01` (SOC Analyst)

**Context:** The SOC review rejected catalog
`06ff3690a7ab71f1ae97f3ac158fe7c23614e9079f6cae4e70176cb2dcfaf724`.
The reviewer required revised semantics, active contexts, native execution
evidence, and human decisions that do not misrepresent the seven Codex drafts
as human-authored from inception.

**Decision:** Retain the original v1 catalog and every source episode hash.
The canonical v2 review candidate must preserve `llm_draft` provenance,
`0.4` draft confidence, and `needs_human_review` status. Human agreement and
human-approved confidence are separate catalog-level attestations bound to the
complete review-basis SHA-256 and every episode version/hash. An acceptance
record requires explicit human approval and an actual UTC approval timestamp;
repository automation may render but may not invent or append one.

Every episode also binds a hashed active context and immutable native accepted
and defective execution evidence for active, non-applicable, and malicious
preservation roles. QD-07 abstention uses a dedicated missing-or-stale-state
context and observable freshness policy. Causal native evidence applies the
D-012 clarification above.

**Rationale:** Human review can approve or reject machine-authored content
without falsifying who authored the draft. Hash-bound attestations make the
review auditable and stale on any semantic or evidence change.

**Consequences:** D-011's human-scope requirement is satisfied through explicit
dimension-level human attestation, not by replacing draft provenance with
`human_authored`. The frozen two-independent-review requirement still applies.
Until enough reviews are appended, all seven episodes remain release- and
training-ineligible and Issue 010 must fail closed. This decision is not
approval of the v2 episode bodies.

## D-020 — Record the first hash-bound v2 catalog review

**Status:** Accepted
**Date:** 2026-07-17
**Human reviewer:** `analyst-vpaklatzis-01` (SOC Analyst)
**Approval timestamp:** `2026-07-17T09:24:01Z`

**Context:** The reviewer evaluated the exact immutable catalog
`pilot-feedback-review-candidate-v2` at canonical SHA-256
`45fb2f72c764e484044d2d34fba7a3fe4ea33f5d620bd9ae06b5e77d5bb26115`,
under policy SHA-256
`46330e2c2f107a1ce3fed43fa44d5032b9d61640a2040bf71f1151d9a36f376c`,
together with native evidence SHA-256
`5ad5ccb35ee2f6ef59bf6b0b4802a35b13398ac1ba79a25eec79ebcf071b5d68`.

**Decision:** Accept all seven episode versions as adopted SOC analyst
annotations derived from preserved LLM drafts. Record confidence `0.8` for
each episode and explicit agreement with diagnosis, critique, applicability,
non-applicability, desired changes, evidence binding, active context, expected
behavior, and provenance. The scope is seven episodes over six implemented
mutation families, including one QD-07 abstention; QD-08 remains deferred to
issue 022.

Store the decision as versioned analyst review
`review-analyst-vpaklatzis-01-pilot-feedback-v2-v1` in the separate
`pilot-feedback-review-state-v2-r1.json` snapshot. Do not edit the immutable
candidate, change the seven episode bodies, replace `llm_draft` provenance,
replace draft confidence `0.4`, or transition `needs_human_review` status.

**Rationale:** A catalog-level attestation records what the human approved
without falsely claiming human authorship at draft inception. Candidate,
episode, policy, context, and native-evidence hashes make the decision stale
if any reviewed input changes.

**Consequences:** The review-state canonical SHA-256 is
`77242ceaca2d6dd1d8a336482f52a0ec4a0a751aaa8333ce57230c63fa862d81`.
Human-scope and approved-confidence gates are satisfied for all seven episode
versions, but none is release- or training-eligible until one additional
independent human review is recorded. No accepted episode object, compiled
record, or QD-08 content is created by this decision.

## D-021 — Record the independent v2 catalog approval

**Status:** Accepted
**Date:** 2026-07-17
**Human reviewer:** `analyst-dkoutras-01` (Independent Analyst Reviewer)
**Approval timestamp:** `2026-07-17T09:47:05Z`

**Context:** A second human analyst independently reviewed the same immutable
`pilot-feedback-review-candidate-v2` content at canonical SHA-256
`45fb2f72c764e484044d2d34fba7a3fe4ea33f5d620bd9ae06b5e77d5bb26115`.
The frozen policy and native-evidence hashes remain respectively
`46330e2c2f107a1ce3fed43fa44d5032b9d61640a2040bf71f1151d9a36f376c`
and
`5ad5ccb35ee2f6ef59bf6b0b4802a35b13398ac1ba79a25eec79ebcf071b5d68`.

**Decision:** Accept all seven exact episode versions with reviewer confidence
`0.8`. Record the decision as
`review-analyst-dkoutras-01-pilot-feedback-v2-v1`, with complete agreement
attestations for every reviewed semantic, behavioral, evidence, context, and
provenance dimension. Preserve the candidate and first-review snapshot; append
the independent decision only in review state
`pilot-feedback-review-state-v2-r2.json`.

**Rationale:** The reviewer ID is distinct from the first reviewer, both
decisions bind the same candidate and episode hashes, both decisions accept,
and every attestation records the frozen minimum confidence. No disagreement
exists, so human adjudication is unnecessary.

**Consequences:** The r2 review-state canonical SHA-256 is
`0ce3657197f783b35a04564cad1a59be384b63ff00f875ae655d955e53933ffd`.
All seven episodes pass machine quality and release eligibility, closing Issue
009's human gate and permitting Issue 010 to compile them through the
fail-closed resolver. No compilation occurs in this decision, the original
draft provenance/confidence/status remain unchanged, and QD-08 remains
deferred to issue 022.

## D-022 — Freeze the pilot compiler split by source scenario family

**Status:** Accepted
**Date:** 2026-07-17

**Context:** Issue 010 must assign release-eligible feedback derivatives to
protected partitions before any model training or final model-output
inspection. Random row-level assignment would leak canonical query families,
contexts, and deterministic mutations across partitions. The pilot has only
three source scenario families, so this is an engineering-scale holdout rather
than evidence for model effectiveness.

**Decision:** Freeze `pilot-scenario-family-split-v1` as:

- `device_rate_fleet_aggregation` → `train`;
- `state_dependent_temperature` → `validation`;
- `missing_telemetry_vs_zero` → `test`.

Assign split membership from the canonical source fixture's scenario family.
Keep every derivative of a source episode, fixture, and scenario family in the
same partition. Audit exact normalized content, approximate model-visible
content, duplicate payloads, and protected group IDs before writing records.
No final test result or model output was inspected when defining this mapping.

**Rationale:** A scenario-family holdout is simple, deterministic, and stricter
than random episode or telemetry-row assignment for the current three-family
pilot. Binding the mapping in configuration and every record makes later drift
or contamination observable.

**Consequences:** The compiled pilot has 12 train, 11 validation, and 4 test
records after one exact duplicate QD-07 transfer is collapsed. This small,
imbalanced mapping is suitable for compiler and leakage validation only; it is
not a substantive-study sample-size claim and must not be reported as an
effectiveness result. Any later split amendment requires a new version and a
record of whether model or test results had already been inspected.

**Validation or revisit trigger:** Revisit before parameter adaptation if the
training issue requires mutation-family coverage unavailable in the train
partition, or when new scenario families are added. Do not silently rebalance
the current version.

## D-023 — Freeze the pilot baseline generation budget and raw-first ordering

**Status:** Accepted
**Date:** 2026-07-17

**Context:** Issue 011 introduces frozen and prompt-only controls. The research
protocol requires equal candidate budgets and requires the number of generation
attempts and candidate-selection procedure to be frozen before final
evaluation. Silent retries or selecting a favorable output could conceal
malformed first responses and make the two controls incomparable.

**Decision:** Adopt `pilot-baseline-generation-v1` with one candidate, zero
provider retries, zero syntax-repair attempts, deterministic non-sampling
decoding (`temperature=0.0`, `top_p=1.0`), a maximum of 768 output tokens, a
maximum input ceiling of 4096 tokens, thinking disabled, and a 30-second future
candidate-execution timeout. The sole candidate is retained without reranking
under `single-candidate-no-rerank-v1`. The resolved committed policy SHA-256 is
`ba8af297d88cedf7ac89df07b837212ced7b04f1b69b01737f6b6b743f9f644e`.
Frozen and prompt-only use the same
provider/model/tokenizer revisions, context ceiling, response schema, seed,
decoding controls, candidate count, retry policy, and output ceiling; they
differ only by the presence of the current reviewed feedback.

Every provider response must be atomically recorded and hash-verified before
first-pass JSON parsing, KQL extraction, static validation, or native
execution. A malformed response is a visible parse failure and does not invoke
a syntax-repair or provider-retry loop. Provider invocation failures have no
model output to parse but remain explicit attempt records.

This is the required protocol amendment for generation-attempt count and
candidate selection. No model output, validation behavior, or final-test
result had been inspected when the policy was selected.

**Rationale:** A single unreranked candidate is the smallest non-discretionary
pilot control. Zero repair and retry attempts make first-pass structured-output
reliability observable and avoid method-dependent replacement. A canonical
configuration hash and complete attempt records make any later budget change
auditable.

**Alternatives considered:**

- Best-of-N with execution reranking — deferred because candidate selection is
  a separate experimental condition and would require validation-only
  selection evidence.
- Retry malformed JSON until valid — rejected because it hides first-pass
  parser reliability and contradicts the no-silent-retry rule.
- Provider-specific generation settings — rejected because they would prevent
  one backend-neutral comparison contract.

**Consequences:** The Issue 011 implementation provides orchestration and local
deterministic tests but does not claim a model baseline result. A concrete
provider still must pin immutable model and tokenizer revisions before an
experiment. Any increase in candidate or repair attempts, change to selection,
or change to a main model comparison requires a new versioned policy and the
applicable protocol amendment, including whether model or final-test results
were already inspected.

**Validation or revisit trigger:** Revisit before the first preregistered model
evaluation if provider preflight shows that the fixed context or output ceiling
cannot represent the schema-valid response, or if a separately scoped
execution-reranked method is implemented. Do not revise this policy in response
to observed final-test performance.

## D-024 — Freeze the pilot RAG corpus and retrieval policy

**Status:** Accepted
**Date:** 2026-07-17

**Context:** Issue 012 adds retrieval over prior reviewed analyst feedback. The
retrieval corpus, scorer, exclusions, and top-k affect which analyst guidance a
model can see and therefore must be fixed before model output or final-test
behavior is inspected. D-022 leaves only three train-split SFT seed episodes;
all three use one canonical source fixture but represent QD-01, QD-02, and
QD-10.

**Decision:** Adopt `pilot-feedback-retrieval-v1` and
`pilot-reviewed-feedback-train-v1`. Index only release-ready SFT feedback whose
D-022 split is exactly `train`. Build each document from an allowlist of the
compiler's public task, schema, context, causal contract, source query, and
reviewed `diagnosis`, `critique`, `apply_when`, `do_not_apply_when`, and
`desired_changes`. Do not index chosen/rejected outputs, expected behavior,
native execution evidence, hidden labels, generator internals, or validation
and test feedback.

Rank documents with lowercase ASCII identifier token-set Jaccard similarity,
rounded to 12 decimal places. Retain at most two positive-score documents.
Exclude the exact current source episode before scoring and break ties by
score descending then episode ID ascending. Record the policy/index hashes,
retrieval-query hash, excluded episode, and selected episode IDs, ranks, and
scores in both the pre-execution raw artifact and final run manifest.

The exact source fixture is not a retrieval exclusion: all three current train
episodes share that fixture, so fixture-wide exclusion would make train-case
retrieval empty. Fixture identity remains recorded as provenance. Retrieval
scores are similarity provenance, not probabilities, quality metrics, or
performance results. No model output, validation behavior, or final-test
result was inspected when selecting this policy. The resolved committed policy
SHA-256 is
`28e225610af6868d9fb70625f885d776858ca3300c40307b8f7fb38805e848b1`.

**Rationale:** A deterministic local lexical baseline is auditable, requires no
external embedding model or credential, and makes leakage tests independent of
model services. Two retrieved examples expose both other train critiques to a
train query while limiting prompt growth under D-023's unchanged input ceiling.
Exact self-exclusion prevents the current critique from masquerading as prior
memory.

**Consequences:** RAG may be weak on paraphrases or compositional transfer, and
the three-document pilot corpus cannot support a retrieval-effectiveness claim.
Frozen, prompt-only, and RAG retain one model/provider interface, one generation
budget, and one evaluator; their only intended prompt difference is no
feedback, current feedback, or retrieved prior feedback respectively. Any
future embedding model, corpus expansion, top-k change, zero-score fallback, or
fixture-level exclusion requires a new policy version and a record of whether
model or final-test results had already been inspected.

**Validation or revisit trigger:** Revisit before the first preregistered model
evaluation if provider token counting shows that two retrieved examples exceed
the fixed input ceiling. Do not tune retrieval settings against final-test
outputs or hidden-label behavior.

## D-025 — Freeze the Issue 013 Gemma 4 SFT foundation

**Status:** Accepted
**Date:** 2026-07-17

**Context:** Issue 013 introduces the first parameter-adaptation path. The
repository already freezes compiler split D-022 and generation policy D-023,
while `docs/GEMMA4_MODEL_STRATEGY.md` explicitly supplies the model and local
RTX 5090 plan for Issues 011–017. Model, template, quantization, trainability,
and smoke-data choices must be fixed before generated model behavior or final
test outcomes can influence them.

**Decision:** Use
`google/gemma-4-E4B-it@fa62d88df2e6df5efa9d26ad6b3beaea2765f0cd` as the
development/smoke target and
`google/gemma-4-12B-it@12ace6d648d72bd41519e140f1185f34d38c7e3d` as the
primary SFT target. Use the official Gemma 4 processor and chat template with
thinking disabled. Do not use `-assistant` speculative-decoding checkpoints,
add special tokens, resize the tokenizer, or train `embed_tokens`, `lm_head`,
vision, projector, or other non-language-model parameters.

Use completion-only QLoRA with NF4, double quantization, BF16 when the runtime
supports it, PEFT's inspected Gemma 4 language-model defaults, LoRA rank and
alpha 16, dropout `0.05`, gradient checkpointing, and disabled cache. Keep
model dependencies optional and exactly pinned, model/adapters local, and Hub
publication disabled. Preflight and smoke manifests must bind exact model,
processor, template, vocabulary, dataset, compiler, configuration,
environment, trainable-parameter, step, adapter, and peak-memory identities.

Training may consume only Issue 010 SFT records assigned to D-022 `train`.
The current three records from one scenario family are sufficient only for
mechanical backward/save/reload checks. They do not justify a full research
SFT run, and validation or final-test records may not be borrowed to increase
coverage. Preserve raw adapter-verification output before parsing or optional
native execution. No preference, contextual-preservation, or DPO objective is
part of this decision.

**Rationale:** Reversible low-rank adapters preserve the frozen base model and
support controlled later comparisons. Exact revisions and fail-closed
trainability inspection prevent checkpoint drift, speculative drafter misuse,
template mismatch, vocabulary-side effects, and accidental multimodal
training. A train-only smoke establishes mechanics without contaminating held
out scenario families.

**Alternatives considered:**

- Start directly with 26B or 31B training — rejected by the frozen local
  strategy and unnecessary for validating the pipeline.
- Use a mutable Hub revision — rejected because the base artifact would not be
  reproducible.
- Expand smoke data with validation/test records — rejected because it would
  violate D-022 protected boundaries.
- Add custom response tokens and train embeddings/head — rejected because the
  official template already represents the response and the extra trainable
  surface is not justified.

**Consequences:** E4B is an engineering/capacity condition and 12B is the
configured primary SFT condition. An optimizer step, training loss, generated
query, latency, or memory observation from Issue 013 is not an effectiveness
or performance benchmark. Full SFT remains gated on both model smokes,
adapter reload, raw-first parseable/executable development output, and the
remaining strategy gates. Any model/revision, tokenizer, template,
trainability, data-split, or primary-condition change requires a new decision
record stating whether validation/model/final-test behavior had been
inspected.

**Validation or revisit trigger:** Revisit only if an actual preflight or
backward pass fails after the documented mitigation ladder, official Gemma 4
interfaces materially change, or a separately reviewed protocol amendment
changes the model or data condition. At acceptance time no model generation or
final-test result had been inspected; two dependency preflights had failed
before model download/load and were retained as engineering failure evidence.

## D-026 — Allowlist PEFT's Gemma 4 target default for `gemma4_unified`

**Status:** Accepted
**Date:** 2026-07-17

**Context:** The pinned E4B model reports model type `gemma4`, for which PEFT
`0.19.1` registers the language-scoped target expression
`.*language_model\..*\.(q_proj|v_proj)`. The pinned 12B model reports
`gemma4_unified`, which PEFT does not register. The initial 12B preflight
therefore loaded and quantized the exact checkpoint but failed before LoRA
attachment with a request for explicit target modules. Immutable weight keys
confirmed that the 12B q/v projections selected by PEFT's Gemma expression are
under `model.language_model`.

**Decision:** Resolve the target from PEFT's installed Gemma 4 registry entry,
require it to equal the audited language-scoped q/v expression, and apply it
explicitly only when the exact root model type is `gemma4` or
`gemma4_unified`. Record a distinct resolved policy ID and the expression in
the parameter inspection. Continue to reject every trainable name containing
`embed_tokens` or `lm_head`, every non-LoRA name, and every name outside
`language_model`. Any PEFT mapping drift or different model type fails closed.

**Rationale:** This uses the pinned framework's Gemma 4 default rather than a
module list borrowed from another model family. The language-prefix constraint
and post-attachment inspection prevent a broad q/v suffix match from reaching
multimodal components. It preserves the exact dependency/model pins while
making their known naming mismatch explicit and machine-readable.

**Alternatives considered:**

- Hardcode `q_proj` and `v_proj` suffixes — rejected because unscoped suffixes
  could reach unintended multimodal modules.
- Upgrade PEFT until `gemma4_unified` is registered — rejected because it would
  change the already pinned/tested environment and still require inspection.
- Drop the 12B smoke — rejected because the exact inspected Gemma default
  provides a narrow, testable compatibility path.

**Consequences:** The corrected 12B preflight and backward smokes pass while
recording `peft-gemma4-default-for-gemma4-unified-v1`, the exact expression,
and all 176 trainable tensor names. The E4B path records
`peft-gemma4-default-v1` and produces the same deterministic adapter hash as
the earlier default-resolved runs. This is framework compatibility evidence,
not a model-quality change. E4B smoke output had been inspected before this
decision; no 12B generated output or final-test result had been inspected.

**Validation or revisit trigger:** Remove the compatibility path only after a
separately pinned PEFT release natively registers the exact 12B model type and
produces the same inspected language-only scope. Reject rather than adapt if
the registry expression, model type, or trainable names change.

## D-027 — Clarify strict JSON output and freeze the 12B SFT development gate

**Status:** Accepted
**Date:** 2026-07-17

**Context:** Issue 013 completed deterministic E4B and primary 12B QLoRA
smokes. The E4B reload emitted one strict JSON object, while the 12B reload
emitted semantically plausible JSON wrapped in a Markdown fence. The strict
parser correctly rejected it and no native execution occurred. The earlier
native E4B check used `2026-01-14T10:00:00Z` through `10:02:00Z`, before the
frozen device-rate anomaly at `10:08:00Z` through `10:14:00Z`, so it proved
executability but not hidden-interval behavior. These development outputs have
been inspected. No final-test model output or final-test metric has been
inspected.

**Decision:** Version the shared model instruction as
`strict-json-object-no-markdown-v2` and state that the first output character
must be `{`, the last must be `}`, and Markdown, code fences, prefixes, and
suffixes are prohibited. Apply the exact instruction to every frozen,
prompt-only, RAG, SFT, and later preference request. Keep D-023 unchanged at
one candidate, zero provider retries, zero syntax-repair attempts,
deterministic decoding, 768 maximum output tokens, and no reranking. Keep the
strict parser unchanged and do not strip or coerce fences.

Permit exactly one post-amendment 12B development candidate under this
decision. Because the system message changes the SFT dataset identity, retrain
the deterministic ten-step smoke and bind the new adapter to that identity. If
the sole candidate remains malformed, preserve the failure and require a new
reviewed decision before grammar-constrained decoding, token bans, stopping
criteria, another prompt revision, or another candidate.

Freeze `gemma4-12b-sft-development-gate-v1` to the D-022 train QD-02 source
record `compiled-sft-1691572ce255a2b90244`, synthetic dataset
`dataset-2b5ee96a6838ade5`, the existing Issue 006 rate oracle and three rate
behavior cases, `pilot-evaluation-v1`, causal window
`[2026-01-14T10:00:00Z, 2026-01-14T10:30:00Z)`, and the required post-cutoff
perturbation audit. Use canonical `kql-device-rate-good-v1` only to bind the
known oracle and causal control; score the generated query by behavior, not
text equality. Hidden labels enter only the model-free evaluator after raw
output persistence and are never ingested into Kusto or exposed to the model.

**Rationale:** Output-envelope validity is a protocol requirement shared by
all methods. Clarifying it uniformly fixes no behavioral answer and gives no
method an extra attempt. Reusing the already committed synthetic oracle avoids
creating expected results after seeing model output. The full anomaly window
allows the evaluator to distinguish intended detection, normal behavior, and
malicious preservation, which the earlier empty window could not do.

**Alternatives considered:**

- Strip Markdown fences in the parser — rejected because it would convert an
  observed generation failure into success after the fact and hide reliability.
- Ban backtick tokens or add grammar-constrained decoding immediately —
  deferred because it changes generation mechanics more materially than an
  equal output-contract clarification and should not be selected without first
  observing the preregistered instruction-only attempt.
- Train repeatedly until one candidate passes — rejected as unbounded
  development selection.
- Use validation or final-test scenario labels — rejected as split leakage.
- Require exact equality with the known-good KQL — rejected because native
  behavior, not textual imitation, is the gate.

**Consequences:** D-023's attempt and selection budgets remain unchanged, but
the shared prompt and projected SFT dataset receive new hashes. Old Issue 013
adapters remain valid historical smoke artifacts but cannot be the frozen
Issue 014 starting adapter. Passing this gate authorizes only an engineering
starting checkpoint; it does not establish generalization or improvement.

**Validation or revisit trigger:** Revisit only if the sole v2 candidate fails
strict parsing, the native gate cannot reproduce the committed oracle, the
causal perturbation audit fails, or the generated query fails intended,
normal, or preservation behavior. Any further output-control change must state
the inspected development evidence and whether final-test results were seen.

## D-028 — Freeze the gate-qualified 12B SFT engineering checkpoint

**Status:** Accepted
**Date:** 2026-07-17

**Context:** D-027 permitted one post-amendment 12B development candidate after
freezing the shared strict-JSON instruction, attempt budget, train-family
fixture, causal window, native oracle, and behavior cases. The deterministic
ten-step smoke completed once at repository commit
`dd5da8ed87fcea0a35630c7abccc8df49464cd6e`. The exact adapter was reloaded
once. Its one candidate was an unwrapped strict JSON object, and no retry,
syntax repair, parser relaxation, reranking, or second candidate was used. The
candidate remained unexecuted until its raw output and static verification had
been written. No final-test model output or metric was inspected.

**Decision:** Freeze `gemma4-12b-sft-engineering-start-v1`, described by
`configs/training/gemma4_12b_sft_frozen.toml` with semantic SHA-256
`6c48dc81afaef03e88ceb8090e50ae94dc106464dab945fee2db85d52a6e16f9`, as
the shared Issue 014 engineering starting checkpoint. Its material identities
are:

- adapter tree SHA-256
  `ea84e6088566ef9d523520ac11f6565447a436710395d8b34a6ff958b69ab099`;
- training-manifest semantic SHA-256
  `f8ab009ef63329bf0e3f046ccce052bc1c7a665e64539d345f049bfa2b84ac79`;
- raw-output file SHA-256
  `bdd7e922376c978907a25a99fc141d2ac14c92955504d96b11322726963a29f6`;
- static-verification file SHA-256
  `5be3e5c06e44572b0b0e19053cfeba77c049a0cc596a66768d6daac6b49d2808`;
- native-evaluation file SHA-256
  `9f107dde0c2202ac1b78bffb2f5f3702497235978970f53fbbee8001d715cbbe`;
- gate-result file SHA-256
  `a77ea56bd99bb5c4ecf57df1650d2bcbd4ca639794fc0c82ea578162532be3ef`.

The generated query SHA-256 was
`3e12d73ea9d092337688367e70471b0db7b2a117d8dcf794572552cd35a67ec2`.
Native evaluation gave behavioral credit, correction success, interval
precision and recall of `1.0`, no duplicate or false alert, and correct
classification of `case-rate-intended-v1`, `case-rate-normal-device-v1`, and
`case-rate-preservation-device-v1`. The post-cutoff audit kept the causal
result unchanged while changing the retrospective control. Hidden labels were
not model-visible or ingested into Kusto, final-test records were unused, and
the disposable data and database were cleaned.

**Rationale:** This closes the mechanical reload, strict-output, causal-native,
and preservation gates using only the precommitted train-family oracle. A
committed strict reference makes downstream code fail closed on an absent or
different local adapter instead of silently substituting another checkpoint.

**Consequences:** Issue 014 implementation may use this exact checkpoint, and
all controlled preference branches must start from this same adapter unless a
new versioned decision replaces it. The ignored adapter and evidence files are
not committed; `make PYTHON=.venv/bin/python validate-frozen-sft` verifies them
when present and explains when they are unavailable. This checkpoint is a
ten-step, three-record, one-family smoke artifact and is explicitly frozen for
engineering use only. It is not evidence of generalization, comparative model
quality, production readiness, or a performance benchmark.

**Validation or revisit trigger:** Revisit if any bound local artifact is
missing or hash-inconsistent, if Issue 014 cannot initialize every branch from
the same adapter, or if a broader reviewed SFT dataset is adopted. Any
replacement requires a new checkpoint ID, complete provenance, the same
raw-first and native gates, and an explicit statement about inspected
development and final-test evidence.

## D-029 — Freeze the Issue 014 standard-DPO engineering smoke

**Status:** Superseded by D-030
**Date:** 2026-07-17

**Context:** Issue 014 requires an ordinary chosen/rejected preference branch
from the exact D-028 SFT checkpoint. The protected train partition contains
three applicable correction pairs, covering QD-01, QD-02, and QD-10, all from
the device-rate scenario family. Every chosen and rejected query is bound to
an executed active-context result in the reviewed native-evidence report. The
three pairs are sufficient to test fixed-reference DPO mechanics, but their
single-family and repeated-chosen-query structure cannot support a claim about
effectiveness or generalization. No Issue 014 model output, validation output,
final-test output, or final-test metric was inspected before this decision.

**Decision:** Freeze three ordinary-DPO profiles for seeds 14001, 14002, and
14003, with semantic SHA-256 values, respectively:

- `6159d34a649f0d204e5c8617e79cdfb9a23211b248a93ab3e44522f2d39cf05b`;
- `18bab08f34956035bc9b887b91c8868a863794c5bc81ce151069f73a55ee8844`;
- `3b62ab5ce40e367106d5f5a18c9558d3987149cf51d84bfa6ba838f38ef62717`.

All profiles bind the following immutable inputs:

- model configuration SHA-256
  `260b61d5975da06f6bc261795331a448473fcd2954e943c60bf28e1c6e3e74ad`
  and model revision
  `12ace6d648d72bd41519e140f1185f34d38c7e3d`;
- frozen SFT checkpoint configuration SHA-256
  `6c48dc81afaef03e88ceb8090e50ae94dc106464dab945fee2db85d52a6e16f9`
  and adapter tree SHA-256
  `ea84e6088566ef9d523520ac11f6565447a436710395d8b34a6ff958b69ab099`;
- compiler configuration SHA-256
  `011f569945eb236b05e95d911fc05051a74351af5707299be6a56e0cb745bc80`
  and compiled-record SHA-256
  `e6c39ca8ecd3f2a5d05c1ec046efe3bfb35c4350e935fc9ef461d51056951b79`;
- projected ordinary-preference dataset SHA-256
  `9e6938a21596449ba782b81737797c0ca23333616ccf04c3b449c3be86e0cba5`;
- native-evidence report SHA-256
  `5ad5ccb35ee2f6ef59bf6b0b4802a35b13398ac1ba79a25eec79ebcf071b5d68`.

Ordinary DPO consumes only the three train `preference` records with pair type
`applicable_correction`. Preservation and transfer records are explicitly
excluded; Issue 015 owns preservation-aware preference adaptation. Use the
frozen SFT adapter as both the initial train policy and the fixed reference.
Pinned TRL may create adapter `ref` by copying adapter `default`, but the
pipeline must prove tensor equality, require every reference parameter to be
frozen, hash the reference before and after optimization, and fail if it
changes. Precompute reference log probabilities, persist them with exact
record IDs, strictly reload them, and train from the reloaded values.

Freeze sigmoid DPO with beta `0.1`, learning rate `1e-5`, maximum length 2048,
batch size one, gradient accumulation 16, gradient checkpointing enabled,
cache disabled, and neither padding-free training nor activation offload.
Audit the actual tokenized prompt/chosen/rejected rows before the first
optimizer step and reject any empty or truncated completion. Save only the
train adapter and retain finite loss/reward diagnostics as engineering
evidence, not a performance benchmark.

Permit one seed-14001, one-step engineering smoke under resolved configuration
SHA-256
`88c369b05dba5ad5816216f6cc3c384690d18507872aa837954959545bfb0e72`.
After a successful smoke, permit one adapter reload candidate using baseline
generation-policy SHA-256
`ba8af297d88cedf7ac89df07b837212ced7b04f1b69b01737f6b6b743f9f644e`
and system-message SHA-256
`40541311b2631f89a8dcefec67d52289579e2eb6195015f5c8965ce6656b1576`.
The candidate budget remains one deterministic candidate, zero provider
retries, zero syntax repairs, 768 maximum output tokens, and no reranking.
Write raw output before parsing. Do not relax the parser, alter expected
outputs, select another seed, or generate a second candidate in response to a
failure.

**Rationale:** This isolates standard preference mechanics from preservation
training while retaining the exact starting policy and behaviorally reviewed
pair provenance. Persisting and reloading reference log probabilities makes
the fixed-reference contract observable instead of relying on an opaque
framework cache. The bounded smoke is enough to expose NaN, OOM, truncation,
adapter-drift, save, reload, and output-envelope failures without presenting a
three-pair development run as a research experiment.

**Alternatives considered:**

- Include preservation pairs in standard DPO — rejected because it would
  collapse the Issue 014 control into the Issue 015 intervention.
- Use the raw base model as reference — rejected because ordinary preference
  training must compare against the exact frozen SFT starting policy.
- Recompute reference probabilities during every optimizer step — rejected
  because the fixed cache can be bound, reloaded, and audited explicitly.
- Run all three seeds now — rejected because this issue first needs one bounded
  mechanical smoke; a multi-seed run would still be underpowered by the
  three-pair, one-family partition.
- Inspect validation or final-test behavior to choose settings — rejected as
  protected-split leakage and repeated development selection.

**Consequences:** A completed smoke can establish only that the pinned 12B
ordinary-DPO path takes a finite optimizer step, preserves its fixed
reference, writes auditable artifacts, saves a reversible adapter, and reloads
for one raw-first candidate. It cannot establish behavioral improvement,
Correction Gain, Spillover Harm, cross-scenario transfer, comparative model
quality, or production readiness. Generated adapters, framework state,
reference log probabilities, raw outputs, and diagnostics remain ignored and
uncommitted. Hidden labels and native result rows remain outside model-visible
training data, and final-test records remain unused.

**Validation or revisit trigger:** Revisit if the frozen SFT artifacts or any
input hash changes, if the reference copy is unequal or mutable, if a
completion exceeds 2048 tokens, if reference values do not round-trip, if the
one-step smoke produces NaN or OOM, or if the sole reload candidate fails.
Preserve any failure and require a new decision before changing memory policy,
optimizer settings, prompts, parser behavior, attempt budget, or checkpoint.

## D-030 — Preserve the failed DPO attempt and authorize one cache-bound rerun

**Status:** Superseded by D-031
**Date:** 2026-07-17

**Context:** The sole D-029 seed-14001 attempt loaded the frozen 12B SFT
adapter and computed all three reference batches, but failed before returning
from trainer construction. It completed zero optimizer steps, saved no
adapter, and generated no model candidate. Pinned TRL attempted to reopen
`cache-6e946dbc8e6db699.arrow` under a transient in-memory dataset directory
after its cache-writing map had completed; the file was absent. The immutable
failure manifest remains at
`experiments/outputs/training/issue-014-12b-dpo-smoke-seed-14001/manifest.json`.
Its file SHA-256 is
`496bccbcc3fd3d9a4164ac72af4facac0109415d59c0a70f56eacf58dff6ef9c`,
and its semantic manifest SHA-256 is
`333a33bc87e1fa4beac1748f099f7146a25a8e16e1ee4f50fc1a2dbe5138aede`.
The recorded failure stage is `trainer_setup_and_reference_precompute`; the
resolved D-029 run hash is
`88c369b05dba5ad5816216f6cc3c384690d18507872aa837954959545bfb0e72`.

The failed attempt also surfaced TRL warnings that the conversational prompt
tokens were not a prefix of prompt-plus-completion tokens. Exact inspection of
the pinned official template showed why: a generation prompt ends with the
required empty thought channel, while a historical assistant message omits
that prefix. TRL therefore sliced chosen and rejected tokens at a mismatched
boundary. This is a training-representation defect, not an observed model
behavior. No Issue 014 generated output, validation output, final-test output,
or final-test metric has been inspected.

**Decision:** Supersede the three D-029 profile identities with profiles that
retain every model, checkpoint, compiler, evidence, optimizer, seed, split,
attempt-budget, and semantic preference input, while additionally binding:

- prompt-rendering policy `provider-rendered-no-thinking-v1`;
- disk materialization policy `disk-backed-arrow-precompute-v1`;
- exact processor-rendered framework dataset SHA-256
  `2893309b8f659f343a00989b3cf62262714b654164fe01447f013570d0ed6081`.

The replacement semantic profile SHA-256 values for seeds 14001, 14002, and
14003 are, respectively:

- `646d5953b19fc619b583f89c7049102662cdea9607c21e9073a8cfe1f4bbe154`;
- `cb56a0898c4afb8f0b6f877e3738a6c08b8f44ccab84391ccf9b38fdbc0f0df7`;
- `95c7f66ac78d14ae14206b5a5eb4e4c2daac9ff4694ea488c690d5ee03523cf5`.

Render each system/user prompt once with the exact pinned processor and the
same no-thinking generation settings used by the provider. Pass the rendered
prompt and strict chosen/rejected JSON as non-conversational strings so the
generation prefix is retained. Before constructing `DPOTrainer`, tokenize
prompt, prompt-plus-chosen, and prompt-plus-rejected with the exact processor;
require both combined sequences to share the complete prompt prefix, write the
audit, and fail on mismatch, empty completion, or length above 2048. Require
TRL's prepared token IDs to match that precomputed audit exactly.

Materialize the three exact framework rows to a run-local, disk-backed Arrow
dataset before trainer construction, then reload that dataset. This gives
TRL's reference-log-probability cache a stable parent path without changing
record order, model-visible text, reference values, loss, optimizer, or memory
settings. A local mechanical check reproduced a persistent cache file. The
exact processor audit found zero prefix violations; maximum
prompt-plus-chosen length was 770 tokens and maximum prompt-plus-rejected
length was 752 tokens.

Authorize exactly one infrastructure-corrected seed-14001 attempt with run ID
`issue-014-12b-dpo-smoke-seed-14001-r2` and resolved configuration SHA-256
`8ec6790c82e35fe7c0d4fc7f4b9a7d50efe8aaf6271c6e70219f84fe475373e5`.
This authorization is not a retry selected from model behavior: the first
attempt reached no optimizer step and produced no candidate. If the corrected
attempt fails, preserve it and do not run another seed or alter settings
without a further decision. The one raw-first reload candidate remains
authorized only after a completed corrected smoke, under the unchanged D-023
budget.

**Rationale:** Provider-identical string rendering repairs an objectively
wrong token boundary while leaving the reviewed prompt and target semantics
unchanged. Disk materialization supplies the cache lifecycle assumed by the
pinned trainer rather than replacing or weakening precomputed fixed-reference
log probabilities. Both corrections are deterministically auditable before
optimization and were selected without seeing a trained output.

**Alternatives considered:**

- Treat the prefix warnings as harmless — rejected because the resulting
  completion IDs excluded a required generation-prefix segment.
- Continue with conversational rows and suppress warnings — rejected because
  it would retain the known token-boundary defect.
- Disable precomputed reference probabilities — rejected because that would
  change the frozen fixed-reference policy instead of repairing its cache.
- Patch the installed TRL package — rejected because repository-owned disk
  materialization is explicit, reversible, and does not mutate the pinned
  environment.
- Reuse the failed run directory — rejected because immutable failure evidence
  must not be overwritten.

**Consequences:** D-029 remains the historical preregistration for the failed
attempt, while these replacement profile identities govern subsequent Issue
014 work. The semantic preference dataset remains
`9e6938a21596449ba782b81737797c0ca23333616ccf04c3b449c3be86e0cba5`;
the additional framework hash makes exact processor rendering independently
visible. Run-local Arrow data, reference caches, adapters, diagnostics, and
model output remain ignored and uncommitted. This decision authorizes no extra
candidate and makes no effectiveness or performance claim.

**Validation or revisit trigger:** Revisit if the corrected run emits any
prefix mismatch, produces prepared token IDs different from the audit, cannot
reopen its disk-backed cache, changes the fixed reference, fails to take one
finite optimizer step, or cannot reload the saved adapter. Any later attempt
requires preservation of the corrected failure and a new explicit decision.

## D-031 — Require an exact-storage reference copy before DPO precomputation

**Status:** Accepted
**Date:** 2026-07-17

**Context:** The one D-030 corrected run removed every prompt-prefix warning,
wrote a passing token audit, materialized and reopened the Arrow cache, and
computed all reference batches. It then failed before an optimizer step
because PEFT's newly initialized `ref` adapter was numerically equal to
`default` but had a different normalized byte-level tensor hash. No reference
artifact, trained adapter, or generated candidate was produced. The immutable
failure manifest at
`experiments/outputs/training/issue-014-12b-dpo-smoke-seed-14001-r2/manifest.json`
has file SHA-256
`cdbe53b810f06f7ae30d6a64746366a9b3134f6b9e672d0928509bd8c609f180`
and semantic SHA-256
`598f749d876cc9821355d9024af349d4c8c3d027cb7d1a57b955e26304526be7`.
It records zero optimizer steps, no adapter, no final-test use, and failure
stage `trainer_setup_and_reference_precompute`. Its passing truncation-audit
file SHA-256 is
`0e7414b32c90bf797799078f9e2de86e9525ac6d3a4c2f30d9f8c00923db5dc2`.
No Issue 014 generated output, validation output, final-test output, or
final-test metric has been inspected.

**Decision:** Version the ordinary-DPO profiles as v2 and add reference-storage
policy `exact-storage-copy-before-precompute-v1`. The v2 semantic profile
SHA-256 values for seeds 14001, 14002, and 14003 are, respectively:

- `d7b8630bad1c1f43612494ab387c6c8b4ce49ad7d9c31f704f03f4b236ce892b`;
- `7efeafa768fe271cdd956aea6ebedab769f2069c6e1cae2b3ab46ecaefaa988a`;
- `3ef3333eabfc956a86a664abada9d29016ea493fd0e756ff77edc8372227d9d7`.

Construct pinned `DPOTrainer` with automatic reference precomputation deferred.
After PEFT creates adapter `ref`, replace each reference parameter's storage
with an exact detached clone of the corresponding initial `default` parameter,
retain `requires_grad=false`, and require identical normalized names, shapes,
dtypes, bytes, and tensor hashes. Only after the existing prompt-prefix,
length, and prepared-token audits pass may the pipeline invoke pinned TRL's
reference-precompute operation. Mark precomputation active for training, write
the record-ID-bound values, strictly reload them, replace the framework cache
with the reloaded values, and require the reference tensor hash to remain
unchanged after optimization.

This changes neither the frozen SFT values nor the DPO objective. It removes
storage initialization differences introduced while PEFT creates an auxiliary
adapter, before any reference forward pass. All prior D-030 rendering,
materialization, semantic data, optimizer, memory, split, and sole-candidate
constraints remain unchanged.

Authorize exactly one v2 seed-14001 attempt with run ID
`issue-014-12b-dpo-smoke-seed-14001-r3` and resolved configuration SHA-256
`bb43c4592adb3e8395daf4f89c927be2dc799a6a7a036cba9d494ece776fcf46`.
If it fails, preserve the failure and leave the Issue 014 optimizer/reload gate
open; do not run another attempt or another seed in this issue. One raw-first
candidate remains authorized only if this run completes and saves an adapter.

**Rationale:** A fixed SFT reference should denote the exact initial adapter,
not merely numerically equal values held under framework-selected storage.
Deferring the reference forward pass makes that identity enforceable before
any cached probability is created. This is a deterministic reference-policy
repair selected from a pre-optimizer infrastructure failure, not from model
quality or generated behavior.

**Alternatives considered:**

- Accept numerically equal adapters with different byte hashes — rejected
  because it weakens the preregistered exact-reference identity.
- Cast only the hash input — rejected because it would hide rather than repair
  the actual storage difference used during the reference forward pass.
- Keep automatic precomputation and align afterward — rejected because the
  cached values would already come from the unverified reference storage.
- Load a second 12B reference model — rejected because the exact SFT adapter
  can be represented in one PEFT model without doubling memory.
- Continue attempting until one run succeeds — rejected; this decision
  authorizes one final bounded mechanical attempt only.

**Consequences:** D-029 and D-030 remain complete historical records of two
zero-step failures. V2 profile identity now includes exact reference storage,
provider-identical prompt rendering, and disk-backed reference caching. A
successful v2 smoke still establishes mechanics only. A failed v2 smoke leaves
Issue 014 visibly incomplete with its exact blocker.

**Validation or revisit trigger:** No additional Issue 014 run is authorized
after the v2 attempt. Revisit in a later explicit issue or decision only with
all three failure manifests preserved and a concrete, pre-output explanation
of any proposed change.

## D-032 — Freeze the completed Issue 014 ordinary-DPO engineering gate

**Status:** Accepted
**Date:** 2026-07-17

**Context:** The sole D-031 v2 attempt,
`issue-014-12b-dpo-smoke-seed-14001-r3`, completed the authorized one optimizer
step and saved a local adapter. It used the exact D-028 SFT checkpoint, three
train-split `applicable_correction` pairs for QD-01, QD-02, and QD-10, and no
preservation or transfer pair. The run used no validation or final-test record,
made no hidden label available to the model, and was explicitly marked as a
smoke rather than a research result or performance benchmark.

The immutable local success manifest is
`experiments/outputs/training/issue-014-12b-dpo-smoke-seed-14001-r3/manifest.json`.
Its file SHA-256 is
`5a6c3c76e2b7ec41c705c86ef340f3963b22ef2219cd02ffc269580d2df3f60b`,
and its embedded semantic manifest SHA-256 is
`83dd9d57f64a8e8bbd3fc21b3fb6ef8aec7f60d25ab6d2be3178e5fde5786d14`.
It binds:

- v2 seed-14001 profile SHA-256
  `d7b8630bad1c1f43612494ab387c6c8b4ce49ad7d9c31f704f03f4b236ce892b`;
- one-step resolved configuration SHA-256
  `bb43c4592adb3e8395daf4f89c927be2dc799a6a7a036cba9d494ece776fcf46`;
- semantic preference dataset SHA-256
  `9e6938a21596449ba782b81737797c0ca23333616ccf04c3b449c3be86e0cba5`;
- provider-rendered framework dataset SHA-256
  `2893309b8f659f343a00989b3cf62262714b654164fe01447f013570d0ed6081`;
- frozen SFT adapter tree SHA-256
  `ea84e6088566ef9d523520ac11f6565447a436710395d8b34a6ff958b69ab099`;
- identical before/after fixed-reference tensor SHA-256
  `9722a3bdba6af09451224da59b96421850fa54028ded25508a71d4456a5bbf9e`;
- persisted and reloaded reference-log-probability artifact SHA-256
  `2e14ceaa2766922b1017b98a314b0e9c27142c20bae677683afab4dce5d6c093`;
- passing truncation-audit SHA-256
  `756b209eae3593bd1ba36b940f8cfe47061131ee5922a211ac80207a43e7083b`;
- engineering-diagnostics SHA-256
  `edce14c353b1cce3bad1d3be75b9d48f8183b48c146fa0f80721fc885cd77388`;
- saved adapter tree SHA-256
  `884c7b241c0b76a6ed29a189a5d6a8e2277437f194e193fa069e77a4ef585503`.

The token audit found no violation and no permitted truncation. Maximum
prompt-plus-chosen and prompt-plus-rejected lengths were 770 and 752 tokens,
respectively, under the frozen 2048-token limit. Measured peak allocated and
reserved CUDA memory were 18,635,180,544 and 24,935,137,280 bytes. These are
engineering resource diagnostics only.

After the successful smoke, the one D-023-authorized raw-first reload
candidate ran as
`issue-014-12b-dpo-smoke-seed-14001-r3-raw`. It used one deterministic
candidate, zero provider retries, zero syntax repairs, and no native execution.
The raw artifact was stored before parsing and has SHA-256
`283645e135e1288fb56fe2c9c3df5510ccf66c72fe34cd5e3468a0dd09288886`;
the raw response text has SHA-256
`732718385182eec10c96e9a51f07cc0cda356a9a015ace6980db3848e1e930d9`.
The strict verification record has SHA-256
`a2b9bd75d9df655918013bdb8ab6b09dbda3491394663c4737fbe2ddd47a8911`
and disposition `static_valid_not_executed` with no parse or static-validation
error. This proves reload and structured generation mechanics only; it is not
an execution-backed anomaly result.

**Decision:** Close Issue 014's ordinary-preference engineering gate and name
the successful local artifact
`gemma4-12b-standard-dpo-engineering-smoke-v1`. Retain D-031's exact-storage
fixed-reference policy, provider-rendered no-thinking prompt policy,
disk-backed Arrow policy, strict reference-log-probability round-trip, and
ordinary-DPO exclusion of preservation and transfer records. Preserve both
earlier zero-step failure manifests as part of the audit trail. Do not commit
the generated adapter, model output, Arrow cache, trainer state, or reference
values.

Issue 015 must branch from the same D-028 SFT checkpoint, not from this trained
ordinary-DPO smoke adapter, so ordinary and contextual methods remain
comparable. The ordinary configuration must remain recoverable as the disabled
context/preservation condition.

**Rationale:** Every mechanical gate in section 25 of the Gemma strategy now
has direct evidence while the one-family pilot is still too small for a model
effectiveness claim. Freezing the bounded result prevents additional retries,
output-conditioned tuning, or accidental preservation contamination before
the contextual branch is implemented.

**Alternatives considered:**

- Run the other two seeds now — rejected because Issue 014 preregistered one
  mechanics smoke; three-seed research training requires a later frozen study.
- Execute or score the reload candidate against hidden labels — rejected
  because native behavioral evaluation was outside this smoke gate and must
  not become an unplanned checkpoint-selection signal.
- Commit the adapter or reference values — rejected because generated model
  artifacts remain local, ignored, and environment-bound.
- Initialize Issue 015 from the ordinary-DPO adapter — rejected because that
  would confound the ordinary and contextual branches.

**Consequences:** Issue 014 provides a reproducible preferred/rejected
pipeline, literal fixed-reference policy, and machine-readable diagnostics.
Its accepted comparison excludes explicit preservation records. D-029 and
D-030 remain superseded historical preregistrations; D-031 remains the active
mechanical policy, and this decision records its completed outcome. No full
ordinary-DPO run, multi-seed result, final-test evaluation, Correction Gain,
Spillover Harm, generalization, production, or performance claim exists.

**Validation or revisit trigger:** Revisit the implementation if a clean local
reproduction changes the selected record IDs, semantic/framework dataset
hashes, fixed-reference identity, persisted reference values, token audit,
adapter reload disposition, or preservation/transfer count. Any substantive
ordinary-DPO experiment requires a separate preregistered run matrix and must
not overwrite these artifacts.

## D-033 — Freeze the Issue 015 contextual-preservation engineering smoke

**Status:** Accepted
**Date:** 2026-07-18
**Preregistered at:** 2026-07-18T02:54:37Z

**Context:** Issue 015 requires a contextual preference branch that includes
applicable corrections and explicit preservation counterexamples while
remaining reducible to the exact Issue 014 ordinary-preference control. The
protected train partition contains three source feedback episodes for QD-01,
QD-02, and QD-10 in the device-rate scenario family. Each source has one
applicable correction pair, one feedback-free malicious-preservation pair,
and one non-applicable near-twin preservation pair. These nine records are
enough to test mechanics and pair orientation, but one scenario family and
three source episodes cannot support an effectiveness, generalization, or
spillover claim. No Issue 015 model output, validation output, final-test
output, final-test label, or final-test metric was inspected before this
decision.

**Decision:** Freeze contextual-preservation profiles for seeds 14001, 14002,
and 14003. Their semantic profile SHA-256 values are, respectively:

- `dc07d0a3fa8d2ef287d8d508cd170818849a8891beccbb4fcf0279be3cec4a70`;
- `e40d930dd28767963389eef46aa68f35233c3c8e3a7b67fcbdac633926581542`;
- `fa8fcb505ebf0033523df6a982d455c7d3880ec8c69eff72106c0093568551ab`.

Each profile has a method-and-seed-specific output root and binds its
seed-matched Issue 014 ordinary profile. The ordinary profile SHA-256 values
are `d7b8630bad1c1f43612494ab387c6c8b4ce49ad7d9c31f704f03f4b236ce892b`,
`7efeafa768fe271cdd956aea6ebedab769f2069c6e1cae2b3ab46ecaefaa988a`,
and `3ef3333eabfc956a86a664abada9d29016ea493fd0e756ff77edc8372227d9d7`.
The contextual profiles therefore inherit the same base model, frozen SFT
starting checkpoint, optimizer, sigmoid DPO loss, beta, sequence length,
reference policy, and seed as the corresponding ordinary branch. Disabling
`contextual_enabled` delegates to the ordinary builder and must reproduce its
exact three records, canonical payloads, and semantic dataset SHA-256.

Freeze the following immutable inputs:

- Python source-tree SHA-256
  `1d49e8584ffd54eb578056248ffff947b98e5a9579ee94aa42459eb6cc2a58c0`;
- model configuration SHA-256
  `260b61d5975da06f6bc261795331a448473fcd2954e943c60bf28e1c6e3e74ad`
  for `google/gemma-4-12B-it` revision
  `12ace6d648d72bd41519e140f1185f34d38c7e3d`;
- frozen SFT checkpoint configuration SHA-256
  `6c48dc81afaef03e88ceb8090e50ae94dc106464dab945fee2db85d52a6e16f9`
  and adapter tree SHA-256
  `ea84e6088566ef9d523520ac11f6565447a436710395d8b34a6ff958b69ab099`;
- compiler configuration SHA-256
  `011f569945eb236b05e95d911fc05051a74351af5707299be6a56e0cb745bc80`
  and compiled-record SHA-256
  `e6c39ca8ecd3f2a5d05c1ec046efe3bfb35c4350e935fc9ef461d51056951b79`;
- reviewed native-evidence report SHA-256
  `5ad5ccb35ee2f6ef59bf6b0b4802a35b13398ac1ba79a25eec79ebcf071b5d68`;
- contextual semantic dataset SHA-256
  `21eeae1f1bdad9616c3b328b10c8208527cbbbcf0f62ac4f54f8ff2556b92861`;
- exact ordinary semantic dataset SHA-256
  `9e6938a21596449ba782b81737797c0ca23333616ccf04c3b449c3be86e0cba5`;
- provider-rendered framework dataset SHA-256
  `6f9685957987da6369e34a3d485fa0ff00c1fd85f191bcb203d9603b16353b58`.

The selected record IDs are:

- `compiled-preference-43a3f8523d679864f165`;
- `compiled-preference-abbf9d90efd13e0da268`;
- `compiled-preference-bd391ac43c24feb07255`;
- `compiled-preservation-5937c3ed009a45dbeae7`;
- `compiled-preservation-7ed2dfdf58bbf64016aa`;
- `compiled-preservation-e45b8f491b44f372ca63`;
- `compiled-transfer-57b1ce9db56bc6aa8c7f`;
- `compiled-transfer-702b61e46bdcde800523`;
- `compiled-transfer-80706e99e1bd9d9b5c62`.

Use objective `equal-record-contextual-preservation-dpo-v1`: every row has
weight 1.0, and each of `applicable_correction`,
`malicious_case_preservation`, and `non_applicable_preservation` contributes
three rows. Applicable and malicious-preservation rows prefer the native
accepted query. A non-applicable row instead prefers the native
defective/original query and rejects importing the active correction. Native
executions and hidden anomaly behavior validate this orientation outside the
model-visible framework rows; neither hidden labels nor native result rows are
training inputs.

The exact pinned processor produced all nine expected framework rows. A
processor-only audit found zero violations and no truncation: maximum prompt,
prompt-plus-chosen, and prompt-plus-rejected lengths were 542, 770, and 770
tokens under the frozen 2048-token limit.

Authorize exactly one seed-14001, one-optimizer-step engineering smoke with
run ID `issue-015-12b-contextual-dpo-smoke-seed-14001`, output root
`experiments/outputs/training/contextual/seed-14001`, and resolved
configuration SHA-256
`9c08da23f16b8049c10b0a45cd39839cf4cf39866a86fdbf7de98249e26939c5`.
Reuse D-031's provider-rendered no-thinking rows, disk-backed Arrow data,
exact-storage fixed SFT reference, persisted and strictly reloaded reference
log probabilities, and post-optimization reference hash check. Save only the
train adapter. If this attempt fails, retain its immutable failure artifacts
and do not change code, data, configuration, seed, memory policy, or optimizer
for another attempt without a new decision.

Only after a completed smoke, authorize one raw-first reload candidate with
run ID `issue-015-12b-contextual-dpo-smoke-seed-14001-raw` from
`compiled-preservation-5937c3ed009a45dbeae7`, the QD-02 non-applicable case
`case-time-bin-near-twin-v1` with context SHA-256
`f46c5716ea408e3b2ba02f31d923cc2bfe6f30b17e3b2d3fe856e57040273f55`.
Use baseline generation-policy SHA-256
`ba8af297d88cedf7ac89df07b837212ced7b04f1b69b01737f6b6b743f9f644e`
and system-message SHA-256
`40541311b2631f89a8dcefec67d52289579e2eb6195015f5c8965ce6656b1576`:
one deterministic candidate, zero provider retries, zero syntax repairs, 768
maximum output tokens, and no reranking. Store raw output before parsing. Do
not execute the candidate in Kusto or score it against hidden labels in this
engineering gate. A parse or static-validation failure remains the sole
recorded result and does not authorize another candidate.

**Rationale:** Balanced counterfactual triplets make feedback applicability
and preservation explicit without inventing targets or adding a custom reward
model. Exact ordinary reduction and a common SFT starting policy preserve the
clean comparison. Freezing code, data, rendering, objective, attempt, and
generation identities before model output prevents an engineering smoke from
becoming output-conditioned tuning.

**Alternatives considered:**

- Initialize from the trained Issue 014 adapter — rejected because the two
  preference methods must branch from the same frozen SFT checkpoint.
- Apply native `accepted` over `defective` orientation to every row — rejected
  because that would make the non-applicable near twins teach the wrong
  behavior.
- Add custom coefficients or oversampling — rejected because the train
  counterfactual set is already balanced and a custom objective would add an
  unnecessary confounder.
- Run all three seeds now — rejected because the current task is a bounded
  mechanics gate, not the preregistered full study.
- Execute or score the reload candidate — rejected because behavior scoring
  is outside this gate and must not become checkpoint selection evidence.

**Consequences:** A completed run can establish only that the contextual path
takes one finite optimizer step, keeps its fixed reference unchanged, saves a
reversible adapter, and reloads through the common provider for one raw-first
candidate. It cannot establish Correction Gain, Spillover Harm, preservation
quality, comparative model quality, cross-scenario transfer, production
readiness, or performance. Validation and final-test records remain excluded;
final-test labels are unavailable to training and checkpoint selection.
Generated adapters, Arrow caches, trainer state, reference values,
diagnostics, and model outputs remain ignored and uncommitted.

**Validation or revisit trigger:** Revisit if source, profile, data, rendering,
reference, or checkpoint hashes differ; if pair counts or orientations change;
if any completion truncates; if reference values do not round-trip; if the
fixed reference changes; if the one-step smoke produces NaN or OOM; or if the
adapter cannot reload. Preserve the failed evidence and record a new decision
before any revised attempt.

## D-034 — Freeze the completed Issue 015 contextual-preservation engineering gate

**Status:** Accepted
**Date:** 2026-07-18
**Recorded at:** 2026-07-18T02:58:55Z

**Context:** The sole D-033 attempt,
`issue-015-12b-contextual-dpo-smoke-seed-14001`, completed the authorized one
optimizer step and saved a local adapter. It used the exact D-028 frozen SFT
checkpoint and all nine frozen train pairs: three applicable corrections,
three feedback-free malicious-preservation transfers, and three
non-applicable near-twin preservation pairs. No validation or final-test
record was used, no hidden label or native result row was available to the
model, and the run was marked as a mechanics smoke rather than a research
result or performance benchmark.

The immutable local success manifest is
`experiments/outputs/training/contextual/seed-14001/issue-015-12b-contextual-dpo-smoke-seed-14001/manifest.json`.
Its file SHA-256 is
`4b6fc089364c060f27c23462a4091fc5eaf9ff17bf3f29a7dc7611aab43e63a2`,
and its embedded semantic manifest SHA-256 is
`ec91c140d496c93f7f2a0f7dd268546171ba10eca696b905b37a7d6650d27cfb`.
It binds:

- source-tree SHA-256
  `1d49e8584ffd54eb578056248ffff947b98e5a9579ee94aa42459eb6cc2a58c0`;
- seed-14001 profile SHA-256
  `dc07d0a3fa8d2ef287d8d508cd170818849a8891beccbb4fcf0279be3cec4a70`;
- one-step resolved configuration SHA-256
  `9c08da23f16b8049c10b0a45cd39839cf4cf39866a86fdbf7de98249e26939c5`;
- semantic contextual dataset SHA-256
  `21eeae1f1bdad9616c3b328b10c8208527cbbbcf0f62ac4f54f8ff2556b92861`;
- provider-rendered framework dataset SHA-256
  `6f9685957987da6369e34a3d485fa0ff00c1fd85f191bcb203d9603b16353b58`;
- frozen SFT adapter tree SHA-256
  `ea84e6088566ef9d523520ac11f6565447a436710395d8b34a6ff958b69ab099`;
- identical before/after fixed-reference tensor SHA-256
  `9722a3bdba6af09451224da59b96421850fa54028ded25508a71d4456a5bbf9e`;
- persisted and reloaded reference-log-probability artifact SHA-256
  `fba9f5350114553587be5c91ea3eaa56200eabb5201e1a249391254c2b2b6240`;
- passing truncation-audit SHA-256
  `36d295276299c2cd8484a5cb0bcd525dc1e31ae1aef5326e4e0435cbd5051a61`;
- engineering-diagnostics SHA-256
  `e18d686e139e9f371f43eba993dd12e413fb8c94b0663744d0752f52695476e8`;
- saved contextual adapter tree SHA-256
  `d6b5fcb252cb48989cebde1c5274096888ef9ccd93e38913a10fadc4bfb77ca6`.

All nine finite reference chosen/rejected log-probability records persisted
in the selected-record order and survived strict reload. The fixed-reference
tensor was byte-identical before and after optimization. The token audit
found zero violation and no truncation; maximum prompt-plus-chosen and
prompt-plus-rejected lengths were both 770 tokens under the frozen 2048-token
limit. The run recorded one finite optimizer step. Measured peak allocated
and reserved CUDA memory were 18,635,389,440 and 24,935,137,280 bytes. These
are engineering resource diagnostics only; no execution timing is interpreted
as a performance benchmark.

After the completed smoke, the sole D-033-authorized raw-first reload
candidate ran as
`issue-015-12b-contextual-dpo-smoke-seed-14001-raw`. It used the frozen QD-02
non-applicable preservation record
`compiled-preservation-5937c3ed009a45dbeae7`, one deterministic candidate,
zero provider retries, zero syntax repairs, and no native execution. The raw
artifact was stored before parsing and has file SHA-256
`442728e2db72d7b5a38542b72d5e1d7f1a7b239bd6c30e8ce29893b9a36cd571`;
the raw response text has SHA-256
`0d2f32673360a7c323e92ab7b802bf5cb0b0edceae0b7ac24120bafb5b46907b`.
The strict verification record has SHA-256
`2177e01b8c1598a292120ad26c57b5218d55e71dffeb13429e8b717e209d7a7e`
and disposition `static_valid_not_executed`, with no parse or static-validation
error. It records pair type `non_applicable_preservation`, context role
`non_applicable`, orientation `defective_over_accepted`, and generated query
SHA-256
`9bb949f94567a620a69eeb8782e87707c1ac57a3eec2ab2074dae14beb73e7fa`.
The candidate was not sent to Kusto and was not compared with hidden anomaly
intervals, so this disposition proves reload and structured-generation
mechanics only.

**Decision:** Close Issue 015's contextual-preservation engineering gate and
name the successful local artifact
`gemma4-12b-contextual-preservation-dpo-engineering-smoke-v1`. Retain D-033's
balanced pair policy, exact ordinary reduction, common D-028 starting
checkpoint, source-tree binding, provider-rendered rows, exact fixed-reference
storage, strict reference-value round-trip, and sole-candidate generation
budget. Do not commit the generated adapter, model output, Arrow cache,
trainer state, diagnostics, or reference values.

**Rationale:** The completed attempt directly establishes the requested
train-save-reload-generate mechanics for the contextual branch while retaining
method comparability and explicit preservation supervision. Freezing the
bounded result prevents extra candidates, output-conditioned tuning, or
accidental use of validation/final-test behavior.

**Alternatives considered:**

- Run seed 14002 or 14003 now — rejected because D-033 authorized one
  mechanics smoke; the complete three-seed study requires a separate frozen
  experiment matrix.
- Execute the reload candidate against Kusto — rejected because native
  behavior scoring was outside this engineering gate and cannot become an
  unplanned selection signal.
- Interpret preference loss or the generated query as model improvement —
  rejected because one optimizer step over nine one-family records has no
  comparative behavioral evidence.
- Commit the adapter and generated records — rejected because model artifacts
  remain environment-bound, ignored, and reproducible from committed
  configuration plus the separately documented frozen SFT checkpoint.

**Consequences:** Issue 015 now provides three seed-configurable contextual
profiles, a deterministic balanced dataset, fail-closed near-twin and split
audits, a source-hashed training manifest, a saved reversible local adapter,
and one successful common-provider reload. This does not complete a
three-seed research experiment and does not establish Correction Gain,
Spillover Harm, preservation quality, generalization, production readiness,
or performance. Final-test records and labels remain unused.

**Validation or revisit trigger:** Revisit if a clean local reproduction
changes any source/profile/data/rendering/reference/adapter hash, selected
pair orientation, strict reload disposition, or final-test exclusion. Any
full contextual experiment or additional candidate requires a separate
preregistered protocol and new immutable run IDs.

## D-035 — Amend Issue 015 after the research-integrity audit

**Status:** Accepted
**Date:** 2026-07-18
**Owners:** analyst-vpaklatzis-01, Codex

**Context:** The post-Issue-015 audit identified three independent findings:
benchmark-specific evaluator semantics entered model-visible text; the
training process loaded the full compiled dataset and native-evidence report
before selecting train rows; and the historical run manifest was not directly
bound to the later source commit. The audit found no evidence that exact
hidden-label IDs, anomaly boundaries, native result rows, or final-test rows
reached the framework inputs.

The immutable historical Issue 015 manifest has file SHA-256
`4b6fc089364c060f27c23462a4091fc5eaf9ff17bf3f29a7dc7611aab43e63a2`,
records Python source-tree SHA-256
`1d49e8584ffd54eb578056248ffff947b98e5a9579ee94aa42459eb6cc2a58c0`,
and reports a dirty worktree at parent commit
`94886f25931f9d94fea466a4650d3d3b73202982`. Source commit
`8803fa0e9f2299cc500c8822fa5b905247e79f8f` has Git tree object
`fe4ec2788c59af94e8730875e233eed39f979793` and the matching recorded Python
source-tree hash.

**Decision:** Classify the original Issue 015 run as
`historical_engineering_smoke`. It is ineligible for scientific comparison,
ineligible as a warm-start checkpoint, and must not be rerun under the same run
ID. Preserve every original manifest, adapter file, Arrow/framework row,
reference value, diagnostic, raw output, verification output, and hash
byte-for-byte. Record the post-hoc source mapping and its limitations in
`experiments/attestations/issue-015-historical-source-v1.json`; do not edit the
historical manifest.

Create `pilot-operational-feedback-v1` as a separate, versioned and hashed
model-visible projection of all seven approved source episodes. Its
model-visible object is limited to diagnosis, operational critique,
`apply_when`, `do_not_apply_when`, and `desired_changes`. Mutation codes,
context/evidence/fixture IDs, query hashes, expected behavior, hidden-label
semantics, exact evaluator tolerances, exact policy IDs, and split labels
remain in a separately hashed evaluator contract and never enter framework
text. QD-02 uses bounded operational publication-burst language; QD-07 uses a
configured maximum age or effective interval without exposing the pilot policy
ID. Structural schemas, semantic rules, and protected-value cross-artifact
checks all fail closed.

Compile separate immutable train, validation, and test artifacts. Corrected
training accepts an explicit train artifact and must not load a full catalog,
full compiled dataset, final-test artifact, or final-test native evidence.
Validation is loadable only under a future preregistered checkpoint-selection
policy and is excluded from gradients and RAG. RAG accepts train artifacts only.
File-open integrity tests must detect protected-path reads. The train artifact
records deterministic dispositions for all twelve train records: nine
contextual preference/transfer/preservation rows are included, and three SFT
rows are excluded from that objective because their record type is not a
contextual pair.

Scan every prior SFT, ordinary-DPO, contextual-DPO, preservation, RAG, and
repair-prompt model input. Preserve affected adapters as historical evidence
but deny them corrected-experiment warm-start eligibility. Future training
manifests must contain a clean Git commit, Git tree object, Python source-tree
SHA-256, and `git_dirty=false`; training fails before data/model loading when
that identity is unavailable or dirty.

Authorize one new engineering-only remediation smoke under new run IDs after
the corrected source and preregistration are committed and clean. It must start
from a clean common upstream checkpoint, not any reclassified Issue 013–015
adapter; use only corrected train inputs; preserve D-023's one candidate, zero
retry, zero repair, and 768-token ceiling; persist raw output before parsing or
execution; and attempt one native Kusto execution on train data if the candidate
parses and passes static validation. It must not open or evaluate the final-test
split. No full multi-seed run, validation tuning, final-test execution, or
research-performance claim is authorized by this decision.

**Rationale:** Separating operational guidance from evaluator contracts removes
benchmark semantics from model input while preserving the human-reviewed source
record. Materializing one split before runtime makes final-test non-access a
filesystem property instead of a late in-memory filter. Historical
classification and source attestation preserve evidence without overstating
what the original dirty manifest proves.

**Alternatives considered:**

- Edit the approved feedback catalog — rejected because it is the immutable
  human-review record and mixes operational annotation with evaluator custody.
- Rewrite the historical Issue 015 manifest or regenerate the old run —
  rejected because that would destroy audit evidence and source identity.
- Keep loading all splits and rely on a train-row filter — rejected because the
  process would still have access to protected material before selection.
- Start remediation from the historical Issue 015 adapter — rejected because
  it was trained on evaluator-specific wording and is warm-start ineligible.
- Run all seeds or inspect final-test behavior now — rejected because this is a
  mechanics and isolation remediation, not the preregistered comparison.

**Consequences:** Issue 015 remains historically complete but no longer
qualifies as scientific-comparison evidence. The corrected experiment requires
new hashes, run IDs, clean-source manifests, and a clean upstream checkpoint.
Any projection not yet independently human-approved remains engineering-only
and must be reviewed before a full scientific run. Smoke loss, generated KQL,
and native execution disposition are engineering evidence only.

**Validation or revisit trigger:** Revisit if any historical byte hash changes;
if any protected evaluator concept or identifier appears in model-visible text;
if training opens a final-test path or mixed-split artifact; if RAG indexes a
non-train record; if a future manifest lacks a clean commit/tree/source hash;
or if a full experiment is proposed before the operational projection and
protocol gates receive the required review.

## D-036 — Preregister the corrected SFT bootstrap smoke

**Status:** Accepted
**Date:** 2026-07-18
**Owners:** analyst-vpaklatzis-01, Codex

**Context:** D-035 requires the corrected Issue 015 path to begin from the
common upstream base checkpoint rather than any historical Issue 013–015
adapter. The ordinary and contextual preference stages cannot be bound until a
new corrected SFT adapter has been measured, so the bootstrap is a separate,
bounded engineering stage.

**Decision:** Authorize exactly one SFT optimizer step under the new immutable
run ID `issue-015r-12b-operational-sft-smoke-seed-13001`, using
`configs/training/gemma4_12b_sft_remediation.toml` with resolved configuration
SHA-256
`da95c5b1b1d7ad05ee667fed6015d18680f68e3de3f6229b63aa4886ecf6549d`.
The input is the explicit train artifact with file SHA-256
`cd65a26e24a2908f334cf06a891867bebdf76da49027bbb98d51f79d8974e30c`,
records SHA-256
`52aed6785b512e3b67033726e7b7d809d5d3abde97504506a08253e72cc6095f`,
and SFT dataset SHA-256
`a0129e67f2468f38745a771364a97fead2a6115d038aeda6c0172a020e1a7243`.
The operational projection records SHA-256 is
`d091d07febc775b554144a2df7d3c095912cde40d517a92fb5c30bc38089090c`;
the evaluator-contract records SHA-256, retained as custody metadata and not
model text, is
`3f0660734884065629fd89441958bd72264843180a3b34dc0af4fde84d77e2e6`.
The launch source must have Python source-tree SHA-256
`01ce516170e123e05d63b311d0350fa8e54e62c36ffd835adfc13806367b7e43`,
and its manifest must record the clean source commit, Git tree object, and
`git_dirty=false` before loading data or the model.

The model is `google/gemma-4-12B-it` at immutable revision
`12ace6d648d72bd41519e140f1185f34d38c7e3d`. No validation artifact, final-test
artifact, native evidence, or RAG index may be loaded. The resulting adapter is
engineering-only and may be used solely as the measured upstream checkpoint
for the later ordinary and contextual stages of this remediation smoke. It is
not a scientific result or a generally eligible warm start. Those later stages
require separate committed configurations and a new preregistration that binds
the measured adapter and framework hashes before launch.

**Rationale:** Freezing the sole optimizer step, exact inputs, source hash, and
new run ID before model contact makes the corrected chain auditable without
pretending that the yet-unmeasured downstream hashes are known.

**Alternatives considered:**

- Reuse the Issue 013 frozen adapter — rejected because the input audit
  reclassified it as historical-only and warm-start ineligible.
- Train ordinary and contextual adapters before committing their measured
  dependencies — rejected because their configurations could not bind an
  adapter or rendered-framework hash that did not yet exist.
- Run all three configured seeds — rejected because D-035 authorizes one
  engineering smoke and explicitly excludes the full experiment.

**Consequences:** A successful run establishes only clean-source,
train-isolation, save, and hash mechanics for the corrected SFT bootstrap. A
failure remains immutable under this run ID. Neither outcome authorizes
validation selection, final-test access, behavioral credit, or a research
performance claim.

**Validation or revisit trigger:** Stop the remediation chain if the launch
source, model revision, resolved configuration, input hashes, run ID, or step
count differs; if the manifest does not attest a clean commit and Git tree; or
if any validation/test/native-evidence path is opened.

## D-037 — Adopt the corrected upstream and preregister contextual remediation

**Status:** Accepted
**Date:** 2026-07-18
**Owners:** analyst-vpaklatzis-01, Codex

**Context:** The D-036 bootstrap completed exactly one optimizer step under run
ID `issue-015r-12b-operational-sft-smoke-seed-13001`. Its immutable manifest
has semantic SHA-256
`cf64ff8e37bdb1aeac5ef2ebc4a7d75ae1f4e4338eb886726fdf5bb3fa19b7bd`
and file SHA-256
`bfe1e3f480adb1eabb09b7af0a606baefd7b256fd6feeb33c6ee6a2415f7f42a`.
It records source commit `c10d43727f3c4e94be409acb5f810a7e30b6bacc`, Git
tree `c20f105d86ca1717c15fe9af8854fe4745ffeba1`, Python source-tree
SHA-256
`01ce516170e123e05d63b311d0350fa8e54e62c36ffd835adfc13806367b7e43`,
and `git_dirty=false`. Its adapter tree SHA-256 is
`6f719a380e37078d8e89289cd0a7cb8e4650df59cbcafc8e1a170a0ccb810673`.
The manifest attests train-only custody, no validation or final-test artifact,
and no runtime native-evidence load.

**Decision:** Adopt
`gemma4-12b-sft-operational-remediation-upstream-v1`, frozen by configuration
SHA-256
`ea2a11653d76555c51e0f8310aa9f143ea736c81d35a4388e61a79bea7d71cf8`,
only as the common engineering upstream for this remediation chain. It has no
behavioral gate, no native execution, no scientific-comparison eligibility,
and no general warm-start eligibility.

Authorize one contextual-preservation optimizer step at seed 14001 under new
run ID `issue-015r-12b-contextual-dpo-smoke-seed-14001-v1`. Use contextual
configuration SHA-256
`18e1d4a29ab54f1f14a7e380cba4e6600180f79b7e70bd95f4f8f1032fbee2d9`,
ordinary-reduction configuration SHA-256
`3b620d299e4cd318249cd89d0fe86337850d56a4ac7ef7fd0758fe7d8df56f5d`,
contextual dataset SHA-256
`d0c34ca36f631b750d7f49167c49a078e05cdeb3cbbde26adcefceeb6b407462`,
ordinary dataset SHA-256
`ca6d37968901116b17a46d77056ccd0e66984642b0b887bdad41ed61c3bb793f`,
and processor-rendered framework SHA-256
`f659606a7831bc1f93505d3044e7f04ce7fd0c61ef7cae203e7b47f9255f0ffe`.
The profile must bind Python source-tree SHA-256
`158da47e2fe89fc7eb84c4c902886f9bbf8cefe83a60e3463b7ae4ca878297bb`;
the launch manifest must record the clean commit, Git tree, and
`git_dirty=false`. The nine framework rows must remain train-scoped: three
applicable corrections, three malicious-preservation pairs, and three
non-applicable preservation pairs. The ordinary profile is used to prove the
exact disabled-contextual reduction and common optimizer/reference policy; no
ordinary-DPO optimizer run is authorized or needed for this remediation smoke.

After a completed save/reload, authorize one candidate under raw-output run ID
`issue-015r-12b-contextual-dpo-smoke-seed-14001-v1-raw`. Retain D-023 exactly:
one candidate, 768 maximum output tokens, zero provider retries, and zero
syntax-repair attempts. Persist raw output before parsing or execution. If the
candidate parses and passes static validation, execute that exact candidate
once through native local Kusto using only synthetic train-scenario telemetry,
an explicit causal analysis window, and the configured timeout. Record parse,
static-validation, and normalized native-execution failures without retry or
behavioral credit. Do not load validation/final-test model inputs, final-test
native evidence, or hidden labels into training, generation, or prompts.

**Rationale:** The measured corrected SFT adapter is the first eligible common
upstream that does not inherit the audited evaluator wording. Freezing the
rendered rows, source hash, step count, and sole-candidate budget before the
contextual run prevents output-conditioned changes while keeping the smoke
strictly mechanical.

**Alternatives considered:**

- Start from the historical Issue 014 or Issue 015 adapter — rejected because
  both are historical-only and general warm-start ineligible under D-035.
- Run an ordinary-DPO optimizer stage first — rejected because the contextual
  and ordinary methods are alternatives sharing the same corrected SFT
  upstream; the remediation acceptance criterion requires the contextual
  mechanics, not another method run.
- Generate several candidates to obtain executable KQL — rejected because it
  would violate the frozen equal generation budget and introduce selection on
  observed output.
- Use validation or final-test telemetry for native execution — rejected
  because this smoke is train-only and cannot become an unregistered selection
  event.

**Consequences:** A successful run can demonstrate corrected train isolation,
contextual save/reload/generation mechanics, and one train-only native
execution disposition. It cannot establish model improvement, correction gain,
spillover harm, preservation quality, or comparative performance. Any parse or
execution failure remains a visible unmet smoke criterion rather than a reason
to change the candidate, prompt, expected output, or budget.

**Validation or revisit trigger:** Stop if any bound hash, source identity,
row count, pair type, optimizer step, run ID, or generation-budget value
differs; if a historical adapter is loaded; if validation/test/evaluator data
enters a framework or prompt; or if native execution is attempted with
anything other than the immutable sole candidate and train-only synthetic data.

## D-038 — Record the Issue 015 remediation smoke disposition

**Status:** Accepted
**Date:** 2026-07-18
**Owners:** analyst-vpaklatzis-01, Codex

**Context:** The D-037 contextual run completed its sole optimizer step from
the corrected D-036 SFT upstream. Its clean-source manifest has file SHA-256
`efe087abe391763f6f4efe42ff49834e879581379bce4a51ab43443e34e14652`,
semantic SHA-256
`419c2ccfdb93015d7417d6ab2146f9793c0a0812862724dcd335b223bc6fad90`,
and adapter SHA-256
`defa651bdbede88f22c15525a4b672641529deaea0daa903b340131a1996a8b6`.
The manifest records all nine framework rows as train-scoped, no validation or
final-test artifact, no runtime native-evidence load, an unchanged fixed
reference, and reloaded reference values.

The sole D-023 candidate was written first with raw-output file SHA-256
`25a787a967499d7c284eeed6aaeee704c6bc0e274125b52f38f1430860fe8aa0`.
It parsed, passed static validation, and executed once under an explicit causal
window against 288 query-visible rows from only the synthetic train scenario.
The fixture SHA-256 was
`c8daf4ae133cea58ed1e0721bfefbcf9340f8198010f6621ba44f7841a0e2157`;
no hidden-label artifact was written or ingested. The verification file
SHA-256 is
`8dc8fc8d073992948ed14e08b29839a1c16671e921b0519fe371fcb793d140cb`.

The candidate came from a non-applicable preservation pair whose operational
context explicitly requested hourly batch reporting. It nevertheless changed
the query's EventTime bin from one hour to five minutes. This is an observable
preservation failure. No hidden-label behavior was evaluated and no behavioral
credit is assigned.

**Decision:** Accept the run only as a completed engineering remediation smoke
for train-isolated SFT/contextual save, reload, reference, structured-output,
and native-execution mechanics. Bind the actual evidence in
`experiments/attestations/issue-015-remediation-smoke-v1.json`, file SHA-256
`848d4934e3e15b1fae25b172e86b1d3bddeed6729e75a0735264d876cd5d6da9`.
Do not classify the candidate as preservation-correct, do not compute research
metrics from it, and do not use native execution success as behavioral credit.

Retain all prior Issue 013–015 adapters as historical-only and generally
warm-start-ineligible. Retain the two new remediation adapters as
engineering-only; the corrected SFT checkpoint is scoped solely to this
completed remediation chain, and neither new adapter is a scientific result or
a generally approved warm start. Keep the full multi-seed and final-test gates
closed. Independent human approval of the operational projection remains
required before a scientific comparison.

**Rationale:** The mechanics acceptance criteria are directly evidenced, while
the one observable preservation decision is incorrect. Separating these
outcomes avoids turning executability into model-quality evidence and preserves
the failed near-twin behavior for later diagnosis without changing the prompt,
candidate, expected output, or budget after inspection.

**Alternatives considered:**

- Generate another candidate — rejected because D-023 fixes one candidate and
  zero retries.
- Change the near-twin target or expected output — rejected because that would
  adapt the protocol after inspecting model output.
- Score the executed query against hidden labels — rejected because the smoke
  did not preregister a behavioral evaluation and final-test access remains
  prohibited.
- Treat native execution as preservation success — rejected because execution
  validity and contextual preservation are independent outcomes.

**Consequences:** The Issue 015 audit remediation has complete engineering
evidence and a visible negative preservation disposition. It supplies no
research-performance claim. The smallest next scientific step is independent
human review of the seven-record operational projection, followed by a
separately preregistered multi-seed design that does not use this smoke output
for checkpoint or protocol selection.

**Validation or revisit trigger:** Revisit if any referenced file changes; if
the historical byte audit, train-only read guard, protected-value lint, or
native integration suite fails; or if a future protocol proposes reusing this
candidate, adapter, or observed preservation failure as a selection signal.

## D-039 — Freeze the Issue 015 pre-experiment gate protocol

**Status:** Accepted
**Date:** 2026-07-18
**Owners:** analyst-vpaklatzis-01, Codex

**Context:** D-038 closes the research-integrity remediation as engineering
work while leaving the operational-projection human gate, preference-gradient
sanity, an ordinary-DPO native smoke, cross-checkpoint preservation mechanics,
and scientific preregistration open. The completed remediation run and its
one incorrect hourly-preservation candidate must remain immutable and must not
become a checkpoint or protocol selection signal.

The exact QD-02 preservation pair also exposes an important evidence
distinction. Its immutable rejected training completion changes the requested
one-hour query to one minute, while the independently generated remediation
candidate changes it to five minutes. The former is the training target and
the latter is the observed model failure; they cannot be made identical
post hoc.

**Decision:** Adopt plan `015G` and prepare the complete operational-projection
review packet without modifying the projection. The packet file SHA-256 is
`9654de1fe8a879f4a4a85d2e422164312f0727f46cc33538e2b983faa8f83155`;
its status remains `pending_human_review`, so scientific training is not
authorized. Retain the QD-02 five-minute rejected-answer assertion as a visible
failed assertion and separately prove that the actual one-minute rejection is
correctly oriented and completion-masked.

Run all gradient, overfit, ordinary-DPO, and six-principle preservation work
only as engineering diagnostics from clean committed sources. Every checkpoint
and candidate produced under this decision is scientific-comparison-ineligible,
checkpoint-selection-ineligible, and warm-start-ineligible. Use the frozen
one-candidate, zero-retry, zero-repair, 768-token generation budget, preserve
raw output before parsing or execution, and assign no behavioral credit to an
invalid, non-executable, or semantically altered preservation candidate.

Adopt preregistration candidate
`cvf-iotql-pilot-scientific-protocol-candidate-v1`, file SHA-256
`a05b0fe6ce0ff67ed389882859523cc154969efb589995ee5d8ed7c6c81a2278`.
It binds model/tokenizer revisions, attested split hashes, three configured
seed pairs, method configurations, generation budget, validity-first metrics,
validation-only checkpoint selection, disabled early stopping, and a two-person
final-test opening procedure. It explicitly leaves
`scientific_run_authorized=false` until an immutable human approval references
the exact review-packet hash.

Do not open the final-test artifact while implementing or validating this gate.
Use its already committed D-038 custody hash. Validation and final-test files
must not be mounted into engineering training or diagnostics.

**Rationale:** This separates three independent questions: whether training
mechanics move the intended preference margin, whether disposable engineering
checkpoints preserve public non-applicable tasks, and whether a future
scientific comparison is authorized. Preserving the actual QD-02 discrepancy
avoids changing a target after model-output inspection.

**Alternatives considered:**

- Rewrite the rejected QD-02 answer to five minutes — rejected because it
  would overwrite immutable reviewed training evidence to match an observed
  candidate.
- Treat the remediation adapters as corrected scientific warm starts —
  rejected because D-038 classifies them as engineering-only and the failed
  candidate has already been inspected.
- Open the final-test artifact to recompute its digest — rejected because D-038
  already records the custody digest and this gate prohibits first access.
- Authorize science when the packet is generated — rejected because automation
  cannot substitute for the required versioned human review.

**Consequences:** Engineering diagnostics may proceed and retain honest
failures, but no result can be used in a paper comparison, scientific warm
start, or final method selection. The remaining scientific authorization gate
is a human decision bound to the exact packet and protocol hashes. Any later
protocol version must record whether validation or final-test data had been
inspected.

**Validation or revisit trigger:** Revisit if an immutable human approval is
recorded, any bound input hash changes, a protected split is opened by an
engineering command, a preference margin moves in the wrong direction, fixed
reference storage changes, or a future run proposes a different budget,
selection rule, or warm-start source.

## D-040 — Retain 015G diagnostic outcomes and leave scientific launch closed

**Status:** Accepted
**Date:** 2026-07-18
**Owners:** analyst-vpaklatzis-01, Codex

**Context:** D-039 authorized engineering-only preference, ordinary-DPO,
native, and preservation diagnostics. Those diagnostics are now observed. The
repository must distinguish successful mechanics from model behavior and must
not use inspected train-family outputs to select the scientific experiment.

**Decision:** Retain every 015G run under its original run ID and bind all files
in `issue-015-pre-experiment-gates-v1`. The corrected ordinary-DPO branch
completed one optimizer step from the corrected common SFT source; its fixed
reference remained unchanged, its adapter saved/reloaded, and its one raw-first
candidate parsed and executed once through native Kusto under the frozen
`1/0/0/768` budget.

Accept the QD-02 one-step, QD-02 one-pair-overfit, and all-nine-row-overfit
diagnostics as engineering evidence that the oriented, completion-masked loss
can increase the measured chosen-minus-rejected margins and survive checkpoint
reload. Retain the strict six-row contextual one-step run as failed because one
QD-01 preservation margin decreased by `0.5341033935546875`; do not weaken the
per-pair check or retune after observing it.

Retain all 24 equal-budget preservation outcomes. They receive zero
preservation and behavioral credit: native execution, where present, does not
substitute for exact preservation or required abstention. Treat this matrix as
an inspected engineering diagnostic only. It may not support a paper claim,
method ranking, hyperparameter choice, checkpoint selection, or warm start.

Keep all pre-remediation, remediation, and 015G adapters engineering-only,
scientific-comparison-ineligible, and warm-start-ineligible. Keep scientific
training unauthorized until a human decision references the exact
operational-projection packet SHA-256. Do not open the final-test artifact as
part of this decision.

**Rationale:** The ordinary smoke demonstrates a functioning fixed-reference
training/reload/native path. The failed contextual margin and zero-credit
preservation matrix are equally important evidence about current engineering
behavior. Preserving both prevents success-only reporting and prevents
train-family inspection from silently becoming model selection.

**Alternatives considered:**

- Award preservation credit to executable candidates — rejected because
  execution does not prove that a non-applicable query was preserved.
- Relax the margin gate after observing the QD-01 failure — rejected because
  that would change acceptance after inspection.
- Select the all-nine overfit checkpoint for science — rejected because it is
  deliberately disposable, overfit, and scientifically ineligible.
- Start multi-seed training before human review — rejected because the exact
  operational projection remains a review candidate.

**Consequences:** Pre-experiment engineering mechanics are complete and their
failures are visible. Scientific launch is still blocked by human review and
the preregistered authorization procedure. The exact QD-02 one-minute rejected
completion versus five-minute generated-candidate distinction remains an
explicit acceptance gap rather than a rewritten target.

**Validation or revisit trigger:** Revisit after an immutable human approval of
the exact review packet, if any protected split is opened, if any artifact hash
changes, or if a future protocol proposes using an engineering-only checkpoint
or these inspected diagnostic outcomes for selection.

## D-041 — Separate feedback-conditioned and feedback-free prompt contracts

**Status:** Accepted  
**Date:** 2026-07-18  
**Decision owner:** `analyst-vpaklatzis-01`  
**Decision timestamp:** `2026-07-18T18:04:02Z`

**Context:** The v1 operational-projection review packet preserved the approved
operational feedback but rendered raw scenario-family values, including
`hourly_batch_reporting_near_twin`,
`fleet_capacity_reporting_near_twin`, and
`ingestion_health_near_twin`. It also lacked an explicit contract explaining
why three compiled-transfer prompts contained no analyst feedback. Adding the
originating feedback to those rows would convert the intended feedback-free
transfer condition into an ordinary feedback-conditioned condition.

**Decision:** Reject the v1 packet as a historical review candidate without
editing its bytes. Adopt schema-v2 train prompts with two evaluator-only
contracts:

- `feedback_conditioned` requires exact source-bound `diagnosis`, operational
  critique, `apply_when`, `do_not_apply_when`, and `desired_changes`;
- `feedback_free_transfer` prohibits every analyst-feedback field and requires
  a neutral operational task plus observable and causal-time constraints.

Neither `prompt_contract` nor source scenario, split, mutation, fixture,
evidence, context-role, accepted-query, or expected-behavior metadata is
rendered to the model. Six selected prompts are feedback-conditioned and three
compiled-transfer prompts are feedback-free. Every selected prompt replaces
the rendered scenario family with a human-readable operational task. Structured
lint fails on contract mismatch, role-bearing task text, stale projection
bindings, evaluator identifiers, protected split language, or identical
model-visible prompts with incompatible targets.

Keep `pilot-scenario-family-split-v1` unchanged. QD-01, QD-02, and QD-10 occur
in train; QD-07 and QD-09 occur in validation; QD-05 occurs in test. Thus the
current held-out pilot measures cross-principle generalization. Feedback-free
within-principle transfer is represented in train supervision but is not a
held-out scientific outcome under this split version. Do not add QD-05, QD-07,
or QD-09 to train to alter that scope.

**Immutable evidence:**

- unchanged projection file SHA-256:
  `e104b61ea3685785fda62e2b2be4ed04c56ad0998848a3678e80fbef6f7dddab`;
- unchanged rejected v1 packet SHA-256:
  `9654de1fe8a879f4a4a85d2e422164312f0727f46cc33538e2b983faa8f83155`;
- successor train file SHA-256:
  `ef025936a25c267860a3512930f1370e0af4dda964b370d79f4567e634595323`
  and records SHA-256:
  `57c0d8cc2eb00bdebec12c127846fabb57398b787b54acaecda65b492f9db2c6`;
- projection-only review candidate SHA-256:
  `641eb558411a0a406bb71e990149ba5d6201e5bafb9f08eba32e7d5279145489`;
- successor prompt-review packet SHA-256:
  `5d8c7dfff3f752c098c6eabfcac64f4de2758b4f555356567c9c8c47bea46feb`;
- split-coverage matrix SHA-256:
  `707f3944bad2a6b5839bff77a246a7a0f37d00c3c426ebc81d44ec1ab185977b`;
- framework-input manifest SHA-256:
  `94408f08832714ef2556abe0cfd90756887471d1cb90e4561411d03486a60b4b`,
  binding rendered framework SHA-256
  `f50fd3dca07363316884cc9b0b315480c6d336e84a92b597368265d5b4a71d2a`;
- semantic diff SHA-256:
  `b1c963ba2a04e1f2b01e6278961a8c4ae5e6ad7e1a46328b5fdf30ad43a9b924`;
- preregistration candidate v2 SHA-256:
  `5ffadbf1e42eac4fc1d542ac8dcd3377c71183f1d7dcb64211485df1fbefb613`.

**Rationale:** A row-type-specific contract preserves the causal interpretation
of the transfer condition while allowing strict feedback completeness checks
where feedback is part of the method. Neutral operational tasks provide enough
task context without disclosing how a row was constructed. A separate
projection review and prompt-rendering review prevents prompt defects from
invalidating an otherwise unchanged feedback projection.

**Consequences:** The v1 packet remains byte-identical and is classified only
through a separate rejection sidecar. The projection itself remains unchanged.
All pre-remediation, remediation, and 015G adapters remain engineering-only,
scientific-comparison-ineligible, and warm-start-ineligible. No adapter was
trained for this decision, no validation selection occurred, and no final-test
artifact was opened. Scientific training remains blocked on versioned human
approval of both the projection-only candidate and the successor prompt packet,
followed by the v2 preregistration authorization procedure.

**Validation or revisit trigger:** Revisit if either review candidate changes,
the split policy changes, a rendered prompt contains a source role or protected
identifier, transfer feedback is added, conditioned feedback differs from its
projection hash, or a future protocol introduces a held-out within-principle
transfer partition.

## D-042 — Accept the Issue 015 operational-prompt successor through detached approvals

**Status:** Accepted  
**Date:** 2026-07-18  
**Decision owner:** `analyst-vpaklatzis-01`  
**Decision timestamp:** `2026-07-18T19:14:16Z`

**Context:** D-041 produced two immutable review candidates and kept their
human-review fields unfilled. The reviewer subsequently approved the exact
projection-only candidate and exact nine-prompt packet while expressly
withholding authorization for scientific training, final-test access, model
outputs, experiment results, and performance claims.

**Decision:** Record two detached, versioned approval sidecars rather than
editing either reviewed candidate. The projection approval binds candidate
SHA-256
`641eb558411a0a406bb71e990149ba5d6201e5bafb9f08eba32e7d5279145489`;
its approval file SHA-256 is
`a5aa00e2bd65ffa4f94fb0e036cd9c08e4b2d22d91156b9133940dfc7dc99055`
and approval-payload SHA-256 is
`7f6bde876eeb3bad3e7141e536ce41077746ae7b9a2a6b8e9e2a32cc99b6e4df`.
The prompt approval binds packet SHA-256
`5d8c7dfff3f752c098c6eabfcac64f4de2758b4f555356567c9c8c47bea46feb`;
its approval file SHA-256 is
`03028bbbd63f57e6d1a0be267435937d6c6aae8b54286cb746591d160227bf08`
and approval-payload SHA-256 is
`1ee3e56496416ff6b9a959522ce7be43b2c88c406ab2f896a951318f6030ba9b`.

The records preserve reviewer `analyst-vpaklatzis-01`, role `SOC Analyst`, and
the exact UTC timestamp above. No confidence value was supplied, so confidence
is stored as `null` with status `not_stated_in_approval`. Close 015H after the
validator confirms candidate and payload hashes, all reviewer attestations,
the frozen principle coverage, and explicit false science/final-test
authorizations.

**Rationale:** Detached records preserve immutable review custody and avoid
representing automation as having filled human fields. Explicitly preserving
the approval's narrow scope prevents prompt review from becoming implicit
experiment authorization.

**Alternatives considered:**

- Set the candidate status fields to accepted in place — rejected because it
  would change the exact reviewed bytes.
- Infer reviewer confidence from prior catalog reviews — rejected because this
  approval did not state confidence.
- Treat prompt approval as scientific launch authorization — rejected because
  the reviewer expressly excluded it.

**Consequences:** The Issue 015 operational-prompt successor is closed. All
existing adapters remain engineering-only and warm-start-ineligible. Candidate
count and reranking are governed next by Issue 016, after which a new exact
preregistration requires its own human approval.

**Validation or revisit trigger:** Revisit if either approval, reviewed
candidate, approval payload, coverage matrix, or reviewer scope changes.

## D-043 — Freeze best-of-four label-blind candidate selection for protocol review

**Status:** Accepted for engineering; scientific protocol approval pending  
**Date:** 2026-07-18  
**Owners:** analyst-vpaklatzis-01, Codex

**Context:** The historical D-023 controls use one candidate and no reranking.
Issue 016 requires multiple native candidate execution, a validity-first
selector, and an optional behavior-aware development variant without allowing
final-test labels to select an answer. Candidate count and selection alter the
inference protocol, so the prior preregistration candidate cannot authorize the
scientific run.

**Decision:** Preserve D-023 and add a separate best-of-four policy. For each
method, use candidate seeds `16001` through `16004`, zero provider retries,
zero repairs, a 768-token maximum, `temperature=0.2`, `top_p=0.95`, sampling
enabled, thinking disabled, and a 30-second correctness timeout. Record each
raw response before parsing or execution, execute every parsed non-abstaining
query, retain every failure, and create a detached selection record bound to
the complete run manifest.

The primary and final-test selector is `validity-first-label-blind-v1`. Its
complete lexicographic order is parse success, output-schema success, safe
disposition, static validity, native execution success, query availability,
then fewer pipe operators, non-empty lines, and characters, with candidate
number ascending as the final tie-breaker. It receives no result rows,
behavior score, hidden labels, or final-test labels. The separate
`validity-behavior-simplicity-development-v1` policy may add a hashed behavior
score only from train or validation evidence; it rejects test runs and test
evidence and is ineligible for final-test selection.

The immutable configuration file/semantic SHA-256 pairs are:

- generation:
  `62bf28a23d85120995374f40c39279211f7d91274ada6d828e37da5ff4e18bf7` /
  `aa2bb694056ec933274f7e929a74efa9050f0cd6e04e4d3e9940228676d68665`;
- label-blind selection:
  `944871a746c6b90985f5d168959be5f88242e62334f24767b69615fc41551f95` /
  `2b05c7dd0ab839f53c3d6962b87d427adc0892e2a3831867128a13fdba20e8b6`;
- behavior-aware development selection:
  `be906c6266409957604a3544db572bea3eacbe7d0b32df5f540b14001d28b5fa` /
  `183bdb9601bc5f0e2eb3a33d70afeb321aeb8327c83855c155777afd549b7259`.

Publish preregistration candidate v3 with file SHA-256
`cf43d4083b99717414c5b61bca0f7c76e17b5c406941aa42c126c54fa6ef009c`
and payload SHA-256
`b5032e17d5aebd0ebaed3dea4a36706f13021a3156a5b09b9a9de4cd1cd2cd30`.
It binds the Issue 015 detached approvals and Issue 016 source/config hashes,
retains `scientific_run_authorized=false` and `final_test_opened=false`, and
has one blocker: human approval of that exact post-Issue-016 candidate. The v2
candidate remains immutable but is superseded for launch review.

**Rationale:** A detached label-blind selector permits bounded candidate choice
without feeding native rows or benchmark labels back into inference. A
separate typed development selector makes any train/validation behavior use
visible and prevents an optional score from silently entering final-test
selection.

**Alternatives considered:**

- Modify the historical one-candidate config — rejected because it would
  invalidate prior engineering manifests.
- Use final-test interval credit to rerank — rejected as direct test leakage.
- Return native result rows to the model or selector — rejected because it
  changes the method and can expose evaluator behavior.
- Use native execution timing as a complexity signal — rejected because the
  emulator path is correctness-only, not a performance benchmark.

**Consequences:** Issue 016 engineering mechanics are implemented and natively
tested, but no scientific model generation, training, validation selection, or
final-test evaluation has occurred. Simplicity is only a deterministic
label-blind tie-breaker and may prefer a semantically weak executable query;
that risk must remain visible in evaluation rather than being corrected with
candidate-specific rules. Scientific launch remains blocked on approval of
the exact v3 preregistration.

**Validation or revisit trigger:** Revisit if candidate count, sampling,
ranking order, timeout, label access, method budget, split custody, or the v3
preregistration bytes change.

## D-044 — Adopt terminal-valid abstention neutrality and preregistration v4

**Status:** Accepted for engineering; scientific protocol approval pending
**Date:** 2026-07-19
**Owners:** analyst-vpaklatzis-01, Codex

**Context:** D-043 completed the Issue 016 engineering mechanics, but its v1
ranking makes query availability and non-abstention positive before the
simplicity tie-break. That structurally disadvantages a well-formed abstention,
despite the approved catalog containing a QD-07 abstention episode. D-043 also
retains the highest-ranked diagnostic candidate as selected when every
candidate fails. Preregistration v3 is therefore preserved but not approved.

**Decision:** Add version-2 terminal semantics without modifying v1 or any v3
artifact. A candidate is terminal-valid when it is either:

- a strict schema-valid non-abstention with a present query, successful static
  KQL validation, and successful native execution; or
- a strict schema-valid abstention with a non-empty reason and no query.

Both forms set `terminal_valid=true`. Non-abstention is not universally
rewarded. A mixed terminal-valid query/abstention set resolves by candidate
number ascending. Query complexity is used only when every terminal-valid
candidate is a query. If no candidate is terminal-valid, record
`abstain_no_terminal_valid_candidate`, null selected-candidate/query fields,
and `behavioral_credit_eligible=false`, while preserving all failed candidates
in deterministic diagnostic order.

The primary policy is `terminal-valid-label-blind-v2`. Its selector cannot
receive hidden labels, expected intervals, native result rows, accepted
canonical queries, evaluator tolerances, correction/spillover scores, or test
evidence. The separate behavior-aware policy remains train/validation
development tooling and is ineligible for scientific checkpoint selection,
early stopping, hyperparameter selection, and final-test candidate selection
unless a later preregistration explicitly changes that rule.

The immutable configuration file/semantic SHA-256 pairs are:

- generation:
  `ca084b415ba9b542d4b31a48956cb5e70ba847b37a7467c3a8d33c20b4a3b798` /
  `f180a4f0f0ce0faa93d443757242e734906a5cbf059482d946ca2f445d6a19f9`;
- terminal-valid label-blind selection:
  `c358942803899ef14afe4931ba4a46bf164927458a3126b710ff95877a3db496` /
  `7ea25937e503fa7ae77b84a95d1554742202f43574799322acc63fc106ab6dbe`;
- terminal-valid behavior-aware development selection:
  `cf27a323e2449b3b1fd3b873642eed82bc5a8b5adbf99ee943e692b078954078` /
  `9c89e9ae4bf3d8f63a2edb033cf0e58d69ae01154f91500c9849fa10928b92ab`.

Run one actual engineering-only preflight from clean commit
`06be01996db3eb369fd7832b4b8ac14a232666b1` and tree
`762fc5355f97891b434201952317defae622818c` using the exact base
`google/gemma-4-12B-it` model/tokenizer revision
`12ace6d648d72bd41519e140f1185f34d38c7e3d`, official chat-template hash
`ae53464bf3be25802b3a5b37def7fd89667067d7577049b3b2d74c4d8de4c6d4`,
thinking disabled, and frozen seeds/budget. Use only the approved first
feedback-conditioned train prompt and a query-visible rate-family-only Kusto
fixture. Do not load validation, final-test, or hidden-label artifacts and do
not compute behavioral credit.

The preflight completed. All four candidates parsed, passed static validation,
and executed once; all four emitted query SHA-256
`4fda180522944e1a2a05ae5f27eebf721de6f5c0a30d82056d358aa1d9ac52e4`.
The neutral query-only order selected candidate 1. This observed output is
engineering mechanics evidence, not behavioral correctness or research
performance. The detached preflight attestation has file/payload SHA-256
`8f1f9861844351866e6da3db0a93e7a76148a9722a97371853cdf1bedd7b7e03` /
`4a015171425666e4ff57d1502e011949c2feecac2014ea3df9f8a94d4021059e`.

Publish preregistration candidate v4 with file/payload SHA-256
`992894e88b699f7fb5e6bdcd32bb25e7e5969e572c64355a885f8149632ab035` /
`38ae90ea5ca8c13327429f7be97560b6bcf6f5a6b1556672d58eac573fe0cbde`.
The complete v3-to-v4 semantic diff has file/payload SHA-256
`99f3a45feb3f479624477da56caf06558d68535dd194a1b8fdb523a47a4a0be6` /
`2f6a5b9654c043e53697d786b9e03426995176d2e452f7f733120002542f3e7c`.
The unfilled review request has file/payload SHA-256
`0258c0ccaf6e0c8e4476e5a439439c797640d9df0231994c82917dfeec0e32d6` /
`589bcff3e8ec3d75bd365e0bdfa6a0eac26729a728f529bf68762ac890d47b48`.

Best-of-four label-blind selection is a common inference policy applied to
every model method. The pilot makes no causal claim about reranking itself.
Candidate 1, first terminal-valid, and selected label-blind references may be
reported post hoc from the same generated set without changing the primary
result.

**Rationale:** Terminal validity captures two safe operational endpoints
without turning response form into an implicit target. A run-level abstention
prevents failed KQL from being exposed as selected while preserving complete
diagnostics. The actual train-only preflight tests the pinned provider/native
stack without inspecting protected behavior or claiming performance.

**Alternatives considered:**

- Always prefer an executable query — rejected because it structurally
  penalizes the approved abstention behavior.
- Compare query complexity against abstention — rejected because abstention has
  no meaningful KQL complexity.
- Select the least-bad invalid candidate when all fail — rejected because it
  exposes invalid KQL as an operational output.
- Use behavior-aware development scores for checkpoint or final-test selection
  — rejected because that changes label custody and the scientific method.

**Consequences:** V3 and D-043 remain immutable historical engineering
evidence. V4 is the sole current preregistration review candidate but remains
`scientific_run_authorized=false`. No scientific adapter was trained, no
validation selection occurred, and the final test remains unopened. Human
approval must bind the exact v4 file and payload hashes; a later independent
two-person ceremony is still required before first final-test access.

**Validation or revisit trigger:** Revisit if terminal-validity definitions,
candidate count/seeds, retry/repair/token budget, response-form tie-breaking,
complexity scope, selector custody, behavior-aware prohibitions, model/provider
stack, common-inference interpretation, sensitivity policy, or final-test
opening procedure changes.

## D-045 — Complete Issue 016 run custody in preregistration v5

**Status:** Accepted for engineering; scientific protocol approval pending
**Date:** 2026-07-19
**Owners:** analyst-vpaklatzis-01, Codex

**Context:** D-044 corrected terminal validity and operational all-failure
selection, but candidate v4 did not enumerate every null selected-output field,
did not prohibit behavior-aware seed reporting or final-test
repair/replacement/substitution, and did not require first-class effective
candidate-count diagnostics. V4 and the completed Gemma preflight must remain
immutable. A same-seed GPU/model replay is not a reliable byte-level
reproducibility contract.

**Decision:** Preserve v4, its v3-to-v4 diff and review request, and all
preflight artifacts byte-for-byte. Add candidate v5 without changing the
model/tokenizer, split, projection/prompts, methods/objectives, metrics,
training or candidate seeds, generation budget, terminal validity, label-blind
order, validation selection, final-test ceremony, or common-inference claim.

When no candidate is terminal-valid, v5 requires
`abstain_no_terminal_valid_candidate`; null candidate ID, candidate number,
terminal kind, raw-response hash, query, and query hash; and no behavioral
credit eligibility. Every feature/raw reference and parse/schema/static/native
disposition remains available with terminal kinds, deterministic failed order,
and the highest-ranked diagnostic failure. A valid abstention remains a
selected candidate with no selected query.

Every scientific run and selection manifest must record the configured,
provider-response, raw-unique, parsed, query, query-unique, terminal-valid,
executable-query, abstention, and invalid counts; duplicate raw/query groups;
and candidate 1, first terminal-valid, and primary-selection identities. These
records bind candidate number, forwarded seed, request ID, and environment
identity but receive no hidden labels, expected intervals, native rows,
accepted queries, evaluator tolerances, behavior metrics, or test evidence.
They are neither prompt content nor selector input.

Adopt `behavior-aware-selector-use-custody-v1`, file/semantic SHA-256
`79b8738567fb1f16bca1dd0b198980d3af5047fd67175fc3e1f39c91f5cc348a` /
`6c36435e34b43585a8b6b30c0b8e3a47bb07289ec1098d85e5bef1ac007b33d3`.
It permits only train/validation engineering diagnostics and prohibits
final-test selection, scientific checkpoint selection, early stopping,
hyperparameter selection, reported-seed selection, preregistered-seed
suppression, final-test repair, final-test replacement, and post-hoc
final-test candidate substitution. All preregistered seeds must be reported.

The successor preflight-statistics attestation has file/payload SHA-256
`3b45979d5b02dbdfa541e67c62c6184ddf43f0cddc2fd9d1a068fbe58d7a3b24` /
`23896013389989bae7e80738ea3d3c04383a6c5673c8701c3134ac2b568160f9`;
its candidate-diagnostics payload SHA-256 is
`624ba4685e6ae48432d1448526edba921eafba26cabdbdc4c95e9418aa6bc55b`.
It was derived without invoking Gemma and records four provider responses,
four unique raw hashes, four parsed queries, one unique query hash, and four
terminal-valid executable queries. The identical KQL does not invalidate the
preflight.

Publish preregistration candidate v5 with file/payload SHA-256
`353e3d0bb501e2cad696e06f13bef03b12ea5136738e76e63202f54e2ba7d1c5` /
`5353aeb07be4ab11dbad064fcc1b49933dda773a5a78d344fd90241b980f7973`.
The complete v4-to-v5 semantic diff has file/payload SHA-256
`498a116ae8bf141865ba274c52e8a32f60e0434653125c9545a8f409ff644e9b` /
`457f408c7c26c3b8ea58aa1f5ce3a49ff8084974e34758bd108a95710e9f78ac`.
The unfilled review request has file/payload SHA-256
`a50d4f22a84a21435d28a6e386c21c1a827a030bc6b78cc42ded4b9679b8bad1` /
`42eba023faa8f5afa12e821e5c4e48c17c8b2d08fe7a4868e717d514f767e6c6`.

Stored raw/run/selection artifacts must reload byte-exactly and selection must
recompute exactly. Real GPU/model regeneration may be nondeterministic,
byte-identical regeneration is not an approval criterion, and regenerated
outputs cannot replace the original outputs used for scientific evaluation.
No real-model replay was performed for v5.

**Rationale:** Separating descriptive custody from selection exposes the
effective semantic candidate count without feeding benchmark behavior into
inference. Explicit run-level nulls prevent invalid KQL from escaping as an
operational selection. Artifact replay is testable without making a false
claim about GPU generation determinism.

**Alternatives considered:**

- Edit v4 or its preflight artifacts — rejected because it would break
  historical custody.
- Rerun Gemma solely to populate diagnostics — rejected because all required
  statistics are derivable from immutable stored outputs.
- Require same-seed raw hashes from a real-model replay — rejected because GPU
  generation may be nondeterministic and originals must remain authoritative.
- Use diagnostics as ranking features — rejected because they are descriptive
  custody, not a new inference policy.

**Consequences:** Issue 016 engineering and v5 artifact generation are
complete, but scientific training remains unauthorized until a detached human
approval binds the exact v5 file and payload hashes. That approval does not
open the final test; the separate two-person first-open ceremony remains
required. All existing preflight outputs remain engineering-only and
warm-start-ineligible.

**Validation or revisit trigger:** Revisit if any frozen scientific setting,
candidate diagnostics field, all-failed null, selector prohibited use,
artifact-replay requirement, or final-test ceremony changes.

## D-046 — Approve preregistration v5 through a detached human record

**Status:** Accepted
**Date:** 2026-07-19
**Human reviewer:** `analyst-vpaklatzis-01` (SOC Analyst)
**Approval timestamp:** `2026-07-19T02:18:20Z`

**Context:** D-045 published an immutable protocol-complete candidate and left
scientific training blocked on exact human approval. The reviewer inspected
candidate v5, its complete 20-change semantic diff, its unfilled review
request, and the successor preflight-statistics attestation. The reviewed
files reside in clean source commit
`64393dc5b2b15f7e9e93aa013b76aaaebce0cd93`, Git tree
`d86a3f2713bff6bc11620d4890ead8d648a9b509`.

**Decision:** Approve candidate v5 as the frozen scientific protocol for the
small held-out cross-principle KQL pilot. Record the decision in detached
sidecar
`experiments/preregistration/pilot-scientific-protocol-candidate-v5-approval-v1.json`,
file/payload SHA-256
`03ac9323e31b6285a229718863bc3e92c3e2385af338a35a6795327d338febe0` /
`b2ccbe882283b1b965214820fb9bebdd714e4093e03c5760132eb592826bf5da`.
Do not edit the candidate, diff, review request, successor attestation, v4, or
historical preflight artifacts.

The detached record binds:

- candidate v5 file/payload SHA-256
  `353e3d0bb501e2cad696e06f13bef03b12ea5136738e76e63202f54e2ba7d1c5` /
  `5353aeb07be4ab11dbad064fcc1b49933dda773a5a78d344fd90241b980f7973`;
- v4-to-v5 diff file/payload SHA-256
  `498a116ae8bf141865ba274c52e8a32f60e0434653125c9545a8f409ff644e9b` /
  `457f408c7c26c3b8ea58aa1f5ce3a49ff8084974e34758bd108a95710e9f78ac`;
- successor statistics file/payload SHA-256
  `3b45979d5b02dbdfa541e67c62c6184ddf43f0cddc2fd9d1a068fbe58d7a3b24` /
  `23896013389989bae7e80738ea3d3c04383a6c5673c8701c3134ac2b568160f9`;
- v5 review-request file/payload SHA-256
  `a50d4f22a84a21435d28a6e386c21c1a827a030bc6b78cc42ded4b9679b8bad1` /
  `42eba023faa8f5afa12e821e5c4e48c17c8b2d08fe7a4868e717d514f767e6c6`;
- the reviewer identity, timestamp, reviewed source commit, and Git tree.

The approval becomes effective only when the exact sidecar is committed and
the fail-closed validator confirms both its custody bindings and a clean
worktree. At that point scientific training under v5 is authorized. Final-test
access and performance claims remain unauthorized. First final-test access
still requires the separately preregistered two-person opening ceremony.

**Rationale:** A detached decision preserves the exact reviewed candidate and
keeps human approval distinct from automation. Binding the source commit and
Git tree proves which artifact bytes were reviewed. Requiring the approval
record itself at `HEAD` prevents an uncommitted local file from opening the
scientific-training gate.

**Alternatives considered:**

- Set `scientific_run_authorized=true` inside candidate v5 — rejected because
  it would alter the signed artifact.
- Fill the review request in place — rejected because the request is an
  immutable reviewed input.
- Treat approval as final-test authorization — rejected because final-test
  opening has a separate two-person custody procedure.
- Record reviewer confidence — rejected because the approval supplied no
  confidence value.

**Consequences:** Issue 016's preregistration-review gate closes when the
detached record is committed and validates. Scientific training may then begin
under the exact v5 settings, while all preregistered seeds, descriptive
candidate custody, and prohibited selector uses remain mandatory. The pilot
still trains on QD-01/QD-02/QD-10, validates on QD-07/QD-09, and reserves
QD-05 as its sole unopened final-test principle. V4 remains unapproved.

**Validation or revisit trigger:** Revoke the gate and require a successor
approval if any bound file or payload hash, reviewed commit/tree, reviewer
identity, frozen setting, split, selector rule, generation budget, or
final-test ceremony changes.

## ADR template

```markdown
## D-XXX — <Decision title>

**Status:** Proposed | Accepted | Superseded | Rejected  
**Date:** YYYY-MM-DD  
**Owners:** ...

**Context:**

Describe the problem and constraints.

**Decision:**

State the decision clearly.

**Rationale:**

Explain why this option was selected.

**Alternatives considered:**

- Option A — reason rejected.
- Option B — reason rejected.

**Consequences:**

List positive and negative consequences.

**Validation or revisit trigger:**

State what evidence would cause the decision to be revisited.
```
