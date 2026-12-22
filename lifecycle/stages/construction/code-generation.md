---
slug: code-generation
phase: construction
execution: ALWAYS
condition: Always executes; builds every unit of work inside this one stage.
lead_agent: implementer
support_agents: []
mode: subagent
reviewer: reviewer
reviewer_max_iterations: 2
produces:
  - code-generation-plan
  - unit-test-instructions
  - code-summary
  - traceability
consumes:
  - artifact: functional-spec
    required: false
  - artifact: rules
    required: false
  - artifact: entities
    required: false
  - artifact: contract-summary
    required: false
  - artifact: performance-design
    required: false
  - artifact: security-design
    required: false
  - artifact: infrastructure-specification
    required: false
  - artifact: unit-of-work
    required: true
  - artifact: requirements
    required: true
requires_stage:
  - units-generation
  - functional-design
  - nfr-requirements
  - nfr-design
  - infrastructure-design
scopes:
  - enterprise
  - feature
  - mvp
  - poc
  - bugfix
  - refactor
  - security-patch
  - infra
  - classic
  - workshop
  - express
inputs: all prior design artifacts
outputs: application code in the project, plus code-generation-plan.md, unit-test-instructions.md, code-summary.md, traceability.json under .legion/construction/code-generation/
---

<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: 11e4b184435ffde8b829b43b0553102c82c2027f -->
# Code Generation

Lead: `implementer`, reviewed by `legion-reviewer`. Plan the build, then write the production code. This stage runs as a subagent: you write the plan and the production code, and you never dispatch other agents or edit test files. The conductor dispatches `legion-tester` to write the test files, before you for test-first methodologies and after you for test-after, and dispatches `legion-reviewer` once the Step 5 files exist.

Construction runs once for the whole project. If the work has units of work, build them one after another inside this stage, with a section per unit in each artifact.

## Steps

### Critical Rules

- Application code goes to the project root, never under `.legion/`. The only change you make under `.legion/` is ticking each step's box in the plan as you finish the step.
- Brownfield: modify files in place. Never create copies like `ClassName_modified.java`.
- Files already in the project that this work did not create (a README, LICENSE, docs, configs) belong to the user, on a new project too. Leave them as they are and build around them. Notes on what you built with and how to run it go in `code-summary.md`. Change one of them only when the user asks or the work cannot be built without it, and name the change in the plan.
- Add `data-testid` attributes to interactive UI elements, for test automation.
- Measurable quality targets from NFR Requirements, NFR Design and the Testing Contract coverage floor are inputs, not suggestions. Never relax, lower or disable a defined target, including threshold settings in test or build configuration, to make a step pass. Surface the gap instead.
- Never apply, deploy or provision from this stage.
- Work in this order: plan (Step 2), plan approval (Step 3), generation (Step 4), the summary files (Step 5). The reviewer checks the finished work; it is dispatched only after the Step 5 files exist.

### Step 1: Read All Artifacts

Read, when they exist:
- `.legion/construction/functional-design/`, `nfr-requirements/`, `nfr-design/` and `infrastructure-design/`
- `.legion/inception/domain-design/components.md`
- `.legion/inception/contract-design/contract-summary.md`
- `.legion/inception/units-generation/unit-of-work.md` and `unit-of-work-story-map.md`
- `.legion/inception/requirements-analysis/requirements.md`

Smaller work types (bugfix, poc, refactor, security-patch, infra, express) skip Units Generation and the design stages by design. When those inputs are absent, scope the work from the requirements and the project; on brownfield also use `.legion/inception/reverse-engineering/`. Never invent the content of a missing artifact.

### Step 2: Plan

If an approved plan and test instructions already exist on disk (a resumed or looped-back build), build them as they are. Do not rewrite an approved plan unless the user asks.

Write `.legion/construction/code-generation/code-generation-plan.md` with a checkbox for each implementation step. Trace each step back to the requirement, story or rule it implements. The plan covers, as applicable:
- business logic, API or endpoint layer, repository or data access layer
- database migrations and schema changes
- unit tests and integration tests
- configuration files
- documentation (inline and API)
- deployment artifacts (Dockerfiles, infrastructure-as-code)

