# Codex Execution Plans for CVF-IoTQL

This document defines the required format for an execution plan, called an **ExecPlan**. Use an ExecPlan for work that spans multiple files, changes an interface or schema, affects research validity, requires more than one implementation phase, or is likely to take more than a short focused edit.

An ExecPlan must be understandable to a contributor who has only the current repository and the plan itself. Do not assume access to prior chat history.

## When an ExecPlan is required

Create or update an ExecPlan for:

- A milestone in `BACKLOG.md`.
- Kusto emulator setup or changes.
- Domain-schema changes.
- Scenario-oracle changes.
- Hidden-label or split changes.
- New query mutations.
- Metric or evaluator changes.
- Baseline or model-training implementations.
- Cross-backend SPL replication.
- Significant refactors or dependency changes.

A small documentation correction or isolated test fix may not need one.

## Plan location and naming

Store active plans under:

```text
plans/<issue-id>-<short-name>.md
```

Examples:

```text
plans/002-kusto-harness.md
plans/004-anomaly-injection.md
plans/011-contextual-adaptation.md
```

Keep completed plans in the same directory. Mark their status as `Completed` and summarize outcomes.

## ExecPlan rules

An ExecPlan must:

- Be self-contained.
- Define observable behavior, not only internal code changes.
- State research-integrity risks.
- Include exact validation commands that will exist at completion.
- Track progress with timestamps or dated entries.
- Record material decisions and alternatives.
- Record discoveries that change the approach.
- Explain partial completion honestly.
- Distinguish planned results from measured results.

An ExecPlan must not:

- Claim tests or experiments succeeded before they run.
- Hide failed attempts.
- change primary outcomes without an explicit protocol amendment.
- Treat an LLM-generated expected output as ground truth without independent validation.
- use vague completion criteria such as “works correctly.”

## Required plan sections

### 1. Title and status

```text
Title:
Issue or milestone:
Status: Draft | Active | Blocked | Completed
Owner:
Created:
Last updated:
```

### 2. Purpose and user-visible outcome

Explain what capability will exist when the plan is complete. Describe how a researcher can observe or invoke it.

### 3. Background and repository context

Identify relevant files, interfaces, decisions, schemas, and constraints. Define any non-obvious terms.

### 4. Scope and non-goals

State what the plan includes and explicitly excludes.

### 5. Research-integrity and safety analysis

Address, where relevant:

- Hidden-label exposure.
- Split leakage.
- Time leakage.
- Synthetic-data provenance.
- Unsafe live-system interaction.
- Emulator limitations.
- Reproducibility metadata.
- Feedback poisoning or overgeneralization.

### 6. Proposed design

Describe data flow, interfaces, invariants, and failure handling. Include examples when useful.

### 7. Implementation sequence

Break the work into coherent steps. For each step, identify:

- Files or modules affected.
- Behavior added or changed.
- Tests added.
- Exit condition.

### 8. Validation plan

List exact commands and expected observable outcomes. Include unit, integration, data, and research checks as appropriate.

### 9. Progress

Maintain a checklist and update it while working:

```markdown
- [x] 2026-07-16: Defined the backend interface.
- [ ] Implement management-command execution.
- [ ] Add clean-container integration test.
```

### 10. Discoveries and surprises

Record unexpected emulator behavior, schema constraints, failed approaches, or evidence that changes the design.

### 11. Decision log

Record each material decision with rationale and alternatives. Link to `DECISION_LOG.md` when an ADR is warranted.

### 12. Outcomes and retrospective

At completion, summarize:

- What was delivered.
- What changed from the original plan.
- Validation evidence.
- Remaining limitations.
- Follow-up issues.

## ExecPlan template

Copy the template below into `plans/<issue-id>-<short-name>.md`.

````markdown
# <Title>

**Issue or milestone:** <ID>  
**Status:** Draft  
**Owner:** <name or agent>  
**Created:** <YYYY-MM-DD>  
**Last updated:** <YYYY-MM-DD>

## Purpose and user-visible outcome

Describe the capability and how it will be observed.

## Background and repository context

List relevant files, interfaces, schemas, and prior decisions.

## Scope

- ...

## Non-goals

- ...

## Research-integrity and safety analysis

- Hidden-label exposure risk:
- Split leakage risk:
- Temporal leakage risk:
- Live-system risk:
- Reproducibility requirements:

## Proposed design

Describe components, data flow, invariants, and failure modes.

## Implementation sequence

### Step 1 — <name>

Files:

- `path/to/file.py`

Behavior:

- ...

Tests:

- ...

Exit condition:

- ...

### Step 2 — <name>

...

## Validation plan

```bash
make format-check
make lint
make typecheck
make test
```

Expected observable outcomes:

- ...

## Progress

- [ ] <dated task>

## Discoveries and surprises

- None yet.

## Decision log

- <date>: <decision and rationale>

## Outcomes and retrospective

Complete this section before marking the plan completed.
````

## Protocol amendments

A change to any of the following requires a separate protocol-amendment entry in the ExecPlan and `DECISION_LOG.md`:

- Co-primary metric.
- Final test split.
- Dataset inclusion or exclusion rule.
- Number of generation attempts.
- Candidate-selection procedure.
- Main model comparison.
- Statistical test.
- Go/no-go threshold.

The amendment must state whether final test results had already been inspected.
