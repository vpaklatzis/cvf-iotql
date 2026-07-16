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

**Status:** Proposed  
**Date:** 2026-07-16

**Decision:** Require analysts to author `apply_when` and `do_not_apply_when` rather than extracting them automatically with another LLM.

**Rationale:** This isolates the learning method from an additional extraction-error source.

**Open question:** A later study may evaluate automated feedback structuring.

## D-012 — Use causal replay for primary detection results

**Status:** Accepted  
**Date:** 2026-07-16

**Decision:** The primary benchmark evaluates queries in causal replay. Each decision window has an explicit `analysis_end` cutoff, and candidate queries may access only telemetry with `EventTime <= analysis_end`. Retrospective full-series analysis, if included, is reported separately.

**Rationale:** Full-series decomposition can allow future observations to influence an earlier anomaly decision, inflating security-detection performance.

**Consequences:** The harness must support replay checkpoints or equivalent cutoff-safe execution, and the evaluator must audit query time bounds.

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
