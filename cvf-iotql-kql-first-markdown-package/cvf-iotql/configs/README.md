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
single-candidate selection rule. It contains no provider endpoint, credential,
or model checkpoint location.

The remaining subdirectories reserve configuration boundaries described in
`docs/ENGINEERING_PLAN.md`. They intentionally contain no concrete model
provider or training configuration yet; the owning backlog issues will define
those schemas.
