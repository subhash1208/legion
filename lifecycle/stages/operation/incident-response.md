---
slug: incident-response
phase: operation
execution: CONDITIONAL
condition: Execute when operational runbooks and incident response procedures are needed
lead_agent: operations
support_agents: []
mode: inline
summary_confirmation: required
produces:
  - runbooks
  - incident-plan
  - escalation-matrix
  - incident-response-questions
consumes:
  - artifact: dashboards
    required: true
  - artifact: alarms
    required: true
  - artifact: reliability-design
    required: true
  - artifact: security-design
    required: true
  - artifact: infrastructure-specification
    required: true
requires_stage:
  - observability-setup
scopes:
  - enterprise
  - feature
  - workshop
inputs: Observability setup from observability-setup stage, NFR design from nfr-design stage, infrastructure design from infrastructure-design stage
outputs: runbooks.md, incident-plan.md, escalation-matrix.md, incident-response-questions.md under .legion/operation/incident-response/
---

<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: 578aa0698e6e6cef1471eba5937083f24295a7c3 -->
# Incident Response & Runbook Generation

Lead: `operations`. Prepare for things going wrong: the likely failures, who does what, and how to recover. If the work does not need runbooks or incident procedures, run `legion run skip incident-response --reason "<plain reason>"` and stop.

## Steps

### Step 1: Load Prior Context

- Read the monitoring setup from `.legion/operation/observability-setup/`.
- Read the NFR design from `.legion/construction/nfr-design/`.
- Read the infrastructure design from `.legion/construction/infrastructure-design/`.

### Step 2: Settle the Open Points

Write `.legion/operation/incident-response/incident-response-questions.md` with these questions, each with the answer you can support:
- What are the most likely failure modes?
- What are the escalation paths and on-call arrangements?
- What recovery can be automated?
- How is the team and the users told during an incident?
- What are the recovery time and data-loss targets (RTO and RPO)?

If you use `[Answer]:` tags, fill every one with the decided answer or a stated assumption; never leave one blank. This stage decides for itself. A budget, a stack choice or a security choice goes to the user through `legion run wait "<question>"`.

### Step 3: Write the Artifacts

Under `.legion/operation/incident-response/` write:
- `runbooks.md`: step-by-step recovery for each likely failure, including the automated remediation, backup and disaster recovery procedures. If the host is AWS, `legion-aws-platform` can supply the host-specific automation.
- `incident-plan.md`: how an incident is declared, run, communicated and reviewed afterwards.
- `escalation-matrix.md`: who is called, in what order, for which severity.

Runbooks may name destructive or paid steps (a restore over live data, a failover). Any restore, failover or rollback needs the user's yes first, with the exact command named in the question; on a yes, run `legion run approve irreversible --said "<their exact words>"` (or `legion run approve deploy --said "<their exact words>"` for a redeploy). Mark each such step in the runbook accordingly.

### Last Step: Finish

Show the user a one-line summary: the failure modes covered and the recovery targets. Then run `legion run done incident-response`. Under `approvals=strict` the engine stops there for the user's approval; otherwise the run continues on its own.
