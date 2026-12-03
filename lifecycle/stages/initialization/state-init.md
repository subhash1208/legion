---
slug: state-init
name: State Initialization
phase: initialization
execution: ALWAYS
condition: The conductor runs `legion run start` — auto-proceeds
lead_agent: conductor
support_agents: []
mode: inline
produces: []
consumes: []
requires_stage:
  - workspace-detection
scopes:
  - enterprise
  - feature
  - mvp
  - poc
  - bugfix
  - refactor
  - infra
  - security-patch
  - classic
  - workshop
  - express
inputs: workspace classification from workspace-detection, work type chosen by composer
outputs: none (the run is recorded by `legion run start`)
---

<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: e9b5c183b1b5000ad996d4d49cd1713fbf6b2ef3 -->
# State Initialization

The conductor runs `legion run start`. There is nothing for a lead to write by hand.

The work type was already chosen by `legion-composer` before the run began. `legion run start` records that work type, the project type found by `workspace-detection` (greenfield or brownfield), and the ordered list of stages to run. It also sets the profile (for example `approvals=strict`) and writes `.legion/state.yaml`. Nobody edits that file; `legion run` owns it.

## Steps

1. The conductor makes sure `workspace-scaffold` and `workspace-detection` have finished.
2. The conductor runs `legion run start`. If a run already exists for this project, the conductor runs `legion run status` and continues that run instead of starting a second one.
3. On a greenfield project the plan already leaves out `reverse-engineering`; on brownfield it stays in. The engine applies this, so the conductor does not.
4. The conductor says one plain line to the user, for example "Set up. First stage: intent capture." Then it runs `legion run next` and continues. This stage has no approval and never asks the user anything.
