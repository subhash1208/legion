---
name: feature
depth: Standard
keywords: []
description: Full lifecycle for new features, practical depth
skeleton: on
runner: true
guard_policy: off
learnings: on
summary_confirmation: on
plan_approval: on
collaborators: off
---

<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: 91262e8028b06131b43c34da961c4c6559599b91 -->
# feature work type

The full-lifecycle work type for new feature work at practical depth. It runs 31 of
the 41 stages (see Membership), and the stage bodies apply Standard rather than
Comprehensive depth: lighter ceremony, the same end-to-end coverage from ideation
through going live.

By default, changes to earlier inputs are recorded and announced and the run
continues, without extra approval stops. The user stays in the loop.

## Why these stages

A new feature still needs the full arc: understand the problem
(ideation), design it (inception), build and test it (construction), and
put it on the internet (the five go-live stages). `feature` keeps all of
those so nothing silently drops. The seven heavy operation stages (deployment
pipeline, environment provisioning, observability, incident response,
performance validation, feedback) belong to `enterprise`, `infra` and
`workshop`. The difference from `enterprise` is that `enterprise` (33 of the 41
stages) skips the five go-live stages, which `feature` keeps, and the depth of the
stage bodies.

## Membership

`feature` marks 31 of the 41 stages EXECUTE: every stage except the seven
heavy operation stages and the three setup-only stages. The five go-live stages
are in; each self-skips until the user says yes to going live. Choose it when nothing else fits; `--work-type feature` is required. There are no keyword triggers of its own.
