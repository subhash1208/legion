---
slug: environment-provisioning
phase: operation
execution: CONDITIONAL
condition: Execute when environments need provisioning or validation
lead_agent: pipeline-deploy
support_agents:
  - devsecops
  - compliance
mode: inline
summary_confirmation: required
produces:
  - environment-inventory
  - validation-report
  - environment-provisioning-questions
consumes:
  - artifact: infrastructure-specification
    required: true
  - artifact: cd-config
    required: true
requires_stage:
  - infrastructure-design
  - deployment-pipeline
scopes:
  - enterprise
  - infra
  - workshop
inputs: Infrastructure design from infrastructure-design stage, CD pipeline config from deployment-pipeline stage
outputs: environment-inventory.md, validation-report.md, environment-provisioning-questions.md under .solis/operation/environment-provisioning/
---

<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: af13d98f5db47b52a4926e25a900c7e4d4081911 -->
# Environment Provisioning

Lead: `pipeline-deploy`. Create and check the environments the application runs in, using the infrastructure code that code generation wrote and build and test checked. This stage applies that code; it does not author it. If no environment needs provisioning or checking, run `solis run skip environment-provisioning --reason "<plain reason>"` and stop.

## Steps

### Step 1: Load Prior Context

- Read the infrastructure design from `.solis/construction/infrastructure-design/`.
- Read the security requirements from `.solis/construction/nfr-requirements/`.

Ask for the deployment host and the budget only if they are not already decided in earlier artifacts, through `solis run wait "<question>"`.

### Step 2: Settle the Open Points

Write `.solis/operation/environment-provisioning/environment-provisioning-questions.md` with these questions, each with the answer you can support:
- Are all environments provisioned as the infrastructure design says?
- Are the network and access rules correct (networks, firewalls, who can reach what)?
- Are secrets stored in your host's secret store and injected correctly, never written into files?
- Is connectivity between accounts, networks or services validated?

If you use `[Answer]:` tags, fill every one with the decided answer or a stated assumption; never leave one blank. This stage decides for itself. A budget, a stack choice or a security choice goes to the user through `solis run wait "<question>"`.

### Step 3: Get the User's Approval, then Provision

Creating environments usually costs money and changes real systems. Ask the user in plain words: what will be created, where, and the expected cost. Wait for an explicit yes through `solis run wait "<question>"`. When the user says yes, run `solis run approve spend --said "<their exact words>"` (and `solis run approve irreversible --said "<their words>"` for anything that destroys or replaces existing resources, and `solis run approve deploy --said "<their words>"` when it touches a live environment). A guard blocks deploy, paid and destructive commands that have no recorded approval. If the user declines, stop the step and run `solis run skip environment-provisioning --reason "the user declined provisioning"`. If the answer is unclear, ask again with `solis run wait`.

After the approval, apply the infrastructure code to the target environments and validate the result. When a change is missing from that code, stop and name the gap rather than writing it here. If the host is AWS, hand the AWS-specific work to `solis-aws-platform`.

### Step 4: Write the Artifacts

Under `.solis/operation/environment-provisioning/` write:
- `environment-inventory.md`: each environment, what was created, and how to reach it (no secrets, no account IDs).
- `validation-report.md`: the infrastructure checks, the secrets audit and the environment health results.

### Last Step: Finish

Show the user a one-line summary: the environments created and the cost incurred. Then run `solis run done environment-provisioning`. Under `approvals=strict` the engine stops there for the user's approval; otherwise the run continues on its own.
