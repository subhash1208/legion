---
slug: nfr-requirements
name: NFR Requirements
phase: construction
execution: CONDITIONAL
condition: Performance, security, scalability, reliability, or observability requirements needed, or tech stack selection needed. Skip if no NFR requirements and tech stack already determined.
lead_agent: architect
support_agents:
  - devsecops
  - compliance
  - tester
mode: inline
summary_confirmation: required
reviewer: architecture-reviewer
reviewer_max_iterations: 2
produces:
  - performance-requirements
  - security-requirements
  - scalability-requirements
  - reliability-requirements
  - observability-requirements
  - tech-stack-decisions
  - traceability
produces_kinds:
  performance-requirements: [service, ui]
  scalability-requirements: [service]
  reliability-requirements: [service]
  observability-requirements: [service]
consumes:
  - artifact: functional-spec
    required: true
  - artifact: rules
    required: true
  - artifact: requirements
    required: true
  - artifact: contract-summary
    required: false
  - artifact: technology-stack
    required: false
    conditional_on: brownfield
requires_stage:
  - units-generation
  - functional-design
scopes:
  - enterprise
  - feature
  - mvp
  - infra
  - security-patch
  - classic
  - workshop
inputs: functional design artifacts, requirements.md, RE artifacts
outputs: performance-requirements.md, security-requirements.md, scalability-requirements.md, reliability-requirements.md, observability-requirements.md, tech-stack-decisions.md, traceability.json under .solis/construction/nfr-requirements/ (a category file that has no requirements holds one line, "Not needed: <reason>")
---

<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: 85cee4a40a46d7f838b83f8b6f942a158f1964a5 -->
# NFR Requirements

Lead: `architect`, supported by `solis-devsecops`, `solis-compliance` and `solis-tester`. Turn the quality targets (speed, security, scale, reliability, observability) and the tech stack into measurable requirements. If there are no NFR requirements and the stack is already settled, run `solis run skip nfr-requirements --reason "<plain reason>"` and stop.

Construction runs once for the whole project. If the work has units of work, give each unit its own section in each artifact; targets shared by every unit go in one shared section.

## Steps

### Step 1: Read the Prior Artifacts

Read, when they exist:
- `.solis/construction/functional-design/` (entities, rules, functional spec)
- `.solis/inception/requirements-analysis/requirements.md`
- `.solis/inception/contract-design/contract-summary.md` (its SLAs, retry and timeout settings and integration mechanisms constrain the NFR targets)
- For brownfield work, `.solis/inception/reverse-engineering/` (including the existing technology stack)

Smaller work types skip functional design by design. When its artifacts are absent, derive the NFR context from the requirements and the reverse-engineering artifacts. Never invent the content of a missing artifact.

### Step 2: Assess the NFR Categories

Look at the work across these categories:
- **Performance**: response times, throughput, latency, resource use
- **Security**: authentication, authorization, data protection, compliance
- **Scalability**: load, growth projections, scaling strategy
- **Reliability**: availability, fault tolerance, disaster recovery, data durability
- **Observability**: monitoring, logging, alerting, tracing

### Step 3: Settle the Open Points

For each unclear area, write the question and the answer you can support under `## Assumptions` in `tech-stack-decisions.md` (or in the category file the question belongs to). Focus on quantifiable targets and specific constraints. If you use `[Answer]:` tags, fill every one with the decided answer or a stated assumption; never leave one blank.

Scan the answers for vague wording ("fast enough", "highly available", "secure") and for contradictions between targets, and replace each with a number or a stated assumption. This stage decides for itself. Only a problem you cannot infer, a budget, a stack choice, or a security choice goes to the user, through `solis run wait "<question>"`. A stack choice the user has not approved yet is one of these: ask before you record it as decided.

### Step 4: Write the Artifacts

Write these under `.solis/construction/nfr-requirements/`:

- **performance-requirements.md**: response time targets, throughput, latency budgets, resource limits, benchmarks
- **security-requirements.md**: authentication, authorization model, data protection, compliance, threat considerations
- **scalability-requirements.md**: load projections, scaling triggers, capacity planning, data growth, concurrency targets
- **reliability-requirements.md**: availability targets (SLA and SLO), fault tolerance, backup and recovery, graceful degradation
- **observability-requirements.md**: monitoring, logging standards, tracing needs, alert thresholds, dashboards, SLI and SLO definitions
- **tech-stack-decisions.md**: each technology choice (languages, frameworks, databases, infrastructure tools) with its reason

Write every category file. When the work has no requirements for a category, its file holds one line, "Not needed: <reason>", because the design and validation stages read each file. Every detailed requirement inherits its inception NFR ID with a sub-number, such as `NFR4.1` and `NFR4.2`. Carry the ID on every requirement row.

Write `traceability.json` in the same folder. It lists in `upstream_ids` every inception `NFR{n}` that Requirements Analysis recorded (or, when User Stories did not run and the story map gives a unit NFR rows, the NFRs on those rows). Target the derived `NFRx.y` IDs. An NFR that does not apply is `N/A` in `coverage`, with the reason as its `target`. Resolve every `GAP` before finishing.

```json
{
  "stage": "nfr-requirements",
  "upstream_ids": ["NFR1", "NFR4"],
  "coverage": [
    { "id": "NFR1", "status": "OK", "target": "NFR1.1, NFR1.2" },
    { "id": "NFR4", "status": "N/A", "target": "no persistent data in this project" }
  ]
}
```

### Step 5: Review

The reviewer (`solis-architecture-reviewer`) checks the artifacts and the traceability. Each round starts with `solis run review nfr-requirements`, which the engine counts (see the reviewer protocol). Fix what it finds.

### Last Step: Finish

Show the user a one-line summary: the categories covered and the key targets. Then run `solis run done nfr-requirements`. Under `approvals=strict` the engine stops there for the user's approval; otherwise the run continues on its own.
