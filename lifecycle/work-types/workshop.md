---
name: workshop
depth: Standard
testStrategy: Minimal
keywords:
  - workshop
  - lab
  - training
description: Facilitated group session
skeleton: on
review_cap: advisory
guard_policy: off
learnings: on
summary_confirmation: on
plan_approval: on
collaborators: off
---

<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: d273b591f7ecb3ee57e79f6d46a5805c449bb06f -->
# workshop work type

Standard depth for a facilitated group session. It runs the
inception, construction, and operation arc end to end, without the five
go-live stages (so participants see the whole lifecycle), while skipping the
ideation discovery stages that a facilitator front-loads by hand.

## Why these stages, why skip those

A workshop walks a group through the methodology, so it keeps the
substantive build and operate stages visible: reverse-engineering,
practices-discovery, the full inception design pass, construction, and the
operation phase run, without go-live. It skips the early ideation ceremony
(market-research, feasibility, scope-definition, team-formation,
rough-mockups, approval-handoff) because the facilitator scopes the
exercise up front rather than running those stages live. The `testStrategy`
key is not read by the engine, so it sets no test floor.

## Membership

Keyword triggers: `workshop`, `lab`, `training`. Initialization, the
inception set, all of construction, and the operation stages execute; the
ideation discovery stages are SKIP, and the five go-live stages are not in
this scope.
