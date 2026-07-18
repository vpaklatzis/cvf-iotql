# Configuration

`default.toml` contains repository-wide synthetic-only settings and no endpoint
or credential fields. `backends/kusto.toml` contains the active loopback-only
emulator endpoint, request limits, and committed harness paths.
`scenarios/pilot.toml` contains all content-affecting parameters and the root
seed for the deterministic synthetic pilot generator.
`evaluation/pilot.toml` freezes validity-first causal and interval evaluation
semantics. `feedback/pilot.toml` freezes annotation confidence, human
authorship, independent review, preservation-case, abstention, and adjudication
gates.
`feedback/compiler-pilot.toml` pins the reviewed compiler inputs and protected
scenario-family split. `baselines/pilot.toml` freezes the Issue 011 paired
frozen/prompt-only generation budget, response schema, no-repair policy, and
single-candidate selection rule. `baselines/pilot-rerank-v1.toml` is the
separate Issue 016 best-of-four engineering policy; it does not modify the
historical one-candidate budget. The two `evaluation/candidate-reranking-*.toml`
files separate the final-test-safe label-blind selector from the
train/validation-only behavior-aware development variant. The files under
`training/` pin the Issue 013 Gemma SFT profiles.
`training/gemma4_12b_sft_frozen.toml` records hashes and repository-relative
ignored paths for the gate-qualified local engineering checkpoint; it contains
no model weights, provider endpoint, or credential.

Other configuration boundaries remain owned by their corresponding backlog
issues as described in `docs/ENGINEERING_PLAN.md`.
