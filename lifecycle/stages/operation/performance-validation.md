---
slug: performance-validation
phase: operation
execution: CONDITIONAL
condition: Execute when NFR performance targets need validation under load
lead_agent: tester
support_agents: []
mode: inline
summary_confirmation: required
produces:
  - load-test-plan
  - load-test-results
  - nfr-validation-matrix
  - performance-validation-questions
consumes:
  - artifact: performance-requirements
    required: true
  - artifact: scalability-requirements
    required: true
  - artifact: performance-design
    required: true
  - artifact: scalability-design
    required: true
  - artifact: dashboards
    required: true
requires_stage:
  - nfr-requirements
  - nfr-design
  - observability-setup
scopes:
  - enterprise
  - feature
  - workshop
inputs: NFR requirements from nfr-requirements stage, NFR design from nfr-design stage, deployed application, observability data from observability-setup stage
outputs: load-test-plan.md, test-results.md, nfr-validation-matrix.md, performance-validation-questions.md under .legion/operation/performance-validation/
---

<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: 780c58b6cb4bbc3e3f743a2bc112f81eec58488f -->
# Performance Validation & Load Testing

Lead: `tester`. Check under load that the system meets its performance targets. If there are no performance targets to validate, run `legion run skip performance-validation --reason "<plain reason>"` and stop.

## Steps

### Step 1: Load Prior Context

- Read the NFR requirements from `.legion/construction/nfr-requirements/`.
- Read the NFR design from `.legion/construction/nfr-design/`.
- Read the monitoring configuration from `.legion/operation/observability-setup/`.

### Step 2: Settle the Open Points

Write `.legion/operation/performance-validation/performance-validation-questions.md` with these questions, each with the answer you can support:
- What are the expected traffic patterns (steady, peak, burst)?
- What are the target latency percentiles (p50, p95, p99)?
- What throughput must the system sustain?
- Where are the likely bottlenecks?

If you use `[Answer]:` tags, fill every one with the decided answer or a stated assumption; never leave one blank. This stage decides for itself. A budget, a stack choice or a security choice goes to the user through `legion run wait "<question>"`.

### Step 3: Design and Run the Tests

Design the load test plan and write it to `load-test-plan.md`. Run the tests against a production-like environment, never against production, and judge the results with your host's monitoring and tracing evidence. A load test that costs money, or that runs against a shared or live system, needs the user's yes first with the cost stated (`legion run approve spend --said "<their exact words>"`). If the user declines, say which targets could not be validated.

### Step 4: Write the Artifacts

Under `.legion/operation/performance-validation/` write:
- `load-test-plan.md`: the scenarios, the load and the pass criteria.
- `test-results.md`: latency, throughput and error rates, the bottleneck analysis, the auto-scaling check and capacity recommendations.
- `nfr-validation-matrix.md`: each target against the measured value, pass or fail.

A missed target that needs a design change is a defect: run `legion run reopen <slug> --reason "<plain reason>"` for the stage that owns the fix (never `legion run wait` for a defect).

### Last Step: Finish

Show the user a one-line summary: which targets passed and which missed. Then run `legion run done performance-validation`. Under `approvals=strict` the engine stops there for the user's approval; otherwise the run continues on its own.
