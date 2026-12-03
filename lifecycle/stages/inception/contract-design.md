---
slug: contract-design
phase: inception
execution: CONDITIONAL
condition: Execute when the system has any formal contract to pin down — an inter-unit boundary (more than one unit that must integrate) OR a unit that exposes a public/external API consumed outside the system. Skip only for a single self-contained unit with no inter-unit boundaries and no externally consumed API.
lead_agent: architect
support_agents:
  - aws-platform
mode: inline
summary_confirmation: required
reviewer: architecture-reviewer
reviewer_max_iterations: 2
review_class: advisory
produces:
  - contract-summary
consumes:
  - artifact: unit-of-work
    required: true
  - artifact: unit-of-work-dependency
    required: true
  - artifact: components
    required: false
  - artifact: requirements
    required: false
requires_stage:
  - units-generation
scopes:
  - enterprise
  - feature
  - mvp
  - classic
  - workshop
inputs: .legion/inception/units-generation/unit-of-work.md, .legion/inception/units-generation/unit-of-work-dependency.md, .legion/inception/domain-design/components.md (if produced), .legion/inception/requirements-analysis/requirements.md
outputs: contract-summary.md under .legion/inception/contract-design/ — a human-readable overview of every contract (inter-unit boundaries and public/external APIs), each with a fenced spec block (OpenAPI / AsyncAPI / shared schema) inline
---

<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: 9d148f1c79b33310bd27477e164675eae3bffcb8 -->
# Contract Design

Lead: `architect`. Define the formal contracts the system must honour so work on different units can proceed in parallel with confidence. A contract is a formal agreement across a boundary: what data crosses it, in what shape, over what protocol, and what happens when things go wrong. Two kinds of boundary qualify:

- **Inter-unit boundaries**: the agreement between a provider unit and a consumer unit inside the system. Treat each like an agreement between two companies. It must be right from the start, because a wrong contract turns integration into rework.
- **Public or external API boundaries**: the agreement between a unit and a consumer outside the system (another team, a partner, the public internet). A single-unit system with no inter-unit edges still needs this contract pinned before Code Generation when it exposes such an API. No other stage owns the external API specification.

This stage runs once for the whole project, not per unit. It maps all boundaries at once, using the dependency graph from Units Generation to see which units talk to each other, plus each unit's externally consumed surface for public API contracts.

## Steps

### Step 0: Does This Stage Apply?

If the system has no inter-unit boundary and no externally consumed API (a single self-contained unit): then run `legion run skip contract-design --reason "<plain reason>"` and stop. Otherwise continue.

### Step 1: Load Prior Context

- `.legion/inception/units-generation/unit-of-work.md`: unit definitions and kinds
- `.legion/inception/units-generation/unit-of-work-dependency.md`: the dependency graph; every edge is a candidate contract
- `.legion/inception/domain-design/components.md` (if produced): entity shapes inform payload design
- `.legion/inception/requirements-analysis/requirements.md`: non-functional requirements shape response-time targets and error budgets

### Step 2: Settle the Open Points

Write `.legion/inception/contract-design/contract-design-questions.md`. For each point below, record the answer the inputs support, or the most conventional choice marked as an assumption. If you use `[Answer]:` tags, fill every one with the decided answer or a stated assumption; never leave one blank.

- Public or external API surface: which units expose an API consumed outside the system, and its shape. This is the single-unit trigger for this stage.
- Integration mechanism per boundary (synchronous REST/HTTP, async event or message, shared schema, gRPC, and so on)
- Contract ownership: which unit owns each spec
- Versioning and breaking-change policy
- Error, timeout and retry behaviour at each boundary

Scan the answers for vague wording and contradictions, and resolve them before moving on. If you use `[Answer]:` tags, fill every one with the decided answer or a stated assumption; never leave one blank. This stage decides for itself. Only a security choice that the inputs cannot settle goes to the user, through `legion run wait "<question>"`.

### Step 3: Write the Contract Summary

Write `.legion/inception/contract-design/contract-summary.md`. This single artifact carries both the readable overview and the contract specs.

**Contracts table**, one row per boundary (inter-unit and public/external):

`| # | Provider Unit | Consumer | Mechanism | Owner |`

For an external boundary, name the outside consumer in the Consumer column (for example `External: partner API`, `External: public web`).

**Per-contract spec**: for each boundary, a fenced code block with the actual spec in the right format:

- a fenced `yaml` OpenAPI block for synchronous REST/HTTP contracts
- a fenced `yaml` AsyncAPI block for event-driven or message-based contracts
- a fenced `yaml` shared-schema block for shared database or shared model contracts
- any other format that suits the integration mechanism

**Contract ownership rules**: a short list saying who owns each spec, how breaking changes are agreed, and how additive changes stay safe (consumers ignore unknown fields).

**Assumptions and open questions**: a table of unresolved contract points and which unit each blocks (`| Contract | Question | Blocks |`), plus the assumptions made in Step 2. Write `None.` if there are none.

### Step 4: Review

The reviewer (`legion-architecture-reviewer`) checks the summary, at most twice. Fix what it finds.

### Last Step: Finish

Show the user a one-line summary: how many contracts, which mechanisms, who owns them. Then run `legion run done contract-design`. Under `approvals=strict` the engine stops there for the user's approval; otherwise the run continues on its own.
