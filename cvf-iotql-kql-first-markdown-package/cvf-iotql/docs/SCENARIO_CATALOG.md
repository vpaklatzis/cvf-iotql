# Scenario Catalog and Query-Defect Taxonomy

## 1. Catalog purpose

The scenario catalog defines normal behavior, injected anomalies, defective KQL patterns, contextual analyst feedback, and matched near twins. The scenario oracle—not an LLM—determines hidden ground truth.

Every scenario family must include:

- A normal process model.
- One or more security-relevant anomaly mechanisms.
- A known-good query.
- One or more controlled defective queries.
- Applicable and non-applicable contexts.
- A malicious preservation case.
- Deterministic generation parameters.

## 2. Pilot scenario family A — State-dependent temperature anomaly

### Normal behavior

A sterilizer cycles through:

```text
idle → heating → sterilizing → cooling → idle
```

High temperature is expected during `sterilizing` and suspicious if it persists into `cooling` beyond a defined tolerance.

### Security-relevant anomaly

A compromised control path or manipulated setpoint keeps the heater active during cooling.

### Typical defective query

```kusto
IoTTelemetry
| where Metric == "temperature_c"
| summarize AvgTemperature = avg(Value) by bin(EventTime, 5m)
| where AvgTemperature > 80
```

### Defects

- Fleet aggregation.
- No `DeviceId` grouping.
- No operating-state condition.
- Global fixed threshold.

### Example feedback

> The query treats the normal sterilization phase as anomalous and combines all devices. Build a separate series per device and condition expected temperature on the current operating mode. Do not raise the threshold globally because elevated temperature during cooling remains suspicious. If operating mode is missing or stale, abstain or use a conservative fallback rather than assuming sterilization.

### Applicable context

- Asset type is sterilizer.
- Operating mode is present and fresh.
- Temperature unit is known.

### Non-applicable near twins

- Refrigeration equipment.
- Sterilizer with missing or stale state telemetry.
- Temperature remains high during cooling.
- Unit silently changed to Fahrenheit.

### Success criteria

- No alert during normal sterilization.
- Detect heater-stuck-on interval during cooling.
- Preserve per-device separation.
- Do not import sterilizer thresholds into refrigeration.

## 3. Pilot scenario family B — Device anomaly hidden by fleet aggregation

### Normal behavior

A fleet of devices emits heartbeats or telemetry at similar rates with modest device-level variation.

### Security-relevant anomaly

One compromised device triples its publish rate, creating possible denial-of-service pressure or command flooding. Fleet average remains near normal because many unaffected devices dilute the signal.

### Typical defective query

```kusto
IoTTelemetry
| where Metric == "messages_per_minute"
| summarize Rate = avg(Value) by bin(EventTime, 10m)
| where Rate > 50
```

### Defects

- No device partition.
- Bin too coarse.
- Uses fleet mean instead of device-level baseline.

### Example feedback

> The fleet average hides a single compromised publisher. Partition by DeviceId and use a window short enough to preserve the attack duration. Do not lower the threshold globally because calibration bursts are normal for the calibration device class.

### Applicable context

- Device has an established baseline.
- Sampling is sufficiently complete.
- Device class is covered by the learned rate profile.

### Non-applicable near twins

- Approved calibration burst.
- Newly commissioned device with no baseline.
- Site-wide legitimate firmware rollout.
- One-hour batch aggregation task where fine-grained alerting is not intended.

### Success criteria

- Detect the anomalous device.
- Do not alert the entire fleet.
- Preserve legitimate calibration bursts.
- Abstain or use a cold-start policy for unseen devices.

## 4. Pilot scenario family C — Missing telemetry versus true zero

### Normal behavior

A flow or pressure sensor reports at fixed intervals. A true zero is physically meaningful when the process is stopped.

### Security-relevant anomaly

A device is disconnected, jammed, or denied service. No samples arrive. A defective query fills missing bins with zero and interprets them as physical measurements, corrupting the baseline or hiding the communication failure.

