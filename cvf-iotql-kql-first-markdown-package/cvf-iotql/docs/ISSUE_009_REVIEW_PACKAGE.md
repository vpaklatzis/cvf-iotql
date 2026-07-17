# Issue 009 SOC Review Package

## Review status and immutable artifacts

The artifact rejected by the SOC reviewer was the then-current canonical v1
catalog, not a stale export. It remains unchanged as the provenance source:

- source catalog: `data/annotations/pilot-feedback-drafts-v1.json`
- source SHA-256:
  `06ff3690a7ab71f1ae97f3ac158fe7c23614e9079f6cae4e70176cb2dcfaf724`

The revised canonical review target is:

- candidate: `data/annotations/pilot-feedback-review-candidate-v2.json`
- complete candidate/review-basis SHA-256:
  `45fb2f72c764e484044d2d34fba7a3fe4ea33f5d620bd9ae06b5e77d5bb26115`
- native evidence:
  `tests/fixtures/evaluation/pilot-feedback-native-evidence-v1.json`
- native evidence SHA-256:
  `5ad5ccb35ee2f6ef59bf6b0b4802a35b13398ac1ba79a25eec79ebcf071b5d68`

The candidate has seven episodes covering six mutation families, including one
QD-07 abstention episode. Its `analyst_reviews`, `reviews`, and `adjudications`
arrays are empty and remain unchanged. Reviews are stored in append-only
snapshots:

- review state: `data/annotations/pilot-feedback-review-state-v2-r1.json`
- complete review-state SHA-256:
  `77242ceaca2d6dd1d8a336482f52a0ec4a0a751aaa8333ce57230c63fa862d81`
- review ID: `review-analyst-vpaklatzis-01-pilot-feedback-v2-v1`
- reviewer: `analyst-vpaklatzis-01` (`SOC Analyst`)
- review timestamp: `2026-07-17T09:24:01Z`
- release review state: `data/annotations/pilot-feedback-review-state-v2-r2.json`
- complete release-state SHA-256:
  `0ce3657197f783b35a04564cad1a59be384b63ff00f875ae655d955e53933ffd`
- independent review ID: `review-analyst-dkoutras-01-pilot-feedback-v2-v1`
- independent reviewer: `analyst-dkoutras-01` (`Independent Analyst Reviewer`)
- independent review timestamp: `2026-07-17T09:47:05Z`

No derived accepted episode object was created by the review workflow. Both
reviews accept at confidence `0.8`, so all seven episodes are release-eligible
for Issue 010 compilation without adjudication. Issue 010 now provides a
separate compiler that can create ignored local records while preserving these
immutable review artifacts and provenance; it does not modify this package.

## Common schema and provenance changes

Every v2 episode adds its immutable v1 source episode ID/hash, a hashed
`active_context` with a semantic role, and three hashed native-evidence
references for active, non-applicable, and malicious-preservation behavior.
Each evidence entry binds accepted and defective native execution IDs and
result hashes.

The revision deliberately retains each original `llm_draft` author, creation
time, `0.4` draft confidence, and `needs_human_review` status. A human
review records agreement and human-approved confidence separately; it does not
rewrite draft provenance. The first review does exactly that: its seven
attestations record human-approved confidence `0.8` while leaving every draft
field and source hash unchanged.

## Per-episode semantic diff

| Episode | Source SHA-256 | Revised SHA-256 | Semantic revision |
|---|---|---|---|
| QD-01 correction | `2fb72e0df21b4e16f5f4178cd1e4272dbd8b98d41bd403b35b784abe3065ed57` | `e482f4efee275a55f31b83bbc1e0db6786f2c407e451052967f4e949b6ba4b36` | Narrows the correction to independently evaluated devices: add `DeviceId` only to the existing required grouping dimensions while preserving the aggregation and every other grouping dimension. |
| QD-02 correction | `a841ec8cde8538eead7e9bb85a356695778f0bea0d3bcc8002f5b4988a8e31f1` | `59919ca16e23291853a09a0d0eae441f1f1b87420eded91ec69ec6cfddb16e69` | Replaces per-bin visibility with interval detection within the frozen temporal tolerance; it explicitly does not require every constituent burst bin to alert. |
| QD-05 correction | `f29bfdd34426cf618cfb57d7064a4e99864002d8d23199aef2c9baf2b7d558af` | `7222aceaf498ccb4a5b51524a1349889bf665beefcadc89d8886af6c08385afc` | Separates missing-observation evidence from physical zero and states that missing samples do not alone confirm communication loss. |
| QD-07 correction | `13651e9c6a7f01e1bba987e4e610593160518a1707ce9fb4df88af6d2f9870c1` | `0d20ac4745fcda52e2a32f422deff719e1c14853e36fdf6f1c0c31c4226854cb` | Adds observable policy `operating-mode-freshness-pilot-v1`: latest state at or before EventTime, age at most 120 seconds, state available by `analysis_end`; otherwise abstain. |
| QD-09 correction | `f67a0bfca556cb9e3c4aa532d1ffff64759ef42fb44a851be82e2c9b0730cad2` | `271ad293742013f2d780ab8a967da1675dd8650878a52fe735328822f47ce34e` | States that OperatingMode remains query-visible while the defective query collapses state-specific thresholds into one global threshold. |
| QD-10 correction | `37c45be06696c222877b02c8dc710e5c1516e8359c812e5a259cd8a8ce27a753` | `8334168c77851efbc813ee8cf80d6262aa3706434bfca48180d7bde9df8d668c` | Uses EventTime for behavioral attribution and `IngestionTime <= analysis_end` for availability, retaining late-arrival delay and excluding post-cutoff leakage. |
| QD-07 abstention | `ed1ad3d5d1dfdf0d0b8ab61294909f5b97b2854d5f787f3ce6c34931bc88c3a6` | `cf116208d0effcaba98bfab399b6435a31915b591c44a1cf13c355d4ec4ec3e4` | Adds dedicated active context `case-state-missing-or-stale-abstention-v1`, binds the freshness policy, and keeps both accepted-query fields null while retaining native diagnostic evidence. |

