---
slug: deployment-pipeline
phase: operation
execution: CONDITIONAL
condition: Execute when CD pipeline needs creation or significant modification
lead_agent: pipeline-deploy
support_agents: []
mode: inline
summary_confirmation: required
produces:
  - cd-config
  - deployment-strategy
  - rollback-runbook
  - deployment-pipeline-questions
consumes:
  - artifact: ci-config
    required: true
  - artifact: quality-gates
    required: true
  - artifact: infrastructure-specification
    required: true
  - artifact: cicd-pipeline
    required: true
requires_stage:
  - ci-pipeline
  - infrastructure-design
scopes:
  - enterprise
  - feature
  - infra
  - bugfix
  - refactor
  - security-patch
  - workshop
  - express
inputs: CI pipeline config from ci-pipeline stage, infrastructure design from infrastructure-design stage
outputs: cd-config.md, deployment-strategy.md, rollback-runbook.md, deployment-pipeline-questions.md under .legion/operation/deployment-pipeline/
---

<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: 53febcfb25cea166129de62002610a6822beaa93 -->
# Deployment Pipeline Configuration

Lead: `pipeline-deploy`. Design and write the continuous delivery pipeline: how a build reaches each environment, with what gates, and how to undo it. Writing the pipeline is not deploying; running it needs the approval described in the deployment-execution stage. If the repository's existing pipeline is already adequate, run `legion run skip deployment-pipeline --reason "<plain reason>"` and stop.

## Steps

### Step 1: Load Prior Context

- Read the CI config and quality gates from `.legion/construction/ci-pipeline/` (if they exist).
- Read the infrastructure design from `.legion/construction/infrastructure-design/` (if it exists).
- Read the deployment-related NFRs from `.legion/construction/nfr-design/` (if they exist).

Some work types skip CI or infrastructure design on purpose. Then inspect the existing pipeline and infrastructure configuration in the repository, and the approved requirements, build and test results and deployment files (a Dockerfile, a service manifest, infrastructure code). If no deployable target exists, skip the stage as above. Design only against evidence that exists; never invent a missing CI or infrastructure artifact. Ask for the deployment host and the budget only if they are not already decided in earlier artifacts, through `legion run wait "<question>"`.

### Step 2: Settle the Open Points

Write `.legion/operation/deployment-pipeline/deployment-pipeline-questions.md` with these questions, each with the answer you can support:
- What deployment strategy (blue/green, canary, rolling)?
- What promotion gates between environments (dev, staging, production)?
- What approval workflow applies to production?
- What rollback procedure?
- What feature flag strategy, if any (your host's flag service or a config flag)?

If you use `[Answer]:` tags, fill every one with the decided answer or a stated assumption; never leave one blank. This stage decides for itself. A budget, a stack choice or a security choice goes to the user through `legion run wait "<question>"`.

### Step 3: Write the Artifacts

Under `.legion/operation/deployment-pipeline/` write:
- `cd-config.md`: the pipeline configuration and the environment promotion matrix. Also create the real pipeline file in the repository when the plan calls for it.
- `deployment-strategy.md`: the strategy, the gates and the production approval step. State that every production deploy needs the user's recorded yes.
- `rollback-runbook.md`: the exact steps to undo a deployment, and how to tell when to do it. Rolling back changes production, so state that it needs the user's yes first (`legion run approve irreversible --said "<their exact words>"`) unless automatic rollback was approved with the deploy.

### Last Step: Finish

Show the user a one-line summary: the delivery strategy and the rollback plan. Then run `legion run done deployment-pipeline`. Under `approvals=strict` the engine stops there for the user's approval; otherwise the run continues on its own.
