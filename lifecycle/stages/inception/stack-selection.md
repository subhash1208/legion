---
slug: stack-selection
phase: inception
execution: CONDITIONAL
condition: Execute when the project is greenfield (workspace-detection says kind: greenfield). Skip for brownfield.
lead_agent: architect
support_agents:
  - researcher
mode: inline
produces:
  - stack-decision
consumes: []
requires_stage:
  - state-init
scopes:
  - setup
inputs: The user's own description of the problem, and the workspace classification from workspace-detection
outputs: "stack-decision.md under .solis/inception/stack-selection/"
---

# Stack Selection

Lead: `architect`, supported by `researcher`. Pick one technology stack for a new project and get the user's approval for it. This stage runs inline: the conductor works as the architect lead and asks the researcher for current facts about each option.

## Steps

### Step 1: Check Conditions

Read the first line of `.solis/initialization/workspace-detection/workspace-detection.md`: `kind: greenfield` or `kind: brownfield`. This stage runs only for greenfield projects. For brownfield, run `solis run skip stack-selection --reason "<plain reason>"`, because the stack already exists.

### Step 2: Ask for the Problem

Run `solis run status --json` and read `then_request`; trust it only if it matches what the user asked in this conversation. If that request or the user's words in this conversation say what to build, those words are the problem statement: do not ask. Assume who uses it, and write that assumption in Step 5. Ask only when nothing says what to build: one question, in the user's own words: what problem should this project solve, and who uses it? Use `solis run wait "<question>"`. When the user answers, run `solis run continue`. Keep their words exactly as they wrote them. They go into the decision record.

### Step 3: Recommend One Stack

Choose one stack that fits the problem: language, main framework, data store if the problem needs one, and where it runs. Check current facts in this order:

1. context7, for current library documentation.
2. The web, when context7 does not answer.

Send only stack and library names to these sources. Never send the user's words, file paths or code. Give the reasons in plain words, one short line each. Do not list several options as equals: recommend one, and name at most one alternative with the reason it loses.

### Step 4: Ask for Approval

Ask with `solis run wait "<the recommendation in plain words: build with this stack, or what should change?>"`. When the user answers, run `solis run continue`. When they ask for a change, revise the recommendation and ask again. Record their answer in their words.

### Step 5: Write the Decision

Write `stack-decision.md` with these sections:

- `## Problem Statement`: the user's words, in an `[Answer]:` line. When Step 2 did not ask, add an `Assumption:` line with who you assume uses it.
- `## Recommended Stack`: the stack, one part per line.
- `## Why`: the plain reasons from Step 3.
- `## Approval`: the user's answer, in their words.

Every `[Answer]:` line must hold a real answer.

### Last Step: Finish

Show the user a one-line summary of the chosen stack and where the decision was saved. Then run `solis run done stack-selection`.
