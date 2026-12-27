---
slug: state-init
name: State Initialization
phase: initialization
execution: ALWAYS
condition: The conductor confirms the run with `solis run status` — auto-proceeds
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
  - setup
  - deploy
inputs: workspace classification from workspace-detection, work type chosen by composer
outputs: none (the run was recorded by `solis run start` before this stage)
---

<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: e9b5c183b1b5000ad996d4d49cd1713fbf6b2ef3 -->
# State Initialization

The conductor has already run `solis run start` before the first stage, so the run exists when this stage executes. This stage only confirms it. There is nothing for a lead to write by hand.

`solis run start` recorded the work type (chosen earlier by `solis-composer`) and the ordered list of stages, in `.solis/state.yaml`. The approval profile is read from the Solis profile in the user's home folder, not from the run. Nobody edits that file; `solis run` owns it.

## Steps

1. The conductor runs `solis run status` and checks that the run shows the expected work type and a stage list that begins with the initialization stages. If there is no run, the conductor runs `solis run start` once and checks again.
2. On a greenfield project the `reverse-engineering` stage skips itself; on brownfield it runs. The conductor does not decide this.
3. The conductor says one plain line to the user, for example "Set up. First stage: intent capture."
4. The conductor runs `solis run done state-init`, then `solis run next`. This stage has no approval and never asks the user anything.
