---
slug: domain-design
phase: inception
execution: CONDITIONAL
condition: Execute when new components or logical building blocks are needed. Skip when changes are modifications to existing components only.
lead_agent: architect
support_agents:
  - aws-platform
  - design
mode: inline
summary_confirmation: required
reviewer: architecture-reviewer
reviewer_max_iterations: 2
review_class: advisory
produces:
  - components
  - decisions
  - traceability
consumes:
  - artifact: requirements
    required: true
  - artifact: stories
    required: false
  - artifact: architecture
    required: false
    conditional_on: brownfield
  - artifact: component-inventory
    required: false
    conditional_on: brownfield
  - artifact: team-practices
    required: false
requires_stage:
  - requirements-analysis
  - refined-mockups
scopes:
  - enterprise
  - feature
  - mvp
  - classic
  - workshop
inputs: .solis/inception/requirements-analysis/requirements.md, .solis/inception/user-stories/stories.md (if produced), RE artifacts (if brownfield)
outputs: components.md (fenced ```yaml component catalogue plus a human-readable mermaid diagram and summary table), decisions.md (Architecture Decision Records), and traceability.json — all under .solis/inception/domain-design/
---

<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: 5e1a6d820b1593dabdc00f879862e60d87448780 -->
# Domain Design

Lead: `architect`, supported by `design` and (on an AWS host) `aws-platform`. Identify and detail the logical building blocks of the system, the components you will write code for. A component is a bounded piece of software with its own business logic, entities and lifecycle: code you write, not infrastructure you deploy. Databases, caches, queues and third-party services are dependencies of components, not components themselves.

This stage does not decide deployment topology (monolith, microservices, serverless); Units Generation does that. It also does not choose the tech stack or non-functional patterns; later stages do.

## Steps

### Step 0: Does This Stage Apply?

If the change only modifies existing components: then run `solis run skip domain-design --reason "<plain reason>"` and stop. Otherwise continue.

### Step 1: Load Prior Context

- `.solis/inception/requirements-analysis/requirements.md`
- `.solis/inception/user-stories/stories.md` (if produced)
- If brownfield: the reverse-engineering artifacts under `.solis/inception/reverse-engineering/`, especially `architecture.md`, `component-inventory.md` and `dependencies.md`

### Step 2: Settle the Design Points

Write `.solis/inception/domain-design/domain-design-questions.md`. For each point below, record the answer the inputs support, and mark anything you had to assume. If you use `[Answer]:` tags, fill every one with the decided answer or a stated assumption; never leave one blank.

- Component boundary decisions (what is a distinct building block, and why)
- Entity ownership (each entity has exactly one owning component; ambiguity is a design smell)
- Component responsibilities (what business logic each block owns)
- Interaction between components (which calls which, and why)
- How new components fit with existing ones (brownfield)
- UI component structure (if user-facing, informed by the design perspective)

Scan for vague wording and contradictions, and resolve them before moving on. If you use `[Answer]:` tags, fill every one with the decided answer or a stated assumption; never leave one blank. The stage decides for itself; only a security choice the inputs cannot settle goes to the user, through `solis run wait "<question>"`.

### Step 3: Write the Component Catalogue

Write `.solis/inception/domain-design/components.md`. This single file carries a machine-readable catalogue and a human-readable view.

**Entity depth.** Capture entities at the ownership-and-shape level only: which component owns each entity, its identifier, its attribute names, and any cross-component references. Do not specify data types, validation, allowed values or cardinality here; the full schema belongs to Functional Design (`entities.md`). Every entity has exactly one owning component. Resolve ambiguous ownership before finishing.

**Part A: the catalogue (a fenced `yaml` block near the top).** This is the source of truth; the human view below derives from it.

```yaml
components:
  - name: <ComponentName>              # PascalCase, unique
    summary: <one-line purpose>
    behaviour: >
      <business rules, validation logic, security constraints, key behaviours; be specific>
    responsibilities:
      - <what this component owns>
    depends_on:                        # components it CALLS ([] if none)
      - component: <OtherComponentName>
        interaction: <why / what for>
        style: <sync | async | event>
    dependents:                        # components that CALL this one ([] if none)
      - component: <OtherComponentName>
        interaction: <why / what for>
    external_dependencies:             # infrastructure or third-party services this component USES (optional)
      - name: <e.g. PostgreSQL | Redis | Stripe API>
        kind: <database | cache | queue | object-store | third-party-api | other>
        purpose: <what it is used for>
    entities:                          # entities owned by THIS component ([] if none)
      - name: <EntityName>
        identifier: <attribute that uniquely identifies it>
        attributes: [<attributeName>, <attributeName>]
        references:                    # entities in OTHER components this points to (optional)
          - entity: <OtherEntityName>
            owned_by: <OwningComponentName>
            relationship: <plain language, e.g. "each Order belongs to one Customer">
```

The catalogue must be well formed:
- Each component name is unique, and every `component:` or `owned_by` named anywhere is a declared component.
- No component depends on itself, and `depends_on` and `dependents` are symmetric (if A depends on B, B lists A as a dependent).
- Every entity is owned by exactly one component and has an identifier; every `references.entity` is declared under its `owned_by` component.
- The dependency graph has no cycles (explain any deliberate cycle in the Rationale).
- Infrastructure, databases, caches, queues and third-party services are `external_dependencies`, never components.

**Part B: the human-readable view (below the block).** Derive it from the catalogue:
- **Component Diagram**: a `mermaid` graph with one node per component and one labelled edge per `depends_on`.
- **Component Summary**: `| Component | Purpose | Depends On | Dependents | Entities Owned |`
- **Entity Ownership**: `| Entity | Owning Component | Identifier | Attributes | References |`
- **External Dependencies**: `| Component | Dependency | Kind | Purpose |`
- **Rationale**: a table explaining why each component is a separate building block (distinct lifecycle, concern, data ownership or change rate).

When a decomposition choice has more than one viable approach, weigh them before recording the decision:

- Option A, <name>: pros, cons, reversibility
- Option B, <name>: pros, cons, reversibility
- Recommendation: <option>, because <trade-off tied to responsibilities and change rate>

Pick the recommended option and record it with an **Alternatives Rejected** note in the Rationale. When only one decomposition is viable, say why and skip the comparison.

### Step 4: Record Architecture Decisions

Write `.solis/inception/domain-design/decisions.md`, the durable log of Architecture Decision Records. Record one ADR for every significant design choice made here: component-boundary decompositions, entity-ownership calls, cross-component interaction styles, and any deliberate dependency cycle. Each ADR has:

- **ADR-NNN: short title**
  - **Context**: the forces and constraints that made a decision necessary
  - **Decision**: what was chosen
  - **Consequences**: the trade-offs, good and bad
  - **Alternatives Rejected**: the other viable options and why they were not chosen

Number them in order (`ADR-001`, `ADR-002`, ...). If no significant decision was made, say so in a single ADR rather than leaving the file empty.

### Step 5: Record Traceability

Write `.solis/inception/domain-design/traceability.json`. List every upstream ID: every `USx.y` when `stories.md` exists, otherwise every `FR` ID that Requirements Analysis recorded (a requirement with sub-requirements is traced through its `FR{n}.{m}` IDs). Map each to the component or entity in `components.md` that realizes it. Those are the only identifiers this stage defines (method- and API-level targets come later, in Contract Design and Functional Design). An ID that no component realizes gets a `GAP` row; fix every `GAP` before finishing, or explain it.

```json
{
  "stage": "domain-design",
  "upstream_ids": ["US1.1", "US1.2"],
  "coverage": [
    { "id": "US1.1", "status": "OK", "target": "AuthComponent" },
    { "id": "US1.2", "status": "GAP" }
  ]
}
```

### Step 6: Review

The reviewer (`solis-architecture-reviewer`) checks the catalogue, the ADRs and the traceability. Each round starts with `solis run review domain-design`, which the engine counts (see the reviewer protocol). Fix what it finds.

### Last Step: Finish

Show the user a one-line summary: how many components, the key boundary decisions, and a pointer to `decisions.md`. Then run `solis run done domain-design`. Under `approvals=strict` the engine stops there for the user's approval; otherwise the run continues on its own. If Units Generation was skipped but the design needs it, say so in the summary and run `solis run next` to see the plan.
