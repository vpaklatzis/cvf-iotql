# Project Brief: CVF-IoTQL

**Working title:** Contextual Verbal Feedback for IoT Time-Series Query Refinement  
**Short name:** CVF-IoTQL  
**Primary backend:** Azure Data Explorer KQL  
**Replication backend:** Splunk SPL, after the KQL study is stable  
**Research posture:** Defensive, synthetic-data-first, human-supervised

## 1. Problem statement

IoT and cyber-physical time-series queries are often wrong in ways that are syntactically valid but operationally dangerous. Typical failures include:

- Aggregating an entire fleet instead of evaluating each device.
- Using a time bin too coarse to observe a short attack.
- Treating missing measurements as real zeros.
- Ignoring operating state, maintenance windows, or device class.
- Applying one device's threshold to unrelated equipment.
- Building a baseline with future observations.
- Using ingestion time instead of device event time.
- Joining streams in a way that multiplies rows and alert counts.

Analysts can usually explain these failures in natural language, but the correction is conditional. A comment such as “ignore high temperature during sterilization” is unsafe unless it also states that the exception applies only to sterilizers in the sterilization state and must not suppress high temperature during cooling.

The project investigates whether those critiques can become reusable parameter updates rather than remaining one-off prompt instructions.

## 2. Central research question

> Can an LLM learn context-conditioned temporal-analysis principles from analyst critiques, express those principles as executable KQL, and avoid applying device-, state-, and environment-specific corrections where they do not belong?

## 3. Core hypothesis

A model adapted with both applicable and non-applicable examples will achieve:

1. Higher correction success on unseen related query-refinement tasks than a frozen model.
2. Better transfer than prompt-only feedback when the original critique is absent.
3. Lower spillover harm than corrected-query SFT or ordinary DPO.
4. Better executable-query quality when candidates are grounded by deterministic Kusto execution.

## 4. Proposed contribution

A strong project should contribute four artifacts:

1. **A contextual analyst-feedback schema** that records diagnosis, applicability, non-applicability, evidence, confidence, and provenance.
2. **A feedback compiler** that converts one critique into corrected, rejected, transfer, and preservation examples.
3. **A counterfactual IoT benchmark** containing matched contexts where a correction applies in one case but not another.
4. **A verifier-grounded evaluation harness** that executes native KQL and scores anomaly points and intervals against hidden ground truth.

The contribution is not “fine-tune an LLM on KQL.” It is:

> Teach a model to apply a temporal correction under the right conditions and preserve behavior everywhere else.

## 5. Primary task

Given:

- A telemetry schema.
- Device and site context.
- A defective KQL query.
- Query execution evidence.
- An analyst critique.

Generate:

- A corrected executable KQL query.
- A concise change summary.
- An applicability rationale.
- An abstention signal when required context is absent.

Formally:

\[
Q^* = f_\theta(Q_0, S, C, E, F)
\]

Where:

- \(Q_0\): defective query.
- \(S\): schema.
- \(C\): operational context.
- \(E\): execution evidence.
- \(F\): verbal feedback.
- \(Q^*\): corrected query.

## 6. Cybersecurity orientation

The primary benchmark should emphasize **cyber-physical security analytics**, including:

- Compromised devices publishing at anomalous rates.
- Abnormal command or actuator frequency.
- Unauthorized or unexpected setpoint changes.
- Device heartbeat disruption.
- Sensor–actuator inconsistency.
- Operational values that are normal in one machine state but suspicious in another.
- Maintenance exceptions that must remain tightly scoped.

Pure predictive maintenance can be used as an adjacent control task, but it should not replace the security framing.

## 7. Initial scope

### In scope

- Native KQL query refinement.
- Long-format IoT telemetry.
- State-aware and device-aware time-series analysis.
- Synthetic normal behavior and injected anomaly intervals.
- Query execution in the Kusto emulator for correctness testing.
- Causal replay as the primary detection setting: candidate queries may use only data available by the decision time.
- Prompt-only, RAG, SFT, standard preference, and contextual preference baselines.
- Reversible LoRA or QLoRA adapters.
- Human-authored or human-reviewed verbal feedback.
- SPL replication after the KQL experiment is frozen.

### Out of scope for the initial study

- Live industrial control systems.
- Autonomous containment or actuation.
- Production credentials or private customer telemetry.
- Full online continual learning from every comment.
- PPO, GRPO, or another policy-gradient method.
- Performance benchmarking on the Kusto emulator.
- A backend-neutral query language.
- Simultaneous KQL and SPL implementation before the KQL evaluator is stable.

## 8. Initial scenario families

The minimum viable benchmark contains three families:

1. **State-dependent temperature anomaly** — a value is normal in one operating state and suspicious in another.
2. **Per-device anomaly hidden by fleet aggregation** — an individual device deviates while the fleet average remains normal.
3. **Missing telemetry versus true zero** — an outage is incorrectly imputed as a physical zero measurement.

