---
slug: feedback-optimization
name: Feedback & Optimization
phase: operation
execution: CONDITIONAL
condition: Execute when ongoing operational monitoring and optimization are needed
lead_agent: operations
support_agents:
  - aws-platform
mode: inline
summary_confirmation: required
produces:
  - slo-report
  - cost-analysis
  - drift-report
  - feedback-loop
  - feedback-optimization-questions
consumes:
  - artifact: dashboards
    required: true
  - artifact: alarms
    required: true
  - artifact: slo-config
    required: true
  - artifact: deployment-log
    required: true
  - artifact: load-test-results
    required: false
  - artifact: incident-plan
    required: false
requires_stage:
  - observability-setup
  - deployment-execution
  - incident-response
  - performance-validation
scopes:
  - enterprise
  - feature
  - workshop
inputs: All Operation phase artifacts, production monitoring data
outputs: slo-report.md, cost-analysis.md, drift-report.md, feedback-loop.md, feedback-optimization-questions.md under .legion/operation/feedback-optimization/
---

<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: 3858f2e3864663f4b5c41555fc3eca8b79c99f3e -->
# Continuous Feedback & Optimization

Lead: `operations`. Look at how the running system is doing against its goals, find what to improve, and feed it back into the next round of work. If nothing is running yet, run `legion run skip feedback-optimization --reason "<plain reason>"` and stop.

## Steps

### Step 1: Load Prior Context

- Read the monitoring setup from `.legion/operation/observability-setup/`.
- Read the load test results from `.legion/operation/performance-validation/`.
- Read the SLO configuration and the infrastructure design (to compare against what is actually running).

### Step 2: Settle the Open Points

Write `.legion/operation/feedback-optimization/feedback-optimization-questions.md` with these questions, each with the answer the evidence supports:
- Are the SLOs being met? How fast is the error budget burning?
- Are there cost optimization opportunities?
- Is there configuration or infrastructure drift?
- What user behavior suggests new features or issues?
- What operational toil can be automated?

If you use `[Answer]:` tags, fill every one with the decided answer or a stated assumption; never leave one blank. This stage decides for itself. A budget, a stack choice or a security choice goes to the user through `legion run wait "<question>"`.

### Step 3: Write the Artifacts

Under `.legion/operation/feedback-optimization/` write:
- `slo-report.md`: SLO compliance and error budget.
- `cost-analysis.md`: where the money goes and what to cut, from your host's billing and advisory tools. If the host is AWS, `legion-aws-platform` can do this.
- `drift-report.md`: differences between the designed and the running configuration.
- `feedback-loop.md`: operational insights and improvement proposals, written as the starting input for the next round of work.

Suggesting an optimization is fine. Making a change that spends money or cannot be undone needs the user's yes first (`legion run approve spend|irreversible --said "<their exact words>"`).

### Last Step: Finish

Show the user a one-line summary: the SLO status and the top improvements. Then run `legion run done feedback-optimization`. Under `approvals=strict` the engine stops there for the user's approval; otherwise the run continues on its own.

This is the last stage of the lifecycle. The feedback loop document is what a new run starts from if the user chooses to keep iterating.
