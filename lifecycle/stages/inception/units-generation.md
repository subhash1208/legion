---
slug: units-generation
phase: inception
execution: ALWAYS
condition: Always executes when in scope. Produces the dependency DAG that Stage 2.9 Delivery Planning consumes for Bolt sequencing. In the compiled scope grid, 2.7 (Units Generation) and 2.9 (Delivery Planning) travel together — both EXECUTE or both SKIP per scope.
lead_agent: architect
support_agents:
  - product
mode: inline
summary_confirmation: required
reviewer: architecture-reviewer
reviewer_max_iterations: 2
review_class: advisory
produces:
  - unit-of-work
  - unit-of-work-dependency
  - unit-of-work-story-map
  - traceability
consumes:
  - artifact: components
    required: true
  - artifact: decisions
    required: false
  - artifact: requirements
    required: true
  - artifact: stories
    required: false
  - artifact: mockups
    required: false
  - artifact: interaction-spec
    required: false
requires_stage:
  - domain-design
scopes:
  - enterprise
  - feature
  - mvp
  - classic
  - workshop
inputs: .legion/inception/domain-design/components.md, .legion/inception/requirements-analysis/requirements.md, .legion/inception/user-stories/stories.md (if produced), .legion/inception/refined-mockups/mockups.md and interaction-spec.md (if produced)
outputs: unit-of-work.md, unit-of-work-dependency.md, unit-of-work-story-map.md, traceability.json under .legion/inception/units-generation/
---

<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: 112e820f730f9c885c38d0ccfe168d6466d6fef6 -->
# Units Generation

Lead: `architect`, supported by `product`. Break the design into units of work and map what depends on what.

This stage produces the dependency graph (topology). Delivery Planning chooses the economic path through it (the Bolt sequence). So this stage must not recommend an implementation order or name a critical path; it describes what can depend on what, and Delivery Planning decides what to ship first and why.

## Steps

### Step 1: Load Prior Context

- `.legion/inception/domain-design/components.md` (the `yaml` catalogue plus diagram, summary and rationale)
- `.legion/inception/domain-design/decisions.md` (if produced). Boundary and ownership decisions constrain how components group into units; a decision to keep two components separately deployable, for instance, forbids bundling them into one unit.
- `.legion/inception/requirements-analysis/requirements.md`
- `.legion/inception/user-stories/stories.md` (if produced)
- `.legion/inception/refined-mockups/mockups.md` and `interaction-spec.md` (if produced). They list the screens, controls and commands the stories are reached through, and each needs a unit that builds it.

### Step 2: Plan the Decomposition

Write `.legion/inception/units-generation/units-generation-questions.md`. For each point below, record the decision you can support from the inputs; mark assumptions. If you use `[Answer]:` tags, fill every one with the decided answer or a stated assumption; never leave one blank.

- Unit boundary strategy (by service, by feature, by domain, by deployment target)
- Unit granularity (coarse or fine)
- Dependency ordering (strict dependency order only, or allow parallelism between independent units)
- Integration points and contracts between units (APIs, shared data, events)
- Deployment model (single deploy, independent deploy, hybrid)

If a walking skeleton applies (see `## Walking Skeleton` in `.legion/memory/project.md`), shape the first unit in dependency order as the smallest working integrated slice, with enough real implementation to exercise its integration path end to end. Make later capabilities later units; do not make the first unit an isolated design document or a layer that cannot run without later units. Respect genuine dependencies and architectural boundaries. Delivery Planning confirms the expected demo and the real integrated check. Value-first or risk-first priorities for the remaining work also belong to Delivery Planning; do not duplicate that here.

Scan for vague wording and contradictions and resolve them. This stage decides for itself; only a budget, stack or security choice the inputs cannot settle goes to the user, through `legion run wait "<question>"`.

### Step 3: Write the Unit Artifacts

Write four artifacts under `.legion/inception/units-generation/`.

**unit-of-work.md**
- Unit definitions (name, description, boundaries)
- A stable short ID `U{n}` for every unit and its directory. Name each unit `u{n}-{description}` so the ID reads off the name. Include both in a table (`Unit ID` and `Directory`).
- Unit responsibilities (what each unit owns and delivers)
- Deployment model per unit (standalone, shared, embedded)
- Relative complexity estimate per unit (S/M/L/XL)
- Unit kind per unit: `service` | `spec` | `ui` | `packaging` | `library`. `service` is a deployed executable; `spec` is a contract or schema consumed in place; `ui` is a frontend surface; `packaging` is build or distribution artifacts; `library` is reusable code with no standalone runtime. The kind decides which construction design artifacts apply (a spec owes no scalability doc, a packaging unit no business-logic model). Omit it only if none fits; an untagged unit gets the full set.
- Implementation notes and constraints per unit
- Likely repos or folders per unit, when the work spans several repos or folders (for example `platform/services/billing`). This is a guide for the builder and easy to change.

