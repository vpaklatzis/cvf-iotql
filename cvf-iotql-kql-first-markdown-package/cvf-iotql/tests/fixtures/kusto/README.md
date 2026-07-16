# Kusto smoke fixture

`iot_telemetry.csv` is a headerless, query-visible, entirely synthetic fixture
for infrastructure correctness tests. It follows the committed 18-column
`IoTTelemetry` mapping and contains no hidden anomaly labels or model outputs.

`manifest.json` records the expected content hash and exact count assertions.
These counts are fixture invariants, not experiment metrics or example research
results.
