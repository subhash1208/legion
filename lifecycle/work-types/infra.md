---
name: infra
depth: Standard
keywords:
  - infrastructure
  - infra
description: Infrastructure changes
skeleton: on
guard_policy: off
learnings: on
summary_confirmation: on
plan_approval: on
collaborators: off
---

<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: 715c87a00e61968529e56e96e09ad453637cbe3f -->
# infra work type

Standard depth for infrastructure changes. Its path leans on the back half of the graph: it skips ideation and the
product-design inception and construction stages, and instead runs
practices-discovery, the NFR design pass, infrastructure-design,
code-generation and build-and-test for the IaC, the CI pipeline, and the deployment
and observability set in operation.

## Why these stages, why skip those

Infrastructure work is not about product features, so ideation,
user-stories, domain-design, units-generation, and functional-design
are skipped. It is about how the system is provisioned and run, so the
operation stages (deployment-pipeline, environment-provisioning,
deployment-execution, observability-setup) plus the NFR and
infrastructure design that feed them are EXECUTE.

The IaC itself (CDK, Terraform, CloudFormation) is code, so code-generation
writes it, under the person's Plan Approval, from the infrastructure design.
It runs as one zero-Unit pass because units-generation is skipped.
build-and-test then runs the IaC's static checks and tests. Infrastructure
Design only describes the infrastructure, and Environment Provisioning only
applies the IaC that code-generation wrote; neither authors it.

`reverse-engineering` is SKIP here, because infra changes start from the
deployment topology, not the application source (`deploy` skips it too). Of the seven heavy
operation stages, infra runs four: deployment-pipeline, environment-provisioning,
deployment-execution and observability-setup. `enterprise` and `workshop` also run
operation, and run more of it.

## Membership

Keyword triggers: `infrastructure`, `infra`. Initialization,
practices-discovery, requirements-analysis, the NFR + infrastructure
design stages, code-generation, build-and-test, ci-pipeline, and the
deployment/provisioning/observability operation stages execute.
