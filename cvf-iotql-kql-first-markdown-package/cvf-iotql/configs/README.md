# Configuration

`default.toml` contains repository-wide synthetic-only settings and no endpoint
or credential fields. `backends/kusto.toml` contains the active loopback-only
emulator endpoint, request limits, and committed harness paths.
`scenarios/pilot.toml` contains all content-affecting parameters and the root
seed for the deterministic synthetic pilot generator.

The remaining subdirectories reserve configuration boundaries described in
`docs/ENGINEERING_PLAN.md`. They intentionally contain no model, training, or
evaluation configuration yet; the owning backlog issues will define those
schemas.
