---
slug: feasibility
name: Feasibility & Constraints
phase: ideation
execution: CONDITIONAL
condition: Execute when there are integration constraints, regulatory requirements, or significant technical uncertainty. Skip for trivial changes with no technical risk.
lead_agent: architect
support_agents:
  - aws-platform
  - compliance
mode: inline
summary_confirmation: required
produces:
  - feasibility-assessment
  - constraint-register
  - raid-log
  - feasibility-questions
consumes:
  - artifact: intent-statement
    required: true
  - artifact: competitive-analysis
    required: false
  - artifact: market-trends
    required: false
  - artifact: build-vs-buy
    required: false
requires_stage:
  - intent-capture
  - market-research
scopes:
  - enterprise
  - feature
  - mvp
inputs: Intent statement from intent-capture stage, market research from market-research stage (if executed)
outputs: feasibility-assessment.md, constraint-register.md, raid-log.md, feasibility-questions.md under .legion/ideation/<slug>/
---

<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: 6dafec4bf722680c01f81d1bdee624a6847edb89 -->
# Feasibility & Constraint Analysis

Lead: `architect`, with `compliance` for regulatory points and `aws-platform` only when the host is AWS.

## Steps

### Step 1: Load Prior Context

- Read the intent statement from `.legion/ideation/intent-capture/`
- Read market research from `.legion/ideation/market-research/` (if it ran)
- Read the project memory, `.legion/memory/project.md`, if it exists

### Step 2: Settle the Open Points

Write `.legion/ideation/feasibility/feasibility-questions.md`. List each point below, the answer you can find in the code, the request or the earlier artifacts, and the assumption you make where you cannot find one:
- What existing systems must this work with?
- Are there regulatory or compliance rules (PCI, HIPAA, SOC2, data residency)?
- What is the team's tech stack and skill profile?
- What are the budget and timeline limits?
- Are there organizational blockers (a change freeze, competing priorities)?
- When the host is AWS: which AWS services and accounts are in use?

The stage decides for itself and writes down what it assumed. It does not hand the user a questionnaire. Only a problem it cannot infer, a budget, a stack choice, or a security choice goes to the user, through `legion run wait "<question>"`. If you use `[Answer]:` tags, fill every one with the decided answer or a stated assumption; never leave one blank.

### Step 3: Analyze

Check the assumptions for contradictions and for vagueness ("probably", "mix of"). Fix what you can from the evidence; leave the rest as a marked assumption.

### Step 4: Write the Artifacts

Under `.legion/ideation/feasibility/`:
- `feasibility-assessment.md`: technical viability and risk analysis
- `constraint-register.md`: technical, organizational and regulatory constraints
- `raid-log.md`: Risks, Assumptions, Issues, Dependencies

Ask `legion-compliance` to scan for regulatory requirements. When the host is AWS, ask `legion-aws-platform` to assess the AWS landscape. Merge what they return into the artifacts.

### Last Step: Finish

Show the user a one-line summary of what was decided. Then run `legion run done feasibility`. Under `approvals=strict` the engine stops there for the user's approval; otherwise the run continues on its own.
