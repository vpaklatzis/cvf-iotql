# Committed workflow scripts

`kusto/` contains the fixed database, `IoTTelemetry`, and CSV mapping management
commands used by issue 002. Runtime interpolation is limited to a validated
disposable database identifier. Generated queries never execute through the
management endpoint.

Later backlog issues may add narrow entry points only after their interfaces
and validation gates exist.
