---
slug: observability-setup
phase: operation
execution: CONDITIONAL
condition: Execute when monitoring, dashboards, alarms, or tracing need configuration
lead_agent: operations
support_agents: []
mode: inline
summary_confirmation: required
produces:
  - dashboards
  - alarms
  - slo-config
  - log-queries
  - tracing-config
  - anomaly-config
  - observability-setup-questions
consumes:
  - artifact: performance-design
    required: true
  - artifact: security-design
    required: true
  - artifact: reliability-design
    required: true
  - artifact: monitoring-design
    required: true
  - artifact: infrastructure-specification
    required: true
requires_stage:
  - nfr-design
  - infrastructure-design
  - deployment-execution
scopes:
  - enterprise
  - feature
  - infra
  - workshop
  - express
inputs: NFR design from nfr-design stage, infrastructure design from infrastructure-design stage, deployed application
outputs: dashboards.md, alarms.md, slo-config.md, log-queries.md, tracing-config.md, anomaly-config.md, observability-setup-questions.md under .legion/operation/observability-setup/
---

<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: 84563dbfca5fe2fc9f51dad9dbe62f28fad702f2 -->
# Observability Setup

Lead: `operations`. Decide what to watch on the running system and set up your host's monitoring to do it: dashboards, alerts, service-level goals, logs and traces. If no deployed target exists, run `legion run skip observability-setup --reason "<plain reason>"` and stop.

## Steps

### Step 1: Load Prior Context

- Read the NFR design (the observability strategy) from `.legion/construction/nfr-design/`.
- Read the infrastructure design from `.legion/construction/infrastructure-design/`.
- Read the deployment log from `.legion/operation/deployment-execution/`.

Some work types skip NFR and infrastructure design. When those are absent, derive the minimum observable surface from the approved requirements, the application's configuration in the repository, the build and test results and the deployment evidence. Decide any missing SLO, signal, retention or escalation point yourself and write it down as an assumption; never invent a missing design artifact.

### Step 2: Settle the Open Points

Write `.legion/operation/observability-setup/observability-setup-questions.md` with these questions, each with the answer you can support:
- Which golden signals do we track (latency, traffic, errors, saturation)?
- Which SLOs and SLIs are defined?
- Which dashboards does the team need?
- What log retention and aggregation rules apply?
- What tracing is needed?

If you use `[Answer]:` tags, fill every one with the decided answer or a stated assumption; never leave one blank. This stage decides for itself. A budget, a stack choice or a security choice goes to the user through `legion run wait "<question>"`.

### Step 3: Write the Artifacts

Under `.legion/operation/observability-setup/` write the definitions for your host's monitoring (if the host is AWS, `legion-aws-platform` supplies the AWS-specific forms):
- `dashboards.md`: the dashboards and what each panel shows.
- `alarms.md`: each alert with its severity, where it is sent and how it escalates.
- `slo-config.md`: the SLO and SLI tracking setup.
- `log-queries.md`: the saved log queries.
- `tracing-config.md`: the tracing setup.
- `anomaly-config.md`: the anomaly detection setup.

Setting up monitoring that costs money (paid tiers, high-volume logs) needs the user's yes first with the cost stated (`legion run approve spend --said "<their exact words>"`).

### Last Step: Finish

Show the user a one-line summary: the signals, SLOs and alerts set up. Then run `legion run done observability-setup`. Under `approvals=strict` the engine stops there for the user's approval; otherwise the run continues on its own.