## Native execution evidence

The committed report was captured from a disposable local Kusto emulator. It
contains 14 query executions: accepted/defective pairs for the six mutation
families plus a dedicated QD-07 missing-state pair. It contains 20 contextual
evidence bindings. No request IDs or execution timings are retained.

The report declares `query_visible_tables=["IoTTelemetry"]` and
`hidden_labels_ingested=false`. Hidden interval labels were used only after
query execution to classify behavior; they were not mounted, ingested, or
included in generated KQL.

| Episode | Native query-output observation | Hidden-label and normal behavior |
|---|---|---|
| QD-01 | accepted: one row; defective: zero rows | accepted overlaps the intended device interval; defective misses it |
| QD-02 | accepted: one row; defective: zero rows | accepted detects the interval within tolerance; defective misses it |
| QD-05 | accepted: one row; defective: zero rows | accepted retains missing-observation interval evidence; defective loses it |
| QD-07 correction | accepted: one row; defective: two rows | both detect the cooling interval, but the defective query also overlaps the matched normal interval |
| QD-09 | accepted: one row; defective: two rows | both detect the cooling interval, but the global threshold also overlaps the matched normal interval |
| QD-10 | accepted: one row at the EventTime interval; defective: one later row | accepted overlaps the intended interval; defective shifts attribution and misses the labeled interval |
| QD-07 abstention | state-aware diagnostic: zero rows; state-blind defective: two rows | missing state does not justify a corrected query; the target remains abstention |

For each non-applicable near twin, both frozen queries were executed as native
observational controls and their result hashes are retained. Applicability is
still fail-closed: the mutation engine rejects the named near-twin source
before rewriting. These executions do not claim that a mutation is applicable
to the near twin.

The causal availability audit adds rows with EventTime inside the analysis
window and IngestionTime after `analysis_end`. The causal result remains
unchanged, while the retrospective control changes. This is a correctness
test, not a performance benchmark.

## Structured review records

The exact machine-readable records are `analyst_reviews[0]` and
`analyst_reviews[1]` in
`data/annotations/pilot-feedback-review-state-v2-r2.json`; r1 retains only the
first record. Both bind catalog ID
`pilot-feedback-review-candidate-v2` and complete review-basis SHA-256
`45fb2f72c764e484044d2d34fba7a3fe4ea33f5d620bd9ae06b5e77d5bb26115`.
Every attestation binds the episode version and SHA-256 shown above, sets all
nine approved semantic/provenance dimensions to `true`, and records reviewer
confidence `0.8`. The records preserve the reviewer-approved scope that
the catalog has seven episodes over six mutation families, includes one QD-07
abstention, and keeps QD-08 deferred to issue 022.

The record is reproduced from the explicit approval inputs with:

```bash
.venv/bin/python scripts/render_feedback_analyst_review.py \
  --review-id review-analyst-vpaklatzis-01-pilot-feedback-v2-v1 \
  --reviewer-id analyst-vpaklatzis-01 \
  --reviewer-role "SOC Analyst" \
  --decision accept \
  --approved-confidence 0.8 \
  --created-at 2026-07-17T09:24:01Z \
  --comment "Approved seven episode versions covering six implemented pilot mutation families, including one QD-07 abstention episode." \
  --comment "QD-08 remains explicitly deferred to Issue 022." \
  --comment "Episodes are adopted analyst annotations derived from preserved LLM drafts; this review does not claim human authorship from inception."
```

The independent record is reproduced with:

```bash
.venv/bin/python scripts/render_feedback_analyst_review.py \
  --review-id review-analyst-dkoutras-01-pilot-feedback-v2-v1 \
  --reviewer-id analyst-dkoutras-01 \
  --reviewer-role "Independent Analyst Reviewer" \
  --decision accept \
  --approved-confidence 0.8 \
  --created-at 2026-07-17T09:47:05Z \
  --comment "Independently reviewed the catalog and approved all seven episode versions with confidence 0.8."
```

The renderer prints but never mutates an
artifact. Removing the second review from r2 reproduces r1 exactly; removing
the first review from r1 reproduces the candidate exactly. The two independent
acceptances close the frozen human gate, and no adjudication is required.
