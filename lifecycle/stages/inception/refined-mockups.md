---
slug: refined-mockups
phase: inception
execution: CONDITIONAL
condition: Execute when user-facing UI exists; for APIs, refine interaction diagrams
lead_agent: design
support_agents:
  - product
mode: inline
summary_confirmation: required
reviewer: product-lead
reviewer_max_iterations: 2
review_class: advisory
produces:
  - mockups
  - interaction-spec
  - design-system-mapping
  - accessibility-checklist
  - refined-mockups-questions
consumes:
  - artifact: wireframes
    required: true
  - artifact: user-flow
    required: true
  - artifact: stories
    required: false
  - artifact: requirements
    required: true
  - artifact: team-practices
    required: false
requires_stage:
  - user-stories
scopes:
  - enterprise
  - feature
  - mvp
  - classic
  - workshop
inputs: Rough mockups from rough-mockups stage, user stories from user-stories stage, requirements from requirements-analysis stage
outputs: mockups.md, interaction-spec.md, design-system-mapping.md, accessibility-checklist.md, refined-mockups-questions.md under .solis/inception/refined-mockups/
---

<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: 7db25a58609683c7246e28523f82074ac417ffdb -->
# Refined Mockups & UX Design

Lead: `design`, supported by `product`. Turn the rough mockups into mid-to-high fidelity designs that match the user stories. For an API with no user interface, produce the developer experience specification instead.

## Steps

### Step 0: Does This Stage Apply?

If there is no user interface and no API to design: then run `solis run skip refined-mockups --reason "<plain reason>"` and stop. Otherwise continue.

### Step 1: Load Prior Context

- Rough mockups from `.solis/ideation/rough-mockups/` (if they exist)
- User stories from `.solis/inception/user-stories/`
- Requirements from `.solis/inception/requirements-analysis/`

Some work types skip the Ideation phase, so wireframes and the user flow may be absent. Then design the refined mockups directly from the user stories and requirements. Never invent the content of a missing artifact.

### Step 2: Settle the Design Points

Write `.solis/inception/refined-mockups/refined-mockups-questions.md`. For each point below, record the answer the stories and requirements support and fill every `[Answer]:` tag; mark anything you had to assume. If you use `[Answer]:` tags, fill every one with the decided answer or a stated assumption; never leave one blank.

- How should each user story be represented in the UI?
- What interaction patterns are needed (modals, inline edits, wizards, progressive disclosure)?
- What states must each screen handle (loading, empty, error, success, partial)?
- Does the design fit the existing design system or component library?
- What accessibility level applies (WCAG level)?
- What responsive breakpoints are needed?
- For APIs: what does the developer experience look like?

Check the decisions against the stories and requirements for consistency. This stage decides for itself; it does not hand the user a questionnaire.

### Step 3: Write the Artifacts

Under `.solis/inception/refined-mockups/` write:

- `mockups.md`: mid-to-high fidelity mockups, one per user story or screen, plus the responsive behaviour
- `interaction-spec.md`: the interaction specification. Use `lifecycle/knowledge/design/component-spec-template.md` as the format for component-level specifications.
- `design-system-mapping.md`: which design system components each screen uses
- `accessibility-checklist.md`: the accessibility compliance checklist

For a non-UI project, write the API developer experience specification in `mockups.md` and keep the other files short. Each artifact ends with `## Assumptions & Open Questions` (write `None.` if there are none).

### Step 4: Review

The reviewer (`solis-product-lead`) checks the artifacts. Each round starts with `solis run review refined-mockups`, which the engine counts (see the reviewer protocol). Fix what it finds.

### Last Step: Finish

Show the user a one-line summary of the design. Then run `solis run done refined-mockups`. Under `approvals=strict` the engine stops there for the user's approval; otherwise the run continues on its own.