The substantive study should later add:

4. Maintenance-window contextualization.
5. Message-rate or command-rate anomaly.
6. Sensor–actuator inconsistency.

See [`docs/SCENARIO_CATALOG.md`](docs/SCENARIO_CATALOG.md).

## 9. Required baselines

The project cannot claim that parameter updates are necessary unless it compares against:

- Frozen zero-shot or few-shot generation.
- Prompt-only current feedback.
- RAG over prior analyst critiques.
- Corrected-query SFT.
- Ordinary preference optimization.
- Contextual preference optimization.
- Contextual preference optimization plus preservation examples.
- Optional candidate execution and reranking.

## 10. Co-primary outcomes

### Correction Gain

Improvement in correct behavior on applicable cases after adaptation.

\[
\text{Correction Gain} = P(\text{correct after}) - P(\text{correct before})
\]

### Spillover Harm

The probability that the adaptation causes an incorrect change on a matched non-applicable context.

\[
\text{Spillover Harm} = P(\text{incorrect change on non-applicable cases})
\]

A method is not successful merely because it follows feedback aggressively. It must improve applicable cases without importing the correction into unsafe near twins.

## 11. Hard success gates

A substantive model-training experiment should not begin until:

- The Kusto harness executes handwritten KQL deterministically.
- The evaluator enforces an explicit analysis cutoff so primary results do not use future observations.
- The scenario generator produces stable hashes from fixed seeds.
- Query-visible telemetry and hidden labels are stored separately.
- Every mutation has a known diagnosis.
- Every training episode has an applicable and non-applicable counterpart.
- Invalid or non-executable queries receive no behavioral credit.
- The split is grouped by scenario family or source template, not by individual row.

## 12. Pilot success criteria

The pilot should demonstrate all of the following:

- At least 95% query parse and execution success for generated candidates after any allowed repair loop.
- A measurable correction gain over the frozen baseline.
- No unacceptable increase in spillover relative to prompt-only or RAG.
- Stable direction of effect across at least three training seeds.
- Reproduction from a clean checkout and a recorded experiment manifest.
- No use of the emulator as a performance benchmark.

Thresholds for “measurable” and “unacceptable” must be frozen after the smoke study and before final evaluation.

## 13. Deliverables

### Research deliverables

- Dataset and annotation specification.
- Synthetic scenario generator.
- Counterfactual benchmark.
- Model-training records.
- Evaluation report with applicable and non-applicable results.
- Failure taxonomy and negative findings.

### Engineering deliverables

- Kusto emulator harness.
- Typed Python domain models.
- KQL execution adapter.
- Hidden-label evaluator.
- Mutation engine.
- Baseline and adaptation interfaces.
- Experiment manifests and reproducibility scripts.

### Documentation deliverables

- Dataset card.
- Model or adapter card.
- Threat model.
- Reproduction guide.
- Decision log.

## 14. Main risks

| Risk | Consequence | Primary control |
|---|---|---|
| Synthetic-to-real gap | Inflated apparent utility | Later expert-authored or sanitized laboratory validation |
| Template leakage | Memorization masquerades as transfer | Grouped and scenario-family holdouts |
| Overgeneralization | Unsafe suppression or thresholds | Non-applicable twins and preservation loss |
| Query hallucination | Valid-looking but non-executable KQL | Native execution and strict output schema |
| Temporal leakage | Unrealistically strong anomaly detection | Causal query checks and future-data mutations |
| Reward hacking | Persuasive rationale without correct behavior | Deterministic execution metrics |
| Feedback poisoning | Learned unsafe exemptions | Provenance, review, batch updates, poisoning tests |
| Privacy leakage | Exposure of operational details | Synthetic-first data and de-identification |
| Backend lock-in | Findings limited to KQL | Later SPL replication |
| Metric shopping | Unreliable conclusions | Frozen protocol and co-primary metrics |

## 15. Research terminology

Use these labels consistently:

- **Contextual verbal feedback:** Natural-language correction with explicit scope and counter-scope.
- **Immediate correction:** The model sees the current critique in the prompt.
- **Feedback transfer:** The model must apply a learned principle without seeing the original critique.
- **Preservation:** The model leaves non-applicable behavior unchanged.
- **Spillover:** A learned correction is imported into the wrong context.
- **Verifier-grounded:** Query syntax and behavior are checked by execution rather than an LLM judge alone.
- **RLVF-inspired:** Acceptable description for the broad project.
- **Reinforcement learning:** Reserve this term for an explicit policy-optimization stage with a defined reward and sequential interaction.

## 16. Decision owner placeholders

Complete these before implementation:

```text
Principal investigator:
Security/OT reviewer:
KQL reviewer:
Data-governance reviewer:
Repository owner:
Compute owner:
```