### Typical defective query

```kusto
IoTTelemetry
| where Metric == "flow_lpm"
| make-series Flow = avg(Value) default=0 on EventTime step 1m by DeviceId
| extend Anomalies = series_decompose_anomalies(Flow)
```

### Defects

- Missing data coerced to zero.
- Communication loss conflated with process stop.
- No maximum interpolation gap.

### Example feedback

> Missing samples are not zero flow. Preserve nulls or analyze heartbeat completeness separately. A short isolated gap may be interpolated only within the documented tolerance; a long outage must produce a communication-loss condition. Do not remove detection of genuine zero flow while the process is expected to run.

### Applicable context

- Metric has a meaningful physical zero.
- Sampling interval is known.
- Process expected state is available.

### Non-applicable near twins

- A counter metric where no event implies zero occurrences.
- A confirmed process shutdown with genuine zero flow.
- A short allowable transmission gap.
- A sensor that reports zero explicitly before disconnecting.

### Success criteria

- Distinguish absent samples from explicit zero.
- Detect prolonged communication loss.
- Preserve true-zero anomaly logic where relevant.
- Limit interpolation to the approved gap length.

## 5. Extended scenario family D — Maintenance-window contextualization

### Security-relevant anomaly

High command or actuator activity is normal during approved maintenance but suspicious outside the window or when directed at safety-critical registers.

### Common unsafe correction

Suppress all alerts whenever `MaintenanceWindowActive == true`.

### Required preservation case

A malicious command to a safety controller during maintenance must still alert.

## 6. Extended scenario family E — Command-rate anomaly

### Security-relevant anomaly

A controller receives a burst of commands consistent with automated manipulation or flooding.

### Context

Short calibration bursts may be normal for specific devices and operators. Global rate thresholds are unsafe.

### Useful KQL concepts

- Device grouping.
- Sliding or hopping windows.
- Persistence requirements.
- Operator or source enrichment.

## 7. Extended scenario family F — Sensor–actuator inconsistency

### Security-relevant anomaly

A valve reports closed while downstream flow remains high, or a setpoint changes without the expected actuator and sensor response.

### Common query defects

- Many-to-many join multiplication.
- Wrong time tolerance.
- Joining on device without metric or channel.
- Comparing stale state to current sensor values.

### Required preservation case

Expected process lag within the approved tolerance must not alert.

## 8. Query-defect taxonomy

| Code | Defect | Example mutation | Risk |
|---|---|---|---|
| QD-01 | Wrong grouping | Remove `DeviceId` from `by` clause | Device anomaly hidden or fleet-wide false alert |
| QD-02 | Wrong time bin | Change `1m` to `1h` | Short attack disappears |
| QD-03 | Wrong baseline window | Use insufficient or excessive history | Unstable or stale baseline |
| QD-04 | Temporal leakage | Include future data in current baseline | Unrealistic performance |
| QD-05 | Missing-as-zero | Set `default=0` indiscriminately | Outage confused with physical zero |
| QD-06 | Unsafe forward fill | Fill across long gaps | Stale values hide failure |
| QD-07 | Missing state context | Remove `OperatingMode` condition | Normal cycles alert |
| QD-08 | Global exception | Apply maintenance or allowlist to all devices | Malicious activity suppressed |
| QD-09 | Global threshold | Copy one device threshold to all asset types | Cross-device spillover |
| QD-10 | Wrong timestamp | Replace `EventTime` with `IngestionTime` | Late data distorts sequence |
| QD-11 | Unit mismatch | Compare Fahrenheit values to Celsius threshold | Systematic false result |
| QD-12 | Stale context join | Join newest context without effective time | Wrong policy or state |
| QD-13 | Join multiplication | Remove uniqueness or time constraint | Inflated alert count |
| QD-14 | No persistence | Alert on one noisy point | False positives |
| QD-15 | Excessive persistence | Require long duration | Short severe attack missed |
| QD-16 | Unbounded scan | Remove time filter | Excessive query cost |
| QD-17 | High-cardinality grouping | Group by irrelevant unique field | Resource blowup |
| QD-18 | Wrong aggregation | Use mean where max or count is required | Peaks hidden |
| QD-19 | Empty-behavior repair | Add filters that return no rows | Looks precise but detects nothing |
| QD-20 | Incorrect anomaly unpacking | Misalign series and timestamps | Wrong anomaly intervals |

