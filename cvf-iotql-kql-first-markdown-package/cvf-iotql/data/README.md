# Local data directories

The deterministic pilot generator writes query-visible synthetic telemetry,
device context, state schedules, and public manifests under `generated/`. It
writes hidden anomaly labels, the resolved anomaly configuration, and private
provenance under the physically separate `labels/` tree. Only `generated/` is
mounted into the local Kusto emulator; `labels/` must never be mounted or
ingested.

Generated contents are ignored by default. Re-running the same committed
configuration and seed must reproduce the telemetry and label content hashes;
the generation timestamp in manifests is runtime provenance and is not part of
those content hashes.

Schema artifacts owned by later issues will live under `schemas/`.

`annotations/` contains small, committed, versioned feedback records. The
canonical `pilot-feedback-review-candidate-v2.json` contains seven episodes
across six mutation families: six correction drafts and one QD-07 abstention
draft. The rejected `pilot-feedback-drafts-v1.json` is retained as the hashed
source artifact, not as the canonical review target. Structured coverage
metadata lists QD-01, QD-02, QD-05, QD-07, QD-09, and QD-10 as represented and
lists QD-08 as explicitly deferred to issue 022 under the human-approved
decision `adr-defer-qd-08-v1`.

The v2 records add hashed active contexts and hashed native-evidence references
while preserving each v1 `llm_draft` provenance record, `0.4` confidence, and
`needs_human_review` status. Private label IDs and anomaly boundaries remain
outside query-visible artifacts and Kusto. The immutable candidate keeps empty
review arrays. `pilot-feedback-review-state-v2-r1.json` derives from that exact
candidate and appends one human review by `analyst-vpaklatzis-01`; it does not
change any episode body, provenance, confidence, or status.
`pilot-feedback-review-state-v2-r2.json` derives from r1 and appends the
independent acceptance by `analyst-dkoutras-01`. The two-review gate is now
satisfied for all seven episodes. Approval of the QD-08 deferral remains
separate, and no QD-08 feedback or
training record may be generated before issue 022 completes its native
behavioral oracle and human annotation review. Run
`make PYTHON=.venv/bin/python validate-feedback` to check the machine-quality
and release gates against the current review state.

`compiled/` is the ignored local output root for Issue 010. Running
`make PYTHON=.venv/bin/python compile-feedback` writes deterministic
`records.jsonl` and `manifest.json` under a dataset-ID directory. The manifest
records source catalog and policy hashes, the frozen scenario-family split,
requested mutation resolutions (including the QD-08 deferral), the exact
records hash, and counts by record type, scenario, mutation, and split.
Compiled records retain source feedback, draft and human-review provenance, and
opaque native-evidence bindings as metadata; model-visible prompts exclude
private evaluator evidence and hidden labels. These artifacts are compiler
outputs, not model-training or experimental results.
