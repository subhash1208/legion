---
slug: team-formation
phase: ideation
execution: CONDITIONAL
condition: Execute when team composition, capacity, or mob planning is relevant. Skip for solo developer or small team projects.
lead_agent: product
support_agents: []
mode: inline
summary_confirmation: required
produces:
  - team-assessment
  - skill-matrix
  - mob-composition
  - team-formation-questions
consumes:
  - artifact: scope-document
    required: true
  - artifact: intent-backlog
    required: true
  - artifact: feasibility-assessment
    required: false
requires_stage:
  - scope-definition
scopes:
  - enterprise
  - feature
inputs: Scope definition, intent backlog, feasibility assessment
outputs: team-assessment.md, skill-matrix.md, mob-composition.md, team-formation-questions.md under .legion/ideation/<slug>/
---

<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: 48eefb4d2cee52c11427aa278a92ff5e3ac8f9a5 -->
# Team Formation & Planning

Lead: `product`. Work out who is available, what skills the work needs, and where the gaps are. For a solo developer or a small team, skip it: run `legion run skip team-formation --reason "<plain reason>"`.

## Steps

### Step 1: Load Prior Context

- Read the scope document from `.legion/ideation/scope-definition/`
- Read the feasibility assessment and constraint register from `.legion/ideation/feasibility/` (if they exist)
- Read the intent backlog to estimate the volume of work

### Step 2: Settle the Open Points

Write `.legion/ideation/team-formation/team-formation-questions.md`. For each point, give your answer and the assumption behind it:
- Which teams and people are available, and how much capacity do they have?
- Which skills are needed and which are available?
- Do other initiatives draw on the same people?
- What team shape is preferred?
- What time zones and locations are involved?
- Are external partners or contractors needed?
- Who decides in each phase?

The stage decides for itself and writes down what it assumed. It does not hand the user a questionnaire. Only a problem it cannot infer, a budget, a stack choice, or a security choice goes to the user, through `legion run wait "<question>"`. If you use `[Answer]:` tags, fill every one with the decided answer or a stated assumption; never leave one blank.

### Step 3: Analyze

Compare required skills against available skills and list the gaps.

### Step 4: Write the Artifacts

Under `.legion/ideation/team-formation/`:
- `team-assessment.md`: availability and capacity, with a RACI table and a capacity allocation
- `skill-matrix.md`: required against available skills, with a gap analysis and a plan to close each gap
- `mob-composition.md`: who works together on what, in which pairs or groups, plus an onboarding checklist

### Last Step: Finish

Show the user a one-line summary of what was decided. Then run `legion run done team-formation`. Under `approvals=strict` the engine stops there for the user's approval; otherwise the run continues on its own.
