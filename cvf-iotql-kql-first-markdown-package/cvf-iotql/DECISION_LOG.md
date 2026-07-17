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
