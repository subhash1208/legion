---
slug: infrastructure-design
phase: construction
execution: CONDITIONAL
condition: Infrastructure services need mapping, deployment architecture required, or cloud resources needed. Skip if no infrastructure changes and infrastructure already defined.
lead_agent: architect
support_agents:
  - devsecops
  - compliance
mode: inline
summary_confirmation: required
reviewer: architecture-reviewer
reviewer_max_iterations: 2
produces:
  - infrastructure-specification
  - monitoring-design
  - cicd-pipeline
  - traceability
produces_kinds:
  infrastructure-specification: [service, ui, packaging]
  monitoring-design: [service, ui, packaging]
  cicd-pipeline: [service, ui, packaging, library]
  traceability: [service, ui, packaging, library]
consumes:
  - artifact: performance-design
    required: true
  - artifact: security-design
    required: true
  - artifact: scalability-design
    required: true
  - artifact: reliability-design
    required: true
  - artifact: observability-design
    required: true
  - artifact: logical-components
    required: true
  - artifact: components
    required: true
  - artifact: functional-spec
    required: true
  - artifact: contract-summary
    required: false
requires_stage:
  - units-generation
  - nfr-design
scopes:
  - enterprise
  - feature
  - mvp
  - infra
  - classic
  - workshop
inputs: NFR design artifacts, domain design components.md, functional design
outputs: infrastructure-specification.md (deployment, services, shared; tabular), monitoring-design.md (tabular), cicd-pipeline.md, traceability.json under .solis/construction/infrastructure-design/
---

<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: b1e582db84de33b57ca957da27c45d62220a0b12 -->
# Infrastructure Design

Lead: `architect`, supported by `solis-devsecops` and `solis-compliance`. This stage runs inline: the conductor dispatches the support agents for their parts. Map the design onto the infrastructure it needs, for whatever host the project runs on. Use `solis-aws-platform` only when the host is AWS. If there are no infrastructure changes and the infrastructure is already defined, run `solis run skip infrastructure-design --reason "<plain reason>"` and stop.

This is a design stage. Artifacts describe what infrastructure is needed and why, not code. Complete infrastructure-as-code, full function handlers and policy documents belong in code-generation, which runs after this stage. Keep code to short illustrative snippets (pseudocode or interface level, 15 lines at most).

Construction runs once for the whole project. If the work has units of work, give each unit its own rows or section.

## Steps

### Step 1: Read the Prior Artifacts

Read, when they exist:
- `.solis/construction/nfr-design/` and `.solis/construction/nfr-requirements/`
- `.solis/construction/functional-design/`
- `.solis/inception/domain-design/components.md`
- `.solis/inception/contract-design/contract-summary.md` (sync, async or shared-store boundaries drive networking, messaging and shared resources)

When a smaller work type skipped those stages, derive the component topology from the requirements and, on brownfield, `.solis/inception/reverse-engineering/`. Never invent the content of a missing artifact.

### Step 2: Settle the Open Points

Decide each of these from the inputs:
- Deployment strategy (containers, serverless, VMs, hybrid, regions)
- Compute, storage and networking (sizing, topology, latency)
- Monitoring (metrics, logging, tracing, alert thresholds), using your host's monitoring
- CI/CD pipeline (build stages, deployment strategy, rollback)
- Secrets management (where secrets live, rotation)
- Scaling policy (triggers, capacity limits, cost limits)

Write each open point and the answer you can support under `## Assumptions` in `infrastructure-specification.md`. If you use `[Answer]:` tags, fill every one with the decided answer or a stated assumption; never leave one blank. Replace vague answers ("cloud-based", "auto-scale", "standard monitoring") with something specific, and settle contradictions. This stage decides for itself. A budget, a stack choice or a security choice goes to the user through `solis run wait "<question>"`. Provisioning anything or spending money needs an approval and never happens in this stage.

### Step 3: Design the Infrastructure

- **Deployment architecture**: compute model, networking, storage, environments (dev, staging, prod)
- **Infrastructure services**: databases (type, sizing, replication), caches, queues, search, CDN, DNS, load balancers
- **Monitoring and observability**: metrics, log aggregation, tracing, alerts, dashboards, SLI/SLO tracking
- **CI/CD pipeline**: build, test and deploy stages, promotion between environments, rollback, feature flags, artifact management

### Step 4: Write the Artifacts

Write these under `.solis/construction/infrastructure-design/`. Keep the content tabular: deployment, services and shared sections are tables, and monitoring is tabular wherever it can be. Prose is for rationale only.

**1. `infrastructure-specification.md`**: deployment, infrastructure services and shared resources in one document:
- **Deployment**: `| Facet | Choice | Rationale |` with rows for compute model, networking, storage, environments, how the infrastructure is defined as code, and sizing.
- **Infrastructure Services**: `| Service | Role | Configuration | Notes |` (role: database, cache, queue, search, CDN, DNS, load balancer).
- **Shared Infrastructure** (only when several units share resources): `| Shared Resource | Owner Unit | Consumer Units | Access Boundary |`

**2. `monitoring-design.md`**: the host-specific monitoring that implements `observability-design.md`:
- **Metrics and KPIs**: `| Metric | Source | Threshold | Why it matters |`
- **Alerts**: `| Alert | Condition | Severity | Routes to |`
- **SLIs and SLOs**: `| SLI | SLO target | Measurement window |`
- **Logs and Tracing**: log aggregation and tracing setup, and dashboards (short prose or a small table)

**3. `cicd-pipeline.md`**: build stages, test integration, deployment strategy (blue-green, canary, rolling), rollback, environment promotion, and secrets handling in CI/CD. An ordered list is fine here; use a table for the stage-to-gate mapping.

Write `traceability.json` in the same folder. It lists in `upstream_ids` every `NFRx.y` of NFR Design (if NFR Design did not run, of NFR Requirements; if neither ran, every `NFRn` Requirements Analysis recorded). Map each design decision that needs infrastructure to the concrete resource or setting as its `target`; mark one that needs none `N/A` with the reason. Resolve every `GAP` before finishing.

```json
{
  "stage": "infrastructure-design",
  "upstream_ids": ["NFR1.1", "NFR3.1"],
  "coverage": [
    { "id": "NFR1.1", "status": "OK", "target": "managed cache cluster" },
    { "id": "NFR3.1", "status": "N/A", "target": "no infrastructure needed" }
  ]
}
```

### Step 5: Review

The reviewer (`solis-architecture-reviewer`) checks the artifacts and the traceability. Each round starts with `solis run review infrastructure-design`, which the engine counts (see the reviewer protocol). Fix what it finds.

### Last Step: Finish

Show the user a one-line summary of the infrastructure decisions and services chosen. Then run `solis run done infrastructure-design`. Under `approvals=strict` the engine stops there for the user's approval; otherwise the run continues on its own.