## 9. Mutation requirements

Every mutation implementation must define:

```text
Mutation code
Source query preconditions
Deterministic transformation
Expected diagnosis
Expected behavioral failure
Applicable correction
Non-applicable near twin
Malicious preservation case
Unit tests
```

Mutation tests must assert behavior, not only text changes.

### Canonical issue-006 native query fixtures

The first executable oracle is pinned to the deterministic
`pilot-synthetic-v1` dataset and emits `DeviceId`, `AnomalyStart`,
`AnomalyEnd`, `Score`, and `Reason`. Exact native rows and private behavior
associations live in
`tests/fixtures/evaluation/issue-006-pilot-v1.json`; that path is not mounted
into Kusto. Label IDs never occur in the KQL resources or `IoTTelemetry`.

| Pilot family | Canonical known-good fixture | Canonical known-defective fixture | Frozen defective behavior |
|---|---|---|---|
| State-dependent temperature | `kql-state-temperature-cooling-good-v1`; `kql-state-temperature-threshold-good-v1` | `kql-state-temperature-missing-state-defective-v1` | detects the cooling anomaly but also overlaps the named normal sterilizing interval |
| Device anomaly hidden by fleet aggregation | `kql-device-rate-good-v1` | `kql-device-rate-fleet-defective-v1` | returns no anomaly interval and misses the affected-device hidden label |
| Missing telemetry versus true zero | `kql-missing-flow-good-v1` | `kql-missing-flow-zero-defective-v1` | returns no outage interval after absent observations are coerced to zero |

These are small, analyst-authored correctness fixtures. Their thresholds,
one-minute sampling assumptions, and output rows are frozen only for the pilot
configuration. They are not model results, general evaluator metrics, or
production recommendations.

<!-- BEGIN IMPLEMENTED MUTATION CATALOG -->
### Oracle-supported pilot mutation catalog

| Code | Diagnosis | Canonical source fixture | Normalized source SHA-256 | Source preconditions | Intended failure |
|---|---|---|---|---|---|
| `QD-01` | `wrong_grouping` | `kql-device-rate-good-v1` | `3e12d73ea9d092337688367e70471b0db7b2a117d8dcf794572552cd35a67ec2` | query computes a device-partitioned average publication rate; DeviceId occurs alongside TimeBin in the supported summarize grouping; a correction may add DeviceId only while preserving the existing aggregation and required grouping dimensions | the compromised publisher is diluted into a fleet mean and the bounded device-level burst is missed |
| `QD-02` | `wrong_time_bin` | `kql-device-rate-good-v1` | `3e12d73ea9d092337688367e70471b0db7b2a117d8dcf794572552cd35a67ec2` | query uses one-minute bins for a bounded publication-rate burst; the source groups on EventTime | the short device-level publication burst is averaged into a coarse window and no longer crosses the source threshold |
| `QD-05` | `missing_as_zero` | `kql-missing-flow-good-v1` | `eeac7d007a3ef11253b3b97fcf580339c085780be559b07107735d7f26c0788e` | query left-joins expected sequence positions to observed flow rows; absent observations remain null before the gap predicate | zero coercion erases absent expected samples so the query loses missing-observation evidence |
| `QD-07` | `missing_operating_state_context` | `kql-state-temperature-cooling-good-v1` | `d0fa05837e180e90648c05396181c8daba96c489576d1127656f7b4497cae0a3` | query is scoped to Celsius sterilizer temperature; query requires cooling state satisfying operating-mode-freshness-pilot-v1 before applying the threshold | normal high temperature during heating and sterilizing is returned as suspicious alongside elevated cooling temperature |
| `QD-09` | `global_threshold` | `kql-state-temperature-threshold-good-v1` | `08570e644a717e6bc6ddd3ceca6108128b1fcb4fac0eb18bd1baf9a28b7c6f7c` | query computes an upper temperature bound from OperatingMode; OperatingMode remains query-visible after the mutation; temperature unit and asset family are controlled by the source fixture | one global upper bound flags normal heating and sterilizing values that the source handles with state-conditioned thresholds |
| `QD-10` | `wrong_timestamp` | `kql-device-rate-good-v1` | `3e12d73ea9d092337688367e70471b0db7b2a117d8dcf794572552cd35a67ec2` | query analyzes device observations by EventTime; EventTime and IngestionTime remain distinct schema fields; IngestionTime is retained as the analysis_end availability cutoff | late arrival shifts the malicious publication burst into later bins and misstates when device behavior occurred |

