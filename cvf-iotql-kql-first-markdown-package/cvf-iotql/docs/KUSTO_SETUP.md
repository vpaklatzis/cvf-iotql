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

## 4. Minimal start command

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