**unit-of-work-dependency.md**
- The dependency graph between units ("A depends on B"). It must have no cycles. A unit depends on every unit whose code its own code or tests need to build or pass. Units with no edge between them may be built at the same time, each with none of the others' work in it, so each unit's code and tests must pass with its own code, the units it depends on, and the project as it stands.
- Integration points between units (APIs, shared data, events)
- Parallel opportunities (sets of units with no dependency between them)
- When a walking skeleton applies, say which unit is the first integrated slice and how it can run before later units. A marker only in `bolt-plan.md` cannot change the dependency order.
- A required fenced `yaml` edge block, the machine-readable mirror of the graph. The build order is computed from this block, so it must be present, well formed and cycle-free. List every unit with its direct dependencies and, optionally, its `kind`. Independent units carry `depends_on: []`. Name each unit exactly once, as a lowercase identifier (a lowercase letter, then lowercase letters, digits or hyphens, at most 64 characters). Every name in a `depends_on` list must be a declared unit; no unit depends on itself; the edges are acyclic. A `kind:` must be one of `service | spec | ui | packaging | library`. When the work records repos, give each unit its likely `repos:` (the same list as in `unit-of-work.md`); omit it otherwise.

```yaml
units:
  - name: <unit-name>
    kind: service
    repos: [<repo>, <repo>/<folder>]
    depends_on: []
  - name: <another-unit>
    kind: spec
    depends_on: [<unit-name>]
```

This artifact describes topology only. It does not pick a build order or a critical path.

**unit-of-work-story-map.md**
- One row per upstream item, keyed the way the traceability list is keyed. When `stories.md` exists, key every row by `USx.y`. Otherwise key rows by `FR` (and optionally an `NFR` row for any non-functional requirement this work traces); a requirement with sub-requirements is traced through its `FR{n}.{m}` IDs, so key those. Each row names the implementing unit `U{n}` and its directory name, for example `| US1.1 | U1 | u1-ledger |`; separate several units in one cell with `;`. Every unit a row names covers all of that row's acceptance criteria in its Functional Design, so name a unit only when it implements part of that item.
- Rows that span several units (cross-cutting concerns)
- When mockups exist, every screen, control and command they show belongs to a unit whose responsibilities in `unit-of-work.md` say it builds it. A screen no unit names is a gap in the plan.
- With `stories.md`, a story whose row names only `library`, `spec` or `packaging` units also names the unit that builds its screen, command or endpoint, or says how it is reached in a column headed `Reached through`: `existing: <where>` when the product already has the place, `interface` when its caller is a developer or another system. When one answer holds for every story, write it once below the table as `Reached through: <answer>`.
- Implementation order within each unit
- A story that no unit builds because it is handled outside Construction (in Operation, say): write `none` in its units cell, and give its `traceability.json` row `Deferred` with the reason and where it is handled as the `target`. `N/A` does not settle it.
- A finished unit keeps its built work as it is: give it no new story or criterion.
- Coverage check: every listed ID is assigned and every unit has rows.

**traceability.json**
List every upstream ID: every `USx.y` when `stories.md` exists, otherwise every `FR` ID Requirements Analysis recorded (through its `FR{n}.{m}` IDs for a requirement with sub-requirements). Give each a `status` and `target`: each `OK` target is one unit ID or construction directory that also appears on that ID's row in `unit-of-work-story-map.md`. An ID no unit covers gets `GAP`; resolve every `GAP` before finishing.

```json
{
  "stage": "units-generation",
  "upstream_ids": ["US1.1", "US1.2"],
  "coverage": [
    { "id": "US1.1", "status": "OK", "target": "U1" },
    { "id": "US1.2", "status": "GAP" }
  ]
}
```

Each markdown artifact ends with `## Assumptions & Open Questions` (write `None.` if there are none).

### Step 4: Review

The reviewer (`legion-architecture-reviewer`) checks the artifacts, the edge block and the traceability, at most twice. Fix what it finds.

### Last Step: Finish

Show the user a one-line summary: how many units, their kinds, and how many stories were assigned. Then run `legion run done units-generation`. Under `approvals=strict` the engine stops there for the user's approval; otherwise the run continues on its own.
