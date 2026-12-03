---
slug: scope-definition
phase: ideation
execution: ALWAYS
condition: Always executes — defines the scope boundary and prioritized backlog
lead_agent: product
support_agents:
  - product
mode: inline
summary_confirmation: required
produces:
  - scope-document
  - intent-backlog
  - scope-definition-questions
consumes:
  - artifact: intent-statement
    required: true
  - artifact: feasibility-assessment
    required: false
  - artifact: constraint-register
    required: false
requires_stage:
  - intent-capture
  - feasibility
scopes:
  - enterprise
  - feature
  - mvp
inputs: Intent statement, feasibility assessment, constraint register
outputs: scope-document.md, intent-backlog.md, scope-definition-questions.md under .legion/ideation/<slug>/
---

<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: a5477bbaea17f2f1101b22aa6f09b803ad80515f -->
# Scope Definition & Prioritization

Lead: `product`. Draw the line around what is in and out, and put the in-scope work in order.

## Steps

### Step 1: Load Prior Context

- Read the intent statement from `.legion/ideation/intent-capture/`
- Read the feasibility assessment, constraint register and RAID log from `.legion/ideation/feasibility/` (if they exist)

### Step 2: Settle the Open Points

Write `.legion/ideation/scope-definition/scope-definition-questions.md`. For each point, give the answer you can support and the assumption where you cannot:
- What is the smallest scope that still delivers value?
- Which capabilities are must-have and which are nice-to-have?
- How do the capabilities depend on each other?
- What order: risk first, value first, or dependency first?
- Do any capabilities have hard deadlines?

The stage decides for itself and writes down what it assumed. It does not hand the user a questionnaire. Only a problem it cannot infer, a budget, a stack choice, or a security choice goes to the user, through `legion run wait "<question>"`. If you use `[Answer]:` tags, fill every one with the decided answer or a stated assumption; never leave one blank.

### Step 3: Analyze

Check for ambiguity, contradictions, and scope against timeline. If the scope does not fit the constraints, cut scope rather than stretch the plan.

### Step 4: Write the Artifacts

Under `.legion/ideation/scope-definition/`:
- `scope-document.md`: the in and out boundary
- `intent-backlog.md`: the prioritized backlog, each item a candidate unit of work, ranked with MoSCoW, WSJF or RICE (say which), plus a short value-stream sketch

### Last Step: Finish

Show the user a one-line summary of what was decided. Then run `legion run done scope-definition`. Under `approvals=strict` the engine stops there for the user's approval; otherwise the run continues on its own.
