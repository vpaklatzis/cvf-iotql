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
current pilot catalog contains seven episodes across six mutation families:
six correction drafts and one QD-07 abstention draft. Structured coverage
metadata lists QD-01, QD-02, QD-05, QD-07, QD-09, and QD-10 as implemented in
the catalog and lists QD-08 as explicitly deferred to issue 022 under the
human-approved decision `adr-defer-qd-08-v1`. This declaration prevents an
absent mutation from being interpreted as implemented.

The records reference only public mutation, canonical-query, and
contextual-case IDs; private label IDs and anomaly boundaries remain under the
ignored `labels/` tree. The seven episode drafts are not human-approved or
training eligible. Approval of the QD-08 deferral is not approval of those
drafts, and no QD-08 feedback or training record may be generated before issue
022 completes its native behavioral oracle and human annotation review. Run
`make PYTHON=.venv/bin/python validate-feedback` to check the machine-quality
gate.
