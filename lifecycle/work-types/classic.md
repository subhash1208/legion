---
name: classic
depth: Standard
keywords: []
description: "V1-style ceremony through Inception and Construction - the implicit default"
skeleton: off
review_cap: advisory
guard_policy: off
learnings: on
summary_confirmation: off
plan_approval: on
collaborators: off
---

<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: 40c3b151199218ef139b4d2c3076cdd4fcb3340c -->
# classic work type

`classic` is the implicit default work type - used when the user does not name one - and restores v1-style ceremony through
Inception and Construction: one human approval per Inception stage. In
Construction, built Unit by Unit, the human approves each Unit's code plan and,
under "Review each checkpoint", its checkpoint, so a Unit's design stages run
without a stop of their own; team-owned Units keep their own per-stage or
end-of-Unit gates. Ideation is skipped, and Operation runs only its five go-live stages. Stage-declared execution modes
are unchanged.

Reviews are advisory: one pass per stage, with findings shown at the end. Walking-skeleton ceremony and summary confirmation are off. Under approvals=strict the run stops at each stage; otherwise it continues after a one-line summary.

## Why these stages, why skip those

AI-DLC v1 had no Ideation phase, so `classic` skips all seven Ideation stages.
It keeps all Inception stages and the Construction stages through Build and
Test. CI Pipeline and the seven heavy Operation stages are skipped: customers bring
their own CI and downstream, and Build and Test is the one integrated build
across every unit. The five go-live stages are the exception: each self-skips
unless the user says yes to going live. Only eight stages are unconditional: the three Initialization stages,
Requirements Analysis, Units Generation, Delivery Planning, Code Generation,
and Build and Test. The remaining Inception and Construction work is
CONDITIONAL and self-selects from project context, preserving v1's adaptive behavior.

Its test strategy inherits Standard from its depth, so production testing
expectations remain in force. The separate `workshop` scope retains the
teaching-oriented Minimal test override for existing workshop workflows.

## Membership

Initialization, every Inception stage, the Construction stages through
Build and Test, and the five go-live stages are in the grid: 23 of 41 stages.
All seven Ideation stages, CI Pipeline, and the seven heavy Operation stages
are SKIP. The scope intentionally has no keywords; name it explicitly
or use the implicit default.
