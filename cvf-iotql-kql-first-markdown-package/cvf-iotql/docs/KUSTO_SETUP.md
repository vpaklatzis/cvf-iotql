# Kusto Emulator Setup for Local Development

This document covers the intended local correctness-test environment. It is not a production deployment guide.

## 1. Supported use

Use the Azure Data Explorer Kusto emulator for:

- Local KQL development.
- Automated correctness tests.
- Schema and ingestion tests.
- Reproducible end-to-end smoke tests.

Do not use it for:

- Production workloads.
- Security-boundary testing.
- Authentication or authorization testing.
- Managed ingestion testing.
- Azure Data Explorer performance benchmarking.

Microsoft documents that the emulator has a different performance profile and that its license terms prohibit benchmark tests.

## 2. Prerequisites

Current Microsoft documentation lists:

- Windows 11, supported Windows Server versions, or a Linux distribution supporting Docker Client for Linux.
- An x86 processor supporting SSE4.2 and AVX2.
- At least 2 GB RAM, with 4 GB or more recommended.
- Docker.

ARM processors are not supported by the emulator image. On an ARM-based workstation, use a compatible x86_64 host or VM rather than assuming emulation will be reliable.

## 3. License acceptance

The container requires:

```text
ACCEPT_EULA=Y
```

Set this only after reviewing and accepting the Microsoft Software License Terms referenced by the official installation documentation.

## 3.1 Repository harness

The committed harness never records license acceptance. After reviewing the
terms, accept them explicitly in the current shell:

```bash
export ACCEPT_KUSTO_EULA=Y
```

Available commands are:

```bash
make kusto-health      # read-only .show cluster check
make kusto-up          # prerequisite check, start, and wait for health
make kusto-initialize  # initialize the configured development database
make smoke-kusto       # disposable exact-count correctness workflow
make kusto-down        # stop the repository Compose service
make test-integration  # marked native integration test
```

`make smoke-kusto` first connects to an already healthy endpoint when one is
available. Otherwise it checks x86_64/amd64 architecture, SSE4.2 and AVX2,
Docker, Compose, daemon access, and explicit EULA acceptance before startup. It
then creates a random disposable database, initializes schema from
`scripts/kusto/`, ingests the committed synthetic CSV, verifies exact total and
causally bounded counts, and detaches the database. A container started by the
target is stopped and its named volume is removed in cleanup.

Configuration lives in `configs/backends/kusto.toml`. The endpoint validator
accepts only loopback HTTP. `docker-compose.yml` publishes
`127.0.0.1:8080`, mounts `tests/fixtures/kusto` and `data/generated` read-only,
and does not mount `data/labels`.

The Compose default is pinned to the x86_64 image digest validated on
2026-07-16:

```text
mcr.microsoft.com/azuredataexplorer/kustainer-linux@sha256:38caa54fe4e322abd593545ad2f84fa4d1bd7964d7c59067da7be17c4e7a567c
```

Set `KUSTO_IMAGE` only to test an intentional image update, then rerun all unit
and native integration checks and record the new digest in the issue ExecPlan.

Unit tests use fake HTTP transports and process-independent lifecycle checks;
`make test` neither starts Docker nor contacts Kusto. Native tests carry both
the `integration` and `kusto` pytest markers.

The harness applies an explicit socket and server timeout to every query.
Causal execution supplies UTC `analysis_start` and `analysis_end` parameters
and shadows `IoTTelemetry` with a view filtered through
`analysis_start <= EventTime < analysis_end` and
`IngestionTime <= analysis_end`. Issue 009's committed native perturbation
evidence verifies that post-cutoff arrivals do not change the causal result
while a retrospective control does change.

Expected prerequisite failures are actionable: missing Docker, an unavailable
daemon or Compose plugin, unsupported architecture/CPU flags, unavailable
endpoint, and absent EULA acceptance are reported separately.

If Docker reports that `docker-credential-desktop` or another configured
credential helper is missing, repair `~/.docker/config.json` through the normal
Docker tooling or select a valid temporary `DOCKER_CONFIG` for the public MCR
pull. The harness deliberately does not rewrite user-level Docker credentials
or credential-helper configuration.

## 4. Minimal manual start command

The official basic pattern is:

```bash
docker run \
  --name cvf-kusto \
  -e ACCEPT_EULA=Y \
  -m 4G \
  -d \
  -p 8080:8080 \
  -t mcr.microsoft.com/azuredataexplorer/kustainer-linux:latest
```

