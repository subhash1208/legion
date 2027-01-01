---
slug: nfr-design
name: NFR Design
phase: construction
execution: CONDITIONAL
condition: NFR Requirements was executed and NFR patterns need design. Skip if NFR Requirements was skipped.
lead_agent: architect
support_agents:
  - aws-platform
mode: inline
summary_confirmation: required
reviewer: architecture-reviewer
reviewer_max_iterations: 2
produces:
  - performance-design
  - security-design
  - scalability-design
  - reliability-design
  - observability-design
  - logical-components
  - traceability
produces_kinds:
  performance-design: [service, ui]
  scalability-design: [service]
  reliability-design: [service]
  observability-design: [service]
  logical-components: [service, ui, library]
consumes:
  - artifact: performance-requirements
    required: true
  - artifact: security-requirements
    required: true
  - artifact: scalability-requirements
    required: true
  - artifact: reliability-requirements
    required: true
  - artifact: observability-requirements
    required: true
  - artifact: tech-stack-decisions
    required: true
  - artifact: functional-spec
    required: true
  - artifact: contract-summary
    required: false
requires_stage:
  - units-generation
  - nfr-requirements
scopes:
  - enterprise
  - feature
  - mvp
  - infra
  - classic
  - workshop
inputs: NFR requirements artifacts, functional design artifacts
outputs: performance-design.md, security-design.md, scalability-design.md, reliability-design.md, observability-design.md, logical-components.md, traceability.json under .solis/construction/nfr-design/
---

<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: 032cd48f4f2c6b28809acd481987d9b476438244 -->
# NFR Design

Lead: `architect`, supported by `solis-aws-platform` only when the host is AWS. Turn the NFR requirements into concrete design patterns. If NFR Requirements was skipped, run `solis run skip nfr-design --reason "<plain reason>"` and stop.

This is a design stage. Artifacts describe architectural patterns, strategies and decisions, not code. Complete implementations (middleware, interceptors, retry libraries, encryption routines) belong in code-generation. Keep code to short illustrative snippets (pseudocode or interface level, 15 lines at most) that clarify a design decision.

Construction runs once for the whole project. If the work has units of work, give each unit its own section in each artifact.

## Steps

### Step 1: Read the Prior Artifacts

Read, when they exist:
- `.solis/construction/nfr-requirements/`
- `.solis/construction/functional-design/`
- `.solis/inception/contract-design/contract-summary.md` (the integration mechanism and failure behaviour at each boundary drive the resilience and scaling patterns)
- `.solis/inception/domain-design/components.md` (architectural context)

When a smaller work type skipped those design stages, derive the architectural context from the NFR requirements and, on brownfield, `.solis/inception/reverse-engineering/`. Never invent the content of a missing artifact.

### Step 2: Settle the Design Questions

Decide each of these from the inputs:
- Resilience patterns (circuit breakers, bulkheads, fallback strategies)
- Scalability patterns (horizontal or vertical, data partitioning, caching tiers)
- Performance optimization (latency budgets, throughput targets, resource pooling)
- Security approach (defense in depth, zero trust, encryption standards)
- Observability approach (metrics and SLI/SLO targets, structured logging, tracing depth, alerting, dashboards)
- Logical component boundaries (service isolation, failure domains, blast radius)

Write each question and the answer you can support under `## Assumptions` in `logical-components.md`. If you use `[Answer]:` tags, fill every one with the decided answer or a stated assumption; never leave one blank. Scan the answers for vague wording and contradictions, and settle them. This stage decides for itself. Only a problem you cannot infer, a budget, a stack choice, or a security choice goes to the user, through `solis run wait "<question>"`.

### Step 3: Design the NFR Solutions

Design a concrete solution for each category:
- **Performance**: caching, query optimization, connection pooling, async processing, CDN use, lazy loading, pagination
- **Security**: authentication flows, authorization model, encryption at rest and in transit, input validation, CSRF and XSS protection, secrets management, audit logging
- **Scalability**: scaling approach, load balancing, data partitioning, queue-based decoupling, stateless design
- **Reliability**: circuit breakers, retry policies with backoff, health checks, graceful degradation, failover, data replication
- **Observability**: metrics, structured logging, distributed tracing, alert rules, dashboards, SLI/SLO tracking, correlation ID propagation

### Step 4: Write the Artifacts

Write these under `.solis/construction/nfr-design/`:

- **performance-design.md**: caching architecture, optimization strategies, resource pooling, async patterns, performance budgets
- **security-design.md**: authentication and authorization architecture, encryption design, input validation, security headers, compliance controls
- **scalability-design.md**: scaling architecture, load distribution, partitioning, capacity thresholds, scaling rules
- **reliability-design.md**: resilience patterns, circuit breaker settings, retry policies, health checks, failover, backup strategy
- **observability-design.md**: metrics collection, structured logging, tracing, alert rules and escalation, dashboards, SLI/SLO definitions, correlation IDs
- **logical-components.md**: the logical component inventory: service boundaries, failure domains, blast radius, isolation, shared resources. It bridges NFR design and Infrastructure Design by showing where each NFR pattern applies.

Write every category file. When a category has no design in this work, its file holds one line, "Not needed: <reason>", because the later stages read each file.

Write `traceability.json` in the same folder. It lists in `upstream_ids` every `NFRx.y` from the NFR requirements (if NFR Requirements did not run, every `NFRn` Requirements Analysis recorded). Map each to the concrete design solution as its `target`. Resolve every `GAP` before finishing.

```json
{
  "stage": "nfr-design",
  "upstream_ids": ["NFR1.1", "NFR1.2"],
  "coverage": [
    { "id": "NFR1.1", "status": "OK", "target": "cache with connection pooling" },
    { "id": "NFR1.2", "status": "OK", "target": "retry with backoff in reliability-design.md" }
  ]
}
```

### Step 5: Review

The reviewer (`solis-architecture-reviewer`) checks the artifacts and the traceability. Each round starts with `solis run review nfr-design`, which the engine counts (see the reviewer protocol). Fix what it finds.

### Last Step: Finish

Show the user a one-line summary of the design decisions per category. Then run `solis run done nfr-design`. Under `approvals=strict` the engine stops there for the user's approval; otherwise the run continues on its own.
