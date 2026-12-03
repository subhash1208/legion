---
name: refactor
depth: Minimal
keywords:
  - refactor
  - clean up
  - simplify
description: Clean up existing code
skeleton: off
existing_code: true
guard_policy: off
learnings: on
summary_confirmation: on
plan_approval: on
collaborators: off
---

<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: 7c743632daee2f15126e44e737e8148de10a370b -->
# refactor scope

Minimal depth for cleaning up existing code without changing behaviour.
Like `bugfix` it skips ideation and most operations, but it adds back
functional-design — a refactor reshapes structure, so the design of the
behaviour being preserved matters — and retains the deployment stages needed
to ship the verified change.

Guard Policy defaults to off: changed inputs are recorded and announced rather than reopening approval; plan approval, review freeze, state transition, and reviewer read scope are lowered for undirected work. Human presence stays up.

## Why these stages, why skip those

Refactoring is structure-preserving change on a known codebase. It runs
reverse-engineering (understand what exists), requirements-analysis
(pin down the behaviour to preserve), functional-design (the target
shape), then code-generation and build-and-test (apply and verify the
existing suite stays green). It skips discovery, environment provisioning,
and broader operational readiness because there is no new product or
infrastructure surface, while deployment-pipeline and deployment-execution
carry the verified refactor through the existing delivery path. One of the
three incremental scopes that skip the walking-skeleton ceremony.

## Membership

Keyword triggers: `refactor`, `clean up`, `simplify`. Initialization,
reverse-engineering, requirements-analysis, functional-design,
code-generation, build-and-test, deployment-pipeline, and
deployment-execution execute; the rest is SKIP.