**Name every data-model element.** A step that creates or changes an object, entity, table, field or column names each one, with the requirement, acceptance criterion, business rule or design element that asks for it; a key, index or created or updated time that the element needs shares its reason. "Schema changes" with no names is not a plan step. An element that nothing upstream asks for goes under `## Assumptions`, one line each, naming the step that adds it and why the work needs it, and the Summary gets an `Adds:` line. A plan that adds no such element has no `Adds:` line.

When the deliverable is infrastructure-as-code (always in the `infra` work type), this stage writes it, from `infrastructure-specification.md` and `monitoring-design.md`. Its tests are the checks the tooling offers (assertion tests, `terraform test`, policy-as-code rules). Static checks (format and validate, synth, lint) are build steps that Build and Test runs. If the language has no line-coverage tool, say so in the plan rather than reporting a figure.

**Test files are required in the plan.** Scale them with the depth chosen in Requirements Analysis:
- **Minimal**: one test per requirement and a happy-path test per component. A bugfix or security-patch gets a targeted regression test at the narrowest level that reproduces the defect.
- **Standard**: 5 to 8 unit tests per component, plus integration test stubs at key boundaries.
- **Comprehensive**: 10 to 15 tests per component across unit, integration and end-to-end.

Add the work type's floor on top: `mvp`, `enterprise`, `feature` and `infra` also need 80% line coverage, and CI execution before merge when the plan runs CI Pipeline; `bugfix` and `security-patch` need the targeted regression with the existing suite green; `poc`, `refactor`, `workshop`, `classic` and `express` add nothing extra, and the existing suite stays green. The plan must include test files and the test configuration (for example `vitest.config`, `jest.config`, `pytest.ini`). Tests are not deferred to Build and Test, which verifies and extends them.

**Bugfix and security-patch order.** Reproduce the defect first and record the exact steps or command and its output; if it cannot be reproduced, say so and stop to ask instead of guessing a fix. Before changing a function, search for every caller and note any that rely on the current behaviour. The regression test must fail before the fix: record that failing run, then the passing run after it. Fix the root cause once, where it starts (shared code if that is where it lives), not at the first symptom.

**Testing Contract.** Put a `## Testing Contract` section in the plan that states, in one place:
- the methodology and order, taken from the user's testing rules in `.legion/memory/project.md` and the team practices in `.legion/inception/practices-discovery/` if they exist, otherwise test-after
- the exact unit-scoped command to run the tests
- the coverage floor and where it is checked
- the line "Run the selected tests in CI before merge." only when the plan runs CI Pipeline

Order the plan steps by the methodology:
- **TDD**: for each testable layer (data, repository, business logic, API, frontend), a Red step (the tester writes failing tests), a Green step (you write minimal code), then Refactor while green.
- **BDD**: executable scenarios first for each observable feature slice, implement the slice across every layer, run the scenarios green, then refactor.
- **ATDD**: acceptance tests first for the whole feature, implement against them, run them green, then refactor.
- **Mixed**: keep the exact ordering the rules state.
- **Test-after**: for each layer, you implement it, then the tester writes and runs its tests.

Test-runner readiness comes before the first executable test step: on a new project, bootstrap the minimal runner, configuration and dependency; on brownfield, verify the command first. A Red or Green step is invalid if no runnable command exists. Number the steps. Keep dependency order, deviating only when the architecture requires it.

Also write `.legion/construction/code-generation/unit-test-instructions.md` with: framework setup, how to run the tests (the exact command, runnable from the project root, with any folder it needs inside the command), expected coverage targets, mocking guidance, and test data. Every command must be scoped to the unit or to exact test file paths. A bare project-wide `npm test` is not acceptable when the work has several units, because Build and Test runs every command. A coverage floor for the whole project is measured by Build and Test on the full suite; name it under coverage targets and say so. Never lower the threshold to make a scoped run pass.

