---
slug: ci-pipeline
name: CI Pipeline
phase: construction
execution: CONDITIONAL
condition: Execute when CI pipeline needs creation or significant modification. Skip if CI already exists and is adequate.
lead_agent: pipeline-deploy
support_agents: []
mode: inline
summary_confirmation: required
produces:
  - ci-config
  - quality-gates
  - ci-pipeline-questions
consumes:
  - artifact: code-summary
    required: true
  - artifact: build-and-test-summary
    required: true
  - artifact: build-test-results
    required: true
requires_stage:
  - build-and-test
scopes:
  - enterprise
  - feature
  - mvp
  - infra
  - workshop
inputs: Code generation output from code-generation stage, build/test results from build-and-test stage
outputs: ci-config.md, quality-gates.md, ci-pipeline-questions.md under .legion/construction/ci-pipeline/
---

<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: d0777fea2b6c9c9514fe385e51adba956ab3b60a -->
# CI Pipeline

Lead: `pipeline-deploy`. Set up the continuous integration pipeline that builds and tests the code on every change, for whichever CI system the project's host provides. If CI already exists and is adequate, run `legion run skip ci-pipeline --reason "<plain reason>"` and stop.

## Steps

### Step 1: Load Prior Context

- Read the build and test results from `.legion/construction/build-and-test/` (if they exist).
- Read the code summary from `.legion/construction/code-generation/code-summary.md` (if it exists).
- Read the CI design from `.legion/construction/infrastructure-design/cicd-pipeline.md` (if it exists).
- Read the project's existing CI configuration and build and test setup from the repository itself.

When code-generation or build-and-test did not run, their inputs are absent: base the pipeline on the build and test setup you detect in the repository. Never invent the content of a missing artifact.

### Step 2: Settle the Open Points

Write `.legion/construction/ci-pipeline/ci-pipeline-questions.md` with these questions, each with the answer you can support from the repository and the earlier artifacts:
- Which CI tool is in use or fits the host (GitHub Actions, GitLab CI, Jenkins, your host's own)?
- What is the branch strategy?
- Which quality gates are required before merge?
- Where are build artifacts stored?

If you use `[Answer]:` tags, fill every one with the decided answer or a stated assumption; never leave one blank. Check the choices against the existing infrastructure and the team's practices. This stage decides for itself. A budget, a stack choice or a security choice goes to the user through `legion run wait "<question>"`.

### Step 3: Write the Artifacts

Under `.legion/construction/ci-pipeline/` write:
- `ci-config.md`: the pipeline configuration (workflow YAML or the CI tool's equivalent) and the artifact storage setup. Also create the real pipeline file in the repository when the plan calls for it.
- `quality-gates.md`: the gates a change must pass before merge, each tied to a command.

### Step 4: Check the Construction Handoff

Read `.legion/construction/build-and-test/cross-unit-traceability.md`. Confirm that all code is built and tested, that no code-generation finding is unresolved, that the cross-unit FR, NFR and acceptance-criteria gate passed, and that the CI quality gates run the build and test commands Build and Test recorded. Write the verdict under `## Construction Check` in `quality-gates.md`. If any traceability file is missing or any finding is unresolved, say so in the verdict and name the stage that owns the fix.

### Last Step: Finish

Show the user a one-line summary: the CI tool and the gates. Then run `legion run done ci-pipeline`. Under `approvals=strict` the engine stops there for the user's approval; otherwise the run continues on its own.
