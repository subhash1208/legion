---
slug: delivery-planning
phase: inception
execution: ALWAYS
condition: Always executes — capstone Inception stage, produces the detailed execution plan for Construction and Operation
lead_agent: product
support_agents:
  - architect
mode: inline
summary_confirmation: required
produces:
  - bolt-plan
  - team-allocation
  - risk-order-rationale
  - external-dependency-map
  - delivery-planning-questions
consumes:
  - artifact: requirements
    required: true
  - artifact: stories
    required: false
  - artifact: mockups
    required: false
  - artifact: components
    required: true
  - artifact: unit-of-work
    required: true
  - artifact: unit-of-work-dependency
    required: true
  - artifact: unit-of-work-story-map
    required: false
  - artifact: contract-summary
    required: false
  - artifact: team-practices
    required: false
requires_stage:
  - units-generation
scopes:
  - enterprise
  - feature
  - mvp
  - classic
  - workshop
inputs: All Inception artifacts (requirements, stories, mockups, architecture, units)
outputs: bolt-plan.md, team-allocation.md, risk-order-rationale.md, external-dependency-map.md, delivery-planning-questions.md under .legion/inception/delivery-planning/
---

<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: 7b64d6cdfb5d71772910b9c0bb56173898adbe10 -->
# Delivery Planning

Lead: `product`, supported by `architect`. The last Inception stage. Plan the Bolt sequence (a Bolt is one small, shippable slice of work, ending in something that runs): the order in which units of work go through Construction. Units Generation produced the dependency graph (what can depend on what); this stage chooses a path through it. Economic value cannot be derived from the graph, so the choice is recorded with its reasoning.

## Steps

### Step 1: Load Prior Context

Read the Inception artifacts:
- Requirements from `.legion/inception/requirements-analysis/`
- User stories from `.legion/inception/user-stories/`
- Component catalogue from `.legion/inception/domain-design/components.md`
- Units from `.legion/inception/units-generation/`
- Contracts from `.legion/inception/contract-design/contract-summary.md` (if produced). Contract ownership and open contract questions shape Bolt order and the walking skeleton.
- Team formation from `.legion/ideation/team-formation/` (if it exists)

If practices-discovery ran, read its `## Way of Working`, `## Walking Skeleton` and `## Deployment` sections from `.legion/memory/project.md` and use them: the base branch and merge strategy, whether the first Bolt should be a thin end-to-end slice, and the stance on running Bolts in parallel. If practices-discovery was skipped, use sensible defaults and say so in the plan.

### Step 2: Terms to Explain

Whenever one of these terms first appears in a file or in a message to the user, define it in one clause in the same sentence. Each file must stand alone.

- **Bolt**: one build pass over a piece of the work, ending in something that runs. It covers one or more units of work, a definition of done, a confidence hypothesis, and an owner. The first user-facing mention should read as the term plus that clause; later mentions can say just "Bolt".
- **Confidence hypothesis**: the observable behaviour that shipping the Bolt confirms or refutes (for example "latency stays under 200 ms at 1,000 requests per second" or "users finish signup without support tickets").
- **WSJF** (Weighted Shortest Job First): sequence score = (user-business value + time criticality + risk-reduction value) divided by job size. Higher scores ship first.
- **Walking skeleton**: the smallest working end-to-end slice through the relevant integration points, built first to prove the pieces connect.

If a term cannot be explained in a clause, use plain words instead.

### Step 3: Settle the Open Points

Write `.legion/inception/delivery-planning/delivery-planning-questions.md`. Record the answer you can support from the inputs, and mark an assumption where the inputs are silent. If you use `[Answer]:` tags, fill every one with the decided answer or a stated assumption; never leave one blank.

Strategic points (one answer for the project):
- What to build first: the riskiest parts, the most valuable parts, a thin end-to-end slice, or a mix? If a mix, which approach applies where.
- Whether to score and rank with a formal model (WSJF-style), and how much weight goes on risk, value and size.
- How big one Bolt is: a single unit, several related units, or thin slices across units.
- Whether Bolts can be built at the same time or must go one after another.
- What outside this team could hold things up (APIs, data, approvals, another team's hand-off). For each one: who owns it, how long it takes, which Bolt it blocks, and what to do if it slips.
- What worries the user most about this build, so it is tackled early.

Per-Bolt points:
- Which units of work does this Bolt bundle?
- Is it the walking skeleton? If yes, which parts of the architecture does it prove out?
- What has to be true for it to count as done?
- What will shipping it tell us that we do not know yet?
- Who builds it? Use the teams from `team-formation` when that stage ran; otherwise `legion-implementer` builds every Bolt.

Check that the chosen sequence respects the dependency graph from Units Generation (with `architect` input). Flag every deviation from dependency order and justify it in the rationale artifact.

The graph in `unit-of-work-dependency.md` is what Construction follows. A marker only in `bolt-plan.md` does not change which unit is built first. When a walking skeleton applies, confirm that the first unit in the graph is the smallest working integrated slice, name its expected demo and the real project check that proves it end to end, and make its prerequisites explicit. If the decomposition cannot support that slice, go back to Units Generation before Construction.

The stage decides for itself. Only a budget, a stack choice, or a security choice that the inputs cannot settle goes to the user, through `legion run wait "<question>"`.

### Step 4: Write the Artifacts

Write these four files under `.legion/inception/delivery-planning/`. The user reads them, so each file defines its terms of art at first use and stands alone.

- `bolt-plan.md`: the ordered Bolts. Each entry gives the unit(s) of work, the walking-skeleton marker if it applies, the definition of done, the confidence hypothesis ("what will shipping this prove?") and the expected demo. End it with the project's **verification command**: a real project check (`pytest`, `npm test`, `make check`, or the project's equivalent) that the construction stage runs after each unit it builds (construction runs once for the whole project). It must cover every test level the project's testing rules require and the coverage check; when a required level cannot run on this machine (no container runtime, no running service), say which tests the command will not run and why. If no runnable check exists yet (a new project), say the first Construction stage will define it. Never invent a placeholder command.
- `team-allocation.md`: who builds each Bolt. Use the teams from `team-formation` when it ran; otherwise `legion-implementer` builds every Bolt. With more than one team this is the program board.
- `risk-order-rationale.md`: why the Bolts are in this order: WSJF-style scoring, a risk-first argument, a walking-skeleton-first argument, or a value-first argument, naming the heuristic used.
- `external-dependency-map.md`: gated items (external APIs, data availability windows, approval lead times, hand-offs from other teams) mapped to the Bolts that consume them. Keep it short or empty when the work is fully self-contained.

Each artifact ends with `## Assumptions & Open Questions` (write `None.` if there are none).

### Step 5: Check the Phase Boundary

Before Construction starts, check Inception is complete. Read the `traceability.json` of each Inception stage that ran:

- `.legion/inception/user-stories/traceability.json`
- `.legion/inception/domain-design/traceability.json`
- `.legion/inception/units-generation/traceability.json`

Contract Design has none (it owns formal contracts, not requirement coverage). Confirm no unresolved findings remain: no `GAP` rows, no orphans, no invalid targets, no missing upstream IDs. Write the consolidated result to `.legion/inception/delivery-planning/phase-check-inception.md` with a pass or fail verdict at the top. If any finding remains, go back to the owning stage and fix it before finishing.

### Step 6: Review

The reviewer (`legion-product-lead`) checks the artifacts, at most twice. Fix what it finds.

### Last Step: Finish

Show the user a one-line summary: how many Bolts, which one goes first and why. Then run `legion run done delivery-planning`. Under `approvals=strict` the engine stops there for the user's approval; otherwise the run continues on its own.
