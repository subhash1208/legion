---
slug: approval-handoff
name: Approval & Handoff
phase: ideation
execution: ALWAYS
condition: Always executes — compiles all Ideation artifacts into initiative brief for approval
lead_agent: product
support_agents:
  - product
mode: inline
summary_confirmation: required
produces:
  - initiative-brief
  - decision-log
  - approval-handoff-questions
consumes:
  - artifact: intent-statement
    required: true
  - artifact: stakeholder-map
    required: true
  - artifact: scope-document
    required: true
  - artifact: intent-backlog
    required: true
  - artifact: competitive-analysis
    required: false
  - artifact: feasibility-assessment
    required: false
  - artifact: constraint-register
    required: false
  - artifact: team-assessment
    required: false
  - artifact: wireframes
    required: false
requires_stage:
  - intent-capture
  - feasibility
  - scope-definition
  - team-formation
  - rough-mockups
scopes:
  - enterprise
  - feature
inputs: All Ideation phase artifacts (intent, market research, feasibility, scope, team, mockups)
outputs: initiative-brief.md, decision-log.md, approval-handoff-questions.md, phase-check-ideation.md under .legion/ideation/<slug>/
---

<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: caeb7d7db2d550d1c5a56cd242a5190c89ea44d8 -->
# Initiative Approval & Handoff

Lead: `product`. Pull everything decided in ideation into one brief the user can approve in a minute.

## Steps

### Step 1: Load Prior Context

Read the ideation artifacts that exist:
- Intent statement and stakeholder map from `.legion/ideation/intent-capture/`
- Market research from `.legion/ideation/market-research/` (if it ran)
- Feasibility assessment, constraint register and RAID log from `.legion/ideation/feasibility/` (if it ran)
- Scope document and intent backlog from `.legion/ideation/scope-definition/`
- Team assessment from `.legion/ideation/team-formation/` (if it ran)
- Wireframes and user flow from `.legion/ideation/rough-mockups/` (if it ran)

### Step 2: Check the Handoff Questions Yourself

Write `.legion/ideation/approval-handoff/approval-handoff-questions.md`. For each question below, answer it from the artifacts and give the evidence. Where the answer is "no" or "unknown", say so plainly; that goes into the brief as a risk.
- Do the intent and the scope agree?
- Is every critical risk named, with a mitigation?
- Is there a budget or resource commitment on record?
- Do the rough mockups match the intent?
- Does the market research support going ahead?
- Is the team or the capacity in place?

The stage decides for itself and writes down what it assumed. It does not hand the user a questionnaire. Only a problem it cannot infer, a budget, a stack choice, or a security choice goes to the user, through `legion run wait "<question>"`. If you use `[Answer]:` tags, fill every one with the decided answer or a stated assumption; never leave one blank. If the budget is unknown and the user has not stated one, that is a budget question: ask it.

### Step 3: Compile the Initiative Brief

Write `.legion/ideation/approval-handoff/initiative-brief.md`, a one-pager with:
- Intent and problem statement
- Market validation summary
- Feasibility and risk highlights
- Scope boundary
- Concept visuals (a short list or a link to the wireframes)
- Team plan
- Go or no-go recommendation, with the reason

Write `.legion/ideation/approval-handoff/decision-log.md`: every decision made during ideation, with who made it (the user or a stage assumption) and why.

### Step 4: Check the Handoff

Check that the chain holds together before inception starts:
- Intent, scope and intent backlog are consistent
- Every in-scope item has feasibility backing, or a stated assumption
- Write the result to `.legion/ideation/approval-handoff/phase-check-ideation.md`

### Last Step: Finish

Show the user a one-line summary of what was decided. Then run `legion run done approval-handoff`. Under `approvals=strict` the engine stops there for the user's approval; otherwise the run continues on its own.
