---
name: bugfix
depth: Minimal
keywords:
  - fix
  - bug
  - broken
  - bugfix
description: Fix a specific bug
skeleton: off
existing_code: true
runner: true
review_cap: advisory
guard_policy: off
learnings: off
summary_confirmation: off
plan_approval: on
collaborators: off
---

<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: f095f76f8ba0d5796abbc3452b4a7dc23b9840c1 -->
# bugfix work type

Minimal depth for fixing one specific bug in an existing codebase. It
skips ideation entirely (there is no new product to discover), runs
reverse-engineering to understand the current code, pulls requirements for
the fix, then generates, tests, and deploys it.

Under approvals=strict the run still stops at each stage for you; otherwise each stage shows a one-line summary and continues. Support agents join a stage only when it needs them.

## Why these stages, why skip those

A bug fix is incremental work on a known system. It needs to understand
what exists (reverse-engineering), state what "fixed" means
(requirements-analysis), and change-plus-verify (code-generation,
build-and-test). It does not need market-research, user-stories,
domain-design, environment provisioning, or broader operational readiness,
but it retains deployment-pipeline and deployment-execution so the verified
fix can ship. This work type is one of the three incremental scopes that skip the
walking-skeleton ceremony (alongside `refactor` and `security-patch`), since
there is nothing to bootstrap.

## Membership

Keyword triggers: `fix`, `bug`, `broken`, `bugfix` (word-boundary matched, so
"debug" and "fixture" do not trigger it). Initialization,
reverse-engineering, requirements-analysis, code-generation, build-and-test,
deployment-pipeline, and deployment-execution execute; the rest is SKIP.