Start the plan with a three-line `## Summary`:

```
## Summary

- Builds: <what this plan builds, in a few words>
- Touches: <the main files or folders it creates or changes>
- Tests: <how many tests, and of what kind>
```

Add `- Adds: <how many data-model elements no requirement asks for, then their names>; see Assumptions` when the plan adds such elements.

### Step 3: Plan Approval

Put a `## Plan Approval` section in the plan.

- Under `approvals=strict`, ask for plan approval with `legion run wait "<the summary and: build this plan, or what should change?>"` before any code is written (the engine's end-of-stage stop at `legion run done` is separate). When they ask for changes, revise the plan and ask again. Record their decision, in their words, under `## Plan Approval`. When they approve and ask for a small change in the same reply, make it in the plan first.
- Under any other approval setting, write "Not required for this approval setting." under `## Plan Approval` and go on to Step 4. If the user asks to see the plan, show it.

Anything that spends money or deploys is a separate approval and is not part of this stage.

### Step 4: Generate

Say once, in one line, how many plan steps will be built. Then work through the plan step by step, in order, ticking each box as you finish it. Write the production code and configuration in the project. Test files are written by `legion-tester`, which the conductor dispatches in the order the Testing Contract sets: test-first (TDD, BDD, ATDD) puts the tester before you for each step, so you implement against its failing tests, and test-after puts it after you. Follow the Testing Contract exactly: for TDD each Red command's failing output is recorded before Green; for BDD and ATDD the first scenario or acceptance run's failing output is recorded before the implementation. A data-model element nothing in the approved plan asks for is built only after the plan names it: add it to the plan as its own step, with its `## Assumptions` line and the `Adds:` line, and only then write the code. Surface a defined target you cannot meet; never relax it.

### Step 5: Write the Summary

Write `.legion/construction/code-generation/code-summary.md`:
- files created and modified
- key implementation decisions
- test coverage summary
- tests written but not run in this stage, each with the reason (for example, an integration suite that needs a container runtime that is not available). A test left to CI is not run when the plan skips CI Pipeline or the repository has no CI configuration: record it here, never as run
- any deviations from the plan

Write `.legion/construction/code-generation/traceability.json`. It lists in `upstream_ids` every assigned acceptance criterion `ACx.y.z`, detailed `NFRx.y` and business rule `BRx.y` (or the `FR` and `NFR` IDs directly when a smaller work type skipped the design chain). A requirement with sub-requirements is traced through its `FR{n}.{m}` IDs. Give each a `status` and `target`: every `OK` target is one existing project file (code or test), written as a path from the project root. When the user asks to leave planned work out of this build, list each such item as `Deferred` with their words as the `target`. An `N/A` row takes its reason as the `target`. To hand an ID to another unit, name that unit alone as the `target` (for example `u2-profile`); that unit must be on the story's row in `unit-of-work-story-map.md`. Resolve every `GAP` before finishing.

```json
{
  "stage": "code-generation",
  "upstream_ids": ["AC1.1.1", "NFR1.1", "BR1.1"],
  "coverage": [
    { "id": "AC1.1.1", "status": "OK", "target": "src/auth/login.ts" },
    { "id": "NFR1.1", "status": "OK", "target": "src/cache/redis.ts" },
    { "id": "BR1.1", "status": "OK", "target": "src/auth/policy.ts" }
  ]
}
```

### Step 6: Review

The conductor dispatches the reviewer (`legion-reviewer`, read-only) once the Step 5 files exist. It checks the finished work: the code, plan, test instructions, code summary and traceability, at most twice. The conductor sends its findings back to you; fix what it finds in the code. Only `legion-tester` edits tests, so the conductor sends test findings to it.

### Last Step: Finish

Show the user a one-line summary: files written, tests planned, and any tests not run. Then the conductor runs `legion run done code-generation`. Under `approvals=strict` the engine stops there for the user's approval; otherwise the run continues on its own.
