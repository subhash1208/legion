---
slug: deployment-execution
phase: operation
execution: CONDITIONAL
condition: Execute after deployment pipeline and environment are ready
lead_agent: pipeline-deploy
support_agents:
  - implementer
mode: inline
summary_confirmation: required
produces:
  - deployment-log
  - smoke-test-results
  - health-check-report
  - deployment-execution-questions
consumes:
  - artifact: cd-config
    required: true
  - artifact: deployment-strategy
    required: true
  - artifact: environment-inventory
    required: true
  - artifact: build-test-results
    required: true
requires_stage:
  - deployment-pipeline
  - environment-provisioning
scopes:
  - enterprise
  - feature
  - infra
  - bugfix
  - refactor
  - security-patch
  - workshop
  - express
inputs: CD pipeline config from deployment-pipeline stage, provisioned environments from environment-provisioning stage, built artifacts from Construction
outputs: deployment-log.md, smoke-test-results.md, health-check-report.md, deployment-execution-questions.md under .legion/operation/deployment-execution/
---

<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: d8f707a34840b75cc0e1f99ed38ee3f1244cbe1a -->
# Deployment Execution

Lead: `pipeline-deploy`, with `legion-implementer` for fixes. Push the built artifacts to the target environment, check that they work, and record what happened. If there is no real deployment target, run `legion run skip deployment-execution --reason "<plain reason>"` and stop.

## Steps

### Step 1: Load Prior Context

- Read the CD config, deployment strategy and rollback runbook from `.legion/operation/deployment-pipeline/` (if they exist).
- Read the environment inventory from `.legion/operation/environment-provisioning/` (if it exists).
- Read the build and test results from `.legion/construction/build-and-test/` (if they exist).

Some work types skip environment provisioning or the deployment pipeline on purpose, or the pipeline already in the repository is adequate. In that case those artifacts are absent: read the real pipeline configuration in the repository and the target environments it names. Never invent an environment inventory or a deployment path. If nothing identifies a real target, skip the stage as above. Ask for the deployment host and the budget only if they are not already decided in earlier artifacts, through `legion run wait "<question>"`.

### Step 2: Pre-Deployment Checks and Questions

Write `.legion/operation/deployment-execution/deployment-execution-questions.md` with these questions, each with the answer you can support:
- Are all pre-deployment checks passing?
- Are database migrations required and tested?
- Are dependent services available and healthy?
- What is the deployment window?

If you use `[Answer]:` tags, fill every one with the decided answer or a stated assumption; never leave one blank. This stage decides for itself. A budget, a stack choice or a security choice goes to the user through `legion run wait "<question>"`.

If the host is AWS, hand the identity and credential check to `legion-aws-platform` before anything else, and keep account IDs and full ARNs out of every artifact (last four digits at most). If a credential check fails at any point, including a token that expires mid-deploy, stop, tell the user plainly what failed and how to fix it through `legion run wait "<question>"`, and check again before going on.

### Step 3: Get the User's Approval, then Deploy

Deploying is never automatic. Ask the user in plain words, in one question: what will be deployed, to which environment, at what cost if any, and that you will roll back automatically with the runbook if it fails ("deploy, and roll back automatically if it fails"). Wait for an explicit yes through `legion run wait "<question>"`. When the user says yes, record both with their exact words: `legion run approve deploy --said "<their exact words>"` and `legion run approve irreversible --said "<their exact words>"` (add `legion run approve spend --said "<their words>"` when the deployment costs money), and only then deploy. A guard blocks deploy, paid and destructive commands that have no recorded approval. If the user said yes to deploying but not to automatic rollback, a rollback needs its own plain-words question and `legion run approve irreversible --said "<their exact words>"` first. If the user declines, stop the step and run `legion run skip deployment-execution --reason "the user declined the deployment"`. If the answer is unclear, ask again with `legion run wait`.

Every migration must have a stated way back. A migration that drops or rewrites data, or cannot be undone, needs its own yes first: say in plain words what data is at risk, wait through `legion run wait "<question>"`, and run `legion run approve irreversible --said "<their exact words>"` before running it.

After the approval, push the artifacts through the pipeline, run the migrations if needed, run the smoke tests and validate the health checks. If a smoke test or health check fails, roll back with the runbook (covered by the approval above, or ask first as described) and report the failure; never press on.

### Step 4: Write the Artifacts

Under `.legion/operation/deployment-execution/` write:
- `deployment-log.md`: what was deployed, where, when, the approval, and any migration log.
- `smoke-test-results.md`: each smoke test and its result.
- `health-check-report.md`: the health checks and what they showed.

### Last Step: Finish

Show the user a one-line summary: what was deployed, where, and whether the checks passed. Then run `legion run done deployment-execution`. Under `approvals=strict` the engine stops there for the user's approval; otherwise the run continues on its own.
