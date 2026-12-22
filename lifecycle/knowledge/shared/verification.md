<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: 4a6de79e83eae1141618a534ea8919ca8bac88aa -->
# Element-Level Traceability

`<record>` below is the run's output folder, `.legion/`.

## Per-Stage Coverage

Stages that transform requirements, stories, designs, or code produce a
declared `traceability.json` artifact, named in the stage's `outputs`.

Every file uses stable IDs:

| Prefix | Meaning | Example |
|--------|---------|---------|
| `FR{n}` / `FR{n}.{m}` | Functional requirement | `FR1`, `FR1.2` |
| `NFR{n}` | Inception non-functional requirement | `NFR2` |
| `US{n}.{m}` | User story | `US1.3` |
| `AC{n}.{m}.{seq}` | Acceptance criterion | `AC1.3.2` |
| `U{n}` / `u{n}-{description}` | Unit ID / Unit name (its construction directory) | `U1`, `u1-auth` |
| `BR{group}.{seq}` | Business rule | `BR1.1` |
| `NFRx.y` | Detailed NFR requirement | `NFR2.1` |

The JSON shape is:

```json
{
  "stage": "functional-design",
  "unit": "u1-auth",
  "upstream_ids": ["AC1.1.1"],
  "coverage": [
    { "id": "AC1.1.1", "status": "OK", "target": "BR1.1" }
  ],
  "reverse": [
    { "id": "BR1.3", "status": "N/A", "target": "technical validation rule" }
  ]
}
```

Valid statuses are `OK`, `GAP`, `ORPHAN`, `Deferred`, and `N/A`. `OK`,
`Deferred`, and `N/A` require a non-empty target or justification. Every
upstream ID goes in `upstream_ids` and `coverage`, `N/A` there with the reason
it does not apply as its target; `reverse` lists only what the stage produced
that traces to nothing upstream. A requirement with sub-requirements is traced
through its `FR{n}.{m}` IDs and needs no row of its own.
