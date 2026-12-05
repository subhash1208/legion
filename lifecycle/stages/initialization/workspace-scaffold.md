---
slug: workspace-scaffold
phase: initialization
execution: ALWAYS
condition: Creates `.legion/` and a short project instructions file if missing — idempotent
lead_agent: conductor
support_agents: []
mode: inline
produces: []
consumes: []
requires_stage: []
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
inputs: none (first stage after session start)
outputs: the `.legion/` folder and a short project instructions file
---

<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: 69ce9f69929a16158b1b8ca0ba01bc965977d2ac -->
# Workspace Scaffold

Create the small amount of structure Legion needs, and nothing more. Safe to run again: it only creates what is missing.

## Steps

### Step 1: Create `.legion/`

Make sure the `.legion/` folder exists at the project root. Do not pre-create phase or stage folders. A stage's folder (`.legion/<phase>/<slug>/`) appears when that stage first writes an artifact, so the project only shows stages that produced something. `.legion/state.yaml` is created by `legion run start`, never by hand.

### Step 2: Project Instructions File

Make sure the project has a short instructions file that tells the assistant how to work here. Use `CLAUDE.md` for Claude Code, or the file your host reads. If one already exists, leave it as it is and add nothing without the user's say-so. If none exists, write a short one (under 30 lines) with:
- One line on what the project is, if known from the request, otherwise leave a placeholder-free note such as "Project description to follow."
- That work runs through Legion stages and the artifacts live in `.legion/`
- Where to find build and test commands once `workspace-detection` and later stages have recorded them

Do not create any other files.

### Step 3: Continue

Say one plain line, for example "Workspace ready." Do not print a folder tree. Then continue with `legion run done workspace-scaffold`. This stage has no approval and asks the user nothing.
