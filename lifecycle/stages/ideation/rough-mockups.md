---
slug: rough-mockups
phase: ideation
execution: CONDITIONAL
condition: Execute when user-facing UI is part of the initiative; for API/backend, produce system interaction diagrams. Skip for non-UI, API-only, or infrastructure-only initiatives.
lead_agent: design
support_agents:
  - product
mode: inline
summary_confirmation: required
reviewer: product-lead
reviewer_max_iterations: 2
review_class: advisory
produces:
  - wireframes
  - user-flow
  - rough-mockups-questions
consumes:
  - artifact: intent-statement
    required: true
  - artifact: scope-document
    required: true
  - artifact: intent-backlog
    required: true
requires_stage:
  - scope-definition
  - team-formation
scopes:
  - enterprise
  - feature
  - mvp
inputs: Intent statement, scope definition, intent backlog
outputs: wireframes.md, user-flow.md, rough-mockups-questions.md under .legion/ideation/<slug>/
---

<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: 3ed2ebec3eb87e397d1ea65855650bfbeb462519 -->
# Rough Mockups & Concept Visualization

Lead: `design`, supported by `product`. Make the idea visible cheaply so people can react to it before anything is built.

## Steps

### Step 1: Load Prior Context

- Read the intent statement from `.legion/ideation/intent-capture/`
- Read the scope document and intent backlog from `.legion/ideation/scope-definition/`

### Step 2: Settle the Open Points

Write `.legion/ideation/rough-mockups/rough-mockups-questions.md`. For each point, give your answer and the assumption behind it:
- Primary entry points and key screens
- The core user flow (happy path)
- The information hierarchy
- Existing brand guidelines, design systems or UI patterns to follow
- Devices and form factors
- Accessibility needs (WCAG level, screen readers, keyboard-only use)
- For non-UI work: the key system interactions and data flows

The stage decides for itself and writes down what it assumed. It does not hand the user a questionnaire. Only a problem it cannot infer, a budget, a stack choice, or a security choice goes to the user, through `legion run wait "<question>"`. If you use `[Answer]:` tags, fill every one with the decided answer or a stated assumption; never leave one blank.

### Step 3: Analyze

Check that the screens and flows fit inside the agreed scope. Cut or flag anything that does not.

### Step 4: Write the Artifacts

Under `.legion/ideation/rough-mockups/`:
- For UI work, `wireframes.md`: low-fidelity wireframes (ASCII art or structured descriptions), plus an information architecture outline. Add a one-line accessibility note per screen: heading level (h1 to h3), main landmark regions (header, main, nav, footer), and the keyboard entry point.
- `user-flow.md`: the core flow as a diagram. For non-UI work, a system context diagram and key interaction sketches instead.

Draw diagrams in plain ASCII.

### Last Step: Finish

Show the user a one-line summary of what was decided. Then run `legion run done rough-mockups`. Under `approvals=strict` the engine stops there for the user's approval; otherwise the run continues on its own.
