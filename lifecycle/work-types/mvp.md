---
name: mvp
depth: Standard
keywords:
  - mvp
  - minimum viable
description: Skip heavy operations, ship the core
skeleton: on
runner: true
guard_policy: off
learnings: on
summary_confirmation: on
plan_approval: on
collaborators: off
---

<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: 1a78fc1eee3eed43723a21b2ed0443992557f5ec -->
# mvp work type

Standard depth, but trims the front and back of the workflow to ship the
core fast. Ideation runs a reduced ceremony (no market-research, no
team-formation, no approval-handoff) and the heavy operation stages are
skipped — an MVP proves the product, it does not yet carry production
operations weight. Only the five go-live stages run in operation, and each
self-skips until the user says yes to going live.

## Why these stages, why skip those

The full inception and construction passes stay EXECUTE: an MVP is still
real software that needs design, code, and tests. What it skips is the
discovery overhead that only pays off at scale (market-research,
team-formation) and the operation stages (deployment-pipeline,
environment-provisioning, deployment-execution, observability-setup,
incident-response, performance-validation, feedback-optimization), which
belong to a product past its first proof. The go-live stages stay, so the MVP
can reach the internet when its owner says so. Promote to `feature` or
`enterprise` when the MVP graduates.

## Membership

Keyword triggers: `mvp`, `minimum viable`. Initialization, the reduced
ideation set, all of inception, and the build path of construction run;
of operation only the five go-live stages run.