For a reproducible project, consider pinning a tested image digest after the initial setup is working. Record that digest in experiment manifests.

## 5. Persistent local data

To persist emulator files between container runs, mount a local directory:

```bash
mkdir -p .kusto-data

docker run \
  --name cvf-kusto \
  -e ACCEPT_EULA=Y \
  -m 4G \
  -d \
  -p 127.0.0.1:8080:8080 \
  -v "$(pwd)/.kusto-data:/kustodata" \
  -t mcr.microsoft.com/azuredataexplorer/kustainer-linux:latest
```

The `127.0.0.1` binding reduces accidental network exposure on compatible Docker hosts. Verify host-specific behavior.

Do not treat persisted emulator storage as a long-term archival format. Emulator versions may not guarantee metadata compatibility.

## 6. Health check

The emulator exposes an HTTP endpoint. A shell health check can send a management query:

```bash
curl --fail --silent --show-error \
  -X POST \
  -H 'Content-Type: application/json' \
  --data '{"csl":".show cluster"}' \
  http://localhost:8080/v1/rest/mgmt
```

A successful response should be HTTP 200 with a Kusto result payload.

## 7. Security limitations

The emulator does not provide production security features such as:

- Microsoft Entra authentication.
- Access control.
- HTTPS.
- Encryption at rest.

Use only synthetic or otherwise non-sensitive test data. Keep the endpoint local.

## 8. Database creation

A persistent database can be created with a mounted data directory:

```kusto
.create database cvf_iotql persist (
  @"/kustodata/dbs/cvf_iotql/md",
  @"/kustodata/dbs/cvf_iotql/data"
)
```

The target folders must not already contain an incompatible database. For disposable integration tests, create a run-specific database or recreate the container from a clean volume.

## 9. Pilot table creation

```kusto
.create table IoTTelemetry (
    EventTime: datetime,
    IngestionTime: datetime,
    DeviceId: string,
    AssetType: string,
    AssetRole: string,
    SiteId: string,
    ProductionLine: string,
    Metric: string,
    Value: real,
    Unit: string,
    OperatingMode: string,
    ControlSetpoint: real,
    MaintenanceWindowActive: bool,
    FirmwareVersion: string,
    NetworkZone: string,
    DataQuality: string,
    SequenceNumber: long,
    ScenarioId: string
)
```

Keep hidden labels outside this query-visible table.

## 10. File-based ingestion

The emulator does not include the managed data-management service used by Azure ingestion pipelines. Use supported local ingestion methods for tests.

One simple pattern is:

1. Generate a CSV file under the mounted `.kusto-data/` directory.
2. Create the destination table.
3. Ingest the file using a Kusto ingestion command.

Example pattern:

```kusto
.ingest into table IoTTelemetry (@"/kustodata/runs/<run-id>/telemetry.csv")
```

The implementation should generate and verify an explicit ingestion mapping when relying on CSV column order is unsafe.

## 11. Test query

```kusto
IoTTelemetry
| summarize Rows = count(), Devices = dcount(DeviceId)
```

The integration test should compare returned counts with the generator manifest.

## 12. Stop and remove

```bash
docker stop cvf-kusto
docker rm cvf-kusto
```

Remove `.kusto-data/` only when its contents are no longer required.

## 13. Docker Compose target

The eventual repository may provide:

```bash
make kusto-up
make smoke-kusto
make kusto-down
```

The Compose file should include:

- Local-only port mapping where practical.
- Explicit EULA acceptance.
- Memory limit.
- Named container.
- Mounted project data directory.
- Health check.

## 14. CI considerations

- The emulator image is large; cache and runner capacity matter.
- Use a compatible x86_64 runner.
- Keep unit tests independent of Kusto.
- Mark emulator tests as integration tests.
- Initialize the database from committed scripts in every clean run.
- Do not reuse mutable state across unrelated CI jobs.

## 15. Performance studies

Any later performance experiment must use an appropriate Azure Data Explorer environment and a separate protocol that freezes:

- Service tier and region.
- Dataset size.
- Ingestion state.
- Cache conditions.
- Concurrency.
- Query text.
- Number of repetitions.
- Metrics collected.

Emulator execution time may be used as a developer diagnostic only and must not be reported as comparative platform performance.

## 16. Official documentation

See [`REFERENCES.md`](REFERENCES.md) for the Microsoft installation and emulator-overview links used by this guide.
