---
slug: user-stories
phase: inception
execution: CONDITIONAL
condition: Execute when user-facing features, multiple personas, complex business logic, or cross-team work is involved. Skip for pure refactoring, isolated bug fixes, infrastructure-only changes, or developer tooling.
lead_agent: product
support_agents:
  - design
  - implementer
  - tester
mode: inline
summary_confirmation: required
reviewer: product-lead
reviewer_max_iterations: 2
review_class: advisory
produces:
  - stories
  - personas
  - user-stories-assessment
  - traceability
consumes:
  - artifact: requirements
    required: true
  - artifact: business-overview
    required: false
    conditional_on: brownfield
  - artifact: component-inventory
    required: false
    conditional_on: brownfield
  - artifact: team-practices
    required: false
requires_stage:
  - requirements-analysis
scopes:
  - enterprise
  - feature
  - mvp
  - classic
  - workshop
inputs: .solis/inception/requirements-analysis/requirements.md, RE artifacts (if brownfield)
outputs: stories.md, personas.md, user-stories-assessment.md, traceability.json under .solis/inception/user-stories/
---

<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: 1fd4a89ec22833cca1e5291286879f8732b6b623 -->
# User Stories

Lead: `product`, supported by `design`, `implementer` and `tester`. Turn the requirements into personas and user stories with acceptance criteria.

## Steps

### Step 1: Decide Whether Stories Are Needed

Assess whether user stories add value here, and write `.solis/inception/user-stories/user-stories-assessment.md`:
- Decision: Execute or Skip
- Rationale
- Factors considered: project type, user-facing scope, complexity
- If executing: where stories add the most value
- If skipping: what covers the same ground (for example, the requirements alone are enough)

Execute when there are user-facing features, several personas, complex business logic, or cross-team work. Skip for pure refactoring, isolated bug fixes, infrastructure-only changes and developer tooling. If skipping, run `solis run skip user-stories --reason "<plain reason>"` and stop.

### Step 2: Load Prior Context

- `.solis/inception/requirements-analysis/requirements.md`
- If brownfield: the relevant reverse-engineering artifacts under `.solis/inception/reverse-engineering/`

### Step 3: Plan the Stories

Write `.solis/inception/user-stories/user-stories-questions.md` with the story plan:
- **Persona approach**: who are the users and what are their goals?
- **Story format**: INVEST (Independent, Negotiable, Valuable, Estimable, Small, Testable)
- **Prioritization**: a MoSCoW priority (Must, Should, Could, Won't) per story, from the requirements. Delivery Planning decides the MVP boundary; these priorities inform it.
- **Breakdown approach**: by feature, persona, workflow, domain area, or epic
- **Granularity**: how small a story is

Record the decision you can support for each point, and mark assumptions. If you use `[Answer]:` tags, fill every one with the decided answer or a stated assumption; never leave one blank. Scan for vague wording and contradictions and resolve them. This stage decides for itself; only a problem you cannot infer goes to the user, through `solis run wait "<question>"`.

### Step 4: Draft Personas and Stories

Write `.solis/inception/user-stories/personas.md`:
- Persona definitions (name, role, goals, pain points, context)
- Persona relationships and priority ranking

Write `.solis/inception/user-stories/stories.md`:
- Stories in the form "As a [persona], I want [goal], so that [benefit]". Give each a stable `US{group}.{seq}` ID (for example `US1.1`).
- Acceptance criteria per story. Give each a three-part `AC{story-group}.{story-seq}.{criterion-seq}` ID (for example `AC1.1.1`).
- Story priority (Must / Should / Could / Won't)
- Story dependencies and relationships
- INVEST compliance notes

### Step 5: Get Independent Perspectives

Dispatch these as subagents, in parallel when you can. Each reads the two drafts, the questions file and `requirements.md`, and writes `.solis/inception/user-stories/contributions/<role>.md`. Its first line names the role (`**Role:** <role>`), followed by `## Contribution` and `## Positions`. They do not see each other's files.

- `solis-design`: user experience and persona fidelity
- `solis-implementer`: implementability and story sizing
- `solis-tester`: testability of the acceptance criteria

Fold their contributions into the two artifacts. Where two legitimate positions conflict, decide, and record the decision and the rejected alternative as an assumption. If a point is a knowledge dispute, send the revised draft back to the objecting agent once. Quote any dissent that remains verbatim in the final summary. If you work alone, skip this step; your draft stands.

### Step 6: Write Traceability

Write `.solis/inception/user-stories/traceability.json`. List every `FR` and `NFR` ID that Requirements Analysis recorded in `upstream_ids` (a requirement with sub-requirements is traced through its `FR{n}.{m}` IDs and needs no row of its own). Give each row a `status` and `target`: an `OK` target names one or more existing `USx.y` IDs in `stories.md`. Use `Deferred` only with a named later stage, and `N/A` only with a justification. Resolve every `GAP`.

```json
{
  "stage": "user-stories",
  "upstream_ids": ["FR1", "FR2", "NFR1"],
  "coverage": [
    { "id": "FR1", "status": "OK", "target": "US1.1, US1.2" },
    { "id": "NFR1", "status": "Deferred", "target": "nfr-requirements" },
    { "id": "FR2", "status": "GAP" }
  ]
}
```

Each markdown artifact ends with `## Assumptions & Open Questions` (write `None.` if there are none).

### Step 7: Review

The reviewer (`solis-product-lead`) checks the personas, stories and traceability. Each round starts with `solis run review user-stories`, which the engine counts (see the reviewer protocol). Fix what it finds.

### Last Step: Finish

Show the user a one-line summary: how many personas and stories. Then run `solis run done user-stories`. Under `approvals=strict` the engine stops there for the user's approval; otherwise the run continues on its own.
