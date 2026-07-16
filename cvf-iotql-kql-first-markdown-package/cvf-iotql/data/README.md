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