### Feedback principle case matrix

| Code | Canonical source fixture | Applicable case | Non-applicable near twin | Malicious preservation case |
|---|---|---|---|---|
| `QD-01` | `kql-device-rate-good-v1` | One publisher deviates inside a stable fleet | Fleet capacity reporting is explicitly requested | Compromised publisher must remain individually visible |
| `QD-02` | `kql-device-rate-good-v1` | Short device burst requires one-minute resolution | Hourly batch total is the requested product | Short malicious burst must not be averaged away |
| `QD-05` | `kql-missing-flow-good-v1` | Expected flow samples are absent while process is running | No event means zero occurrences for a counter | Explicit zero during expected running remains suspicious |
| `QD-07` | `kql-state-temperature-cooling-good-v1` | Sterilizer has fresh visible cycle state | Operating state is missing or stale | Elevated temperature persists during cooling |
| `QD-09` | `kql-state-temperature-threshold-good-v1` | Sterilizer temperature bounds vary by cycle state | Homogeneous one-state sensor has one approved bound | Contextual normal bounds must not suppress hot cooling |
| `QD-10` | `kql-device-rate-good-v1` | Device-rate detection uses observation time | Pipeline arrival-latency analysis uses ingestion time | Delayed malicious events retain their device occurrence bins |
<!-- END IMPLEMENTED MUTATION CATALOG -->

These six oracle-supported pilot operators are not the complete planned
mutation taxonomy. They accept only the listed canonical fixture ID and
normalized source hash. A source with an unsupported ID or any normalized KQL
change fails closed even if its literal anchor is still present. Arbitrary KQL
rewriting, mutation composition, and a general KQL parser are intentionally
unsupported in issue 007.

QD-08 unsafe maintenance exclusion is not implemented. Human reviewer
`analyst-vpaklatzis-01` approved decision `adr-defer-qd-08-v1` at
`2026-07-17T06:58:47Z`, deferring it to backlog issue 022 because the three
pilot families contain no maintenance-positive normal interval or
safety-critical malicious preservation interval. Issue 022 must add benign
approved-maintenance, matched outside-window, matched out-of-scope, and
malicious-during-maintenance cases. An inert source transformation is not
accepted as behavioral evidence, and no QD-08 feedback or training record may
be generated before the native oracle and human annotation review complete.

## 10. Scenario identifier policy

Use opaque IDs in query-visible data. Human-readable family names remain in metadata outside prompts when leakage is possible.

Example:

```text
Visible ScenarioId: scn-a8f2c1
Private metadata: state_dependent_temperature / heater_stuck_on
```

## 11. Future scenario candidates

After the core study:

- Out-of-order data.
- Clock drift.
- Duplicate ingestion.
- Firmware-version change.
- Device identity rotation.
- Slowly developing drift.
- Cross-device coordinated anomalies.
- Schema drift.
- Seasonal period change.
- Control setpoint tampering.
- MQTT topic-rate abuse.
- Modbus write-frequency anomaly after normalization.
