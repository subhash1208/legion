---
slug: functional-design
phase: construction
execution: CONDITIONAL
condition: New data models, complex business logic, or business rules need design. Skip if simple logic changes with no new business logic.
lead_agent: architect
support_agents:
  - implementer
mode: inline
summary_confirmation: required
reviewer: architecture-reviewer
reviewer_max_iterations: 2
produces:
  - entities
  - rules
  - functional-spec
  - traceability
optional_produces:
  - frontend-components
produces_kinds:
  entities: [service, spec, library]
  rules: [service, spec, library]
  functional-spec: [service, spec, ui, library]
  traceability: [service, spec, ui, library]
  frontend-components: [ui]
consumes:
  - artifact: unit-of-work
    required: true
  - artifact: unit-of-work-story-map
    required: false
  - artifact: stories
    required: false
  - artifact: requirements
    required: true
  - artifact: components
    required: true
  - artifact: contract-summary
    required: false
requires_stage:
  - units-generation
  - contract-design
scopes:
  - enterprise
  - feature
  - mvp
  - refactor
  - classic
  - workshop
inputs: unit-of-work.md, unit-of-work-story-map.md, user-stories stories.md (if produced), requirements.md, domain-design components.md, contract-design contract-summary.md (if produced)
outputs: entities.md, rules.md, functional-spec.md, traceability.json, CONDITIONAL frontend-components.md under .solis/construction/functional-design/. entities.md and rules.md each carry a fenced yaml source-of-truth block, or one "Not needed" line when every unit is UI-only; functional-spec.md is the source of truth for workflows and state machines.
---

<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: b3d276f76a5d2aaf8407f91f1621b850348ff46c -->
# Functional Design

Lead: `architect`, supported by `solis-implementer`. Design the business logic, data model and rules, without code. If the work has no new data models and no complex logic, run `solis run skip functional-design --reason "<plain reason>"` and stop.

This is a design stage. Artifacts describe business logic, domain models and rules at an architectural level, not code. Complete function bodies, class implementations and framework code belong in code-generation. Keep code to short illustrative snippets (pseudocode or interface level, 15 lines at most) that clarify a design decision.

Construction runs once for the whole project. If Units Generation produced units of work, design them one after another in this stage and give each unit its own section in every artifact, headed by the unit's name. With no units, treat the whole project as one.

## Steps

### Step 1: Read the Context

Read, when they exist:
- `.solis/inception/units-generation/unit-of-work.md` and `unit-of-work-story-map.md`
- `.solis/inception/user-stories/stories.md` (the acceptance criteria, `ACx.y.z`, of the stories each unit carries)
- `.solis/inception/requirements-analysis/requirements.md`
- `.solis/inception/domain-design/components.md`
- `.solis/inception/contract-design/contract-summary.md` (the contracts at each unit's boundaries)
- For brownfield work, `.solis/inception/reverse-engineering/` (treat the existing code structure as the de-facto domain design)

Smaller work types deliberately skip user stories, units and domain design. When an input is absent, work from what the run does provide, usually the requirements. Never invent the content of a missing artifact.

### Step 2: Settle the Open Points

Go through these focus areas and decide each one from the inputs:
- Business logic workflows and algorithms
- Domain models and entity relationships
- Business rules, constraints and validation logic
- Data flow and transformations
- Integration points with other units or outside systems
- Error handling and edge cases. At Standard and Comprehensive depth, sweep each component with `lifecycle/knowledge/product/corner-checklist.md`; corners the requirements already settled carry forward.
- Frontend components (hierarchy, props and state, interaction flows, form validation)
- Business scenarios (end-to-end journeys, happy and unhappy paths, concurrency edge cases)

Write each open point with the answer you can support, or a stated assumption, under `## Assumptions` in `functional-spec.md`. If you use `[Answer]:` tags, fill every one with the decided answer or a stated assumption; never leave one blank. Scan the answers for vague wording ("mix of", "not sure", "depends") and for contradictions, and settle them. This stage decides for itself. Only a problem you cannot infer, a budget, a stack choice, or a security choice goes to the user, through `solis run wait "<question>"`.

### Step 3: Write the Artifacts

Write these under `.solis/construction/functional-design/`. Keep them technology-agnostic: implementable in any language, with no code, no SQL and no framework references.

- **entities.md**: the entity model. A fenced ```yaml block is the source of truth: each entity with its description, attributes (name, logical type, required or unique, references, allowed values, defaults, limits, constraints), entity-level constraints, and relationships (cardinality and direction). Follow it with a short human-readable summary.
- **rules.md**: the business rules. A fenced ```yaml block is the source of truth: each rule with an ID `BR{group}.{seq}` (for example `BR1.1`), its statement, category (validation, authorization, constraint, calculation, policy), what it applies to, trigger, logic (IF ... THEN in plain language), what happens on a violation, and its source (`FR{n}` or `NFR{n}`). Follow it with a short rules table.
- **functional-spec.md**: the behaviour. It is the source of truth for workflows (numbered step sequences a use case follows) and state machines (lifecycle transitions), which entities and rules do not capture. It also carries two derived views for readability: an entity-relationship `mermaid` diagram (derived from `entities.md`) and a rules summary (derived from `rules.md`). When every unit is UI-only, `entities.md` and `rules.md` (shared by all units) each hold one line, "Not needed: UI-only unit", because the engine requires both files; `functional-spec.md` is self-contained: it specifies the interaction workflows and screen and state transitions from the unit definition and requirements. When `stories.md` exists, name the stories (`USx.y`) each unit implements.
- **frontend-components.md** (only if the work includes a UI): component hierarchy, props and state, interaction flows, form validation, and API integration points.

Write `traceability.json` in the same folder. List in `upstream_ids` every ID the work answers for:
- With both `stories.md` and `unit-of-work-story-map.md`: every `ACx.y.z` of every story the story map assigns to a unit.
- Otherwise, with the story map: every `FR` on the units' rows.
- Otherwise: every `FR` Requirements Analysis recorded.

A requirement with sub-requirements is traced through its `FR{n}.{m}` IDs and needs no row of its own. Give each ID a `coverage` row: `OK` with a `target` naming one or more `BRx.y` IDs that exist in `rules.md` (a UI-only unit has no rules, so it names `functional-spec.md` or `frontend-components.md` instead); `N/A` with the reason as its `target`; `Deferred` with the later stage that covers it; or `GAP` while the design does not cover it. Resolve every `GAP` before finishing. The optional `reverse` array explains rules that intentionally have no upstream ID.

```json
{
  "stage": "functional-design",
  "upstream_ids": ["AC1.1.1", "AC1.1.2", "AC1.2.1"],
  "coverage": [
    { "id": "AC1.1.1", "status": "OK", "target": "BR1.1" },
    { "id": "AC1.1.2", "status": "OK", "target": "BR1.2" },
    { "id": "AC1.2.1", "status": "N/A", "target": "not offered in this release" }
  ],
  "reverse": [
    { "id": "BR1.3", "status": "N/A", "target": "technical validation rule" }
  ]
}
```

### Step 4: Review

The reviewer (`solis-architecture-reviewer`) checks the artifacts and the traceability. Each round starts with `solis run review functional-design`, which the engine counts (see the reviewer protocol). Fix what it finds.

### Last Step: Finish

Show the user a one-line summary: how many entities and rules, and which units they cover. Then run `solis run done functional-design`. Under `approvals=strict` the engine stops there for the user's approval; otherwise the run continues on its own.
