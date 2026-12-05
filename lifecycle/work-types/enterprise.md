---
name: enterprise
depth: Comprehensive
keywords: []
description: Regulated enterprise feature, full audit trail
skeleton: on
guard_policy: strict
learnings: on
summary_confirmation: on
plan_approval: on
collaborators: on
---

<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: cc67a330fcb3cf64d9bfcd74baf6c0c3a04f4759 -->
# enterprise work type

Comprehensive depth for regulated work that needs the full audit trail.
Every stage scoped to enterprise executes — no shortcuts. Ideation, inception,
construction, and the heavy operation stages all run end to end, so the artifact
chain (intent through deployment and feedback) is complete and traceable. The
go-live stages belong to the scopes that put a project on the internet.

## Why every stage

Enterprise work carries compliance, security-review, and sign-off
obligations that the skipped-stage scopes (`mvp`, `poc`, `bugfix`) are
willing to trade away for speed. Here the cost of an undocumented decision
is higher than the cost of running the stage, so the scope keeps the whole
spine: market-research and team-formation up front, the full design pass,
and the operation stages (observability, incident-response,
performance-validation) on the back end.

## Membership

`enterprise` marks 33 of the 41 stages EXECUTE: every stage except the five
go-live stages and the three setup-only stages. It is the reference column for
the build and operate path of the EXECUTE/SKIP grid. There are no keyword triggers; the scope is
chosen deliberately, not inferred from a description.
