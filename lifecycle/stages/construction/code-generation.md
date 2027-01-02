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
outputs: application code in the project, plus code-generation-plan.md, unit-test-instructions.md, code-summary.md, traceability.json under .solis/construction/code-generation/
---

<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: 11e4b184435ffde8b829b43b0553102c82c2027f -->
# Code Generation

Lead: `implementer`, reviewed by `solis-reviewer`. Plan the build, then write the production code. This stage runs as a subagent: you write the plan and the production code, and you never dispatch other agents or edit test files. The conductor dispatches `solis-tester` to write the test files, before you for test-first methodologies; for test-after, it dispatches `solis-tester` beside `solis-reviewer` once the Step 5 files exist.

Construction runs once for the whole project. If the work has units of work, build them one after another inside this stage, with a section per unit in each artifact.

## Steps

### Critical Rules

- Application code goes to the project root, never under `.solis/`. The only change you make under `.solis/` is ticking each step's box in the plan as you finish the step.
- Brownfield: modify files in place. Never create copies like `ClassName_modified.java`.
- Files already in the project that this work did not create (a README, LICENSE, docs, configs) belong to the user, on a new project too. Leave them as they are and build around them. Notes on what you built with and how to run it go in `code-summary.md`. Change one of them only when the user asks or the work cannot be built without it, and name the change in the plan.
- Add `data-testid` attributes to interactive UI elements, for test automation.
- Measurable quality targets from NFR Requirements, NFR Design and the Testing Contract coverage floor are inputs, not suggestions. Never relax, lower or disable a defined target, including threshold settings in test or build configuration, to make a step pass. Surface the gap instead.
- Never apply, deploy or provision from this stage.
- Work in this order: plan (Step 2), plan approval (Step 3), generation (Step 4), the summary files (Step 5). The reviewer checks the finished work; it is dispatched only after the Step 5 files exist.

### Step 1: Read All Artifacts

Read, when they exist:
- `.solis/construction/functional-design/`, `nfr-requirements/`, `nfr-design/` and `infrastructure-design/`
- `.solis/inception/domain-design/components.md`
- `.solis/inception/contract-design/contract-summary.md`
- `.solis/inception/units-generation/unit-of-work.md` and `unit-of-work-story-map.md`
- `.solis/inception/requirements-analysis/requirements.md`
- `lifecycle/knowledge/implementer/app-traps.md`, for an app with a screen or saved data, at every depth

Smaller work types (bugfix, poc, refactor, security-patch, infra, express) skip Units Generation and the design stages by design. When those inputs are absent, scope the work from the requirements and the project; on brownfield also use `.solis/inception/reverse-engineering/`. Never invent the content of a missing artifact.

### Step 2: Plan

If an approved plan and test instructions already exist on disk (a resumed or looped-back build), build them as they are. Do not rewrite an approved plan unless the user asks.

Write `.solis/construction/code-generation/code-generation-plan.md` with a checkbox for each implementation step. Trace each step back to the requirement, story or rule it implements. The plan covers, as applicable:
- business logic, API or endpoint layer, repository or data access layer
- database migrations and schema changes
- unit tests and integration tests
- configuration files
- documentation (inline and API)
- deployment artifacts (Dockerfiles, infrastructure-as-code)

Put `## Checks` in the plan after the Summary and before the steps, and add it to an approved plan from before this version if it lacks one. One line per user action, in the order a user meets them, with each `app-traps.md` line that applies folded into the action it affects. Builder, tester and reviewer all check against this one list. A small app (the `express` work type, or Minimal depth) gets at most 15 lines.

**Name every data-model element.** A step that creates or changes an object, entity, table, field or column names each one, with the requirement, acceptance criterion, business rule or design element that asks for it; a key, index or created or updated time that the element needs shares its reason. "Schema changes" with no names is not a plan step. An element that nothing upstream asks for goes under `## Assumptions`, one line each, naming the step that adds it and why the work needs it, and the Summary gets an `Adds:` line. A plan that adds no such element has no `Adds:` line.

When the deliverable is infrastructure-as-code (always in the `infra` work type), this stage writes it, from `infrastructure-specification.md` and `monitoring-design.md`. Its tests are the checks the tooling offers (assertion tests, `terraform test`, policy-as-code rules). Static checks (format and validate, synth, lint) are build steps that Build and Test runs. If the language has no line-coverage tool, say so in the plan rather than reporting a figure.

**Test files are required in the plan.** Scale them with the depth chosen in Requirements Analysis:
- **Minimal** (always for `express`): each `## Checks` line tested once, one test per requirement, and no more test lines than about 1x the production code. A bugfix or security-patch gets a targeted regression test at the narrowest level that reproduces the defect.
- **Standard**: 5 to 8 unit tests per component, plus integration test stubs at key boundaries.
- **Comprehensive**: 10 to 15 tests per component across unit, integration and end-to-end.

Add the work type's floor on top: `mvp`, `enterprise`, `feature` and `infra` also need 80% line coverage, and CI execution before merge when the plan runs CI Pipeline; `bugfix` and `security-patch` need the targeted regression with the existing suite green; `poc`, `refactor`, `workshop`, `classic` and `express` add nothing extra, and the existing suite stays green. The plan must include test files and the test configuration (for example `vitest.config`, `jest.config`, `pytest.ini`). Tests are not deferred to Build and Test, which verifies and extends them.

**Bugfix and security-patch order.** Reproduce the defect first and record the exact steps or command and its output; if it cannot be reproduced, say so and stop to ask instead of guessing a fix. Before changing a function, search for every caller and note any that rely on the current behaviour. The regression test must fail before the fix: record that failing run, then the passing run after it. Fix the root cause once, where it starts (shared code if that is where it lives), not at the first symptom.

**Testing Contract.** Put a `## Testing Contract` section in the plan that states, in one place:
- the methodology and order, taken from the user's testing rules in `.solis/memory/project.md` and the team practices in `.solis/inception/practices-discovery/` if they exist, otherwise test-after
- the depth: Minimal, Standard or Comprehensive (always Minimal for `express`)
- the exact unit-scoped command to run the tests
- the coverage floor and where it is checked
- the line "Run the selected tests in CI before merge." only when the plan runs CI Pipeline

Order the plan steps by the methodology:
- **TDD**: for each testable layer (data, repository, business logic, API, frontend), a Red step (the tester writes failing tests), a Green step (you write minimal code), then Refactor while green.
- **BDD**: executable scenarios first for each observable feature slice, implement the slice across every layer, run the scenarios green, then refactor.
- **ATDD**: acceptance tests first for the whole feature, implement against them, run them green, then refactor.
- **Mixed**: keep the exact ordering the rules state.
- **Test-after**: implement every layer; the tester then writes and runs the tests once (Step 6).

Test-runner readiness comes before the first executable test step: on a new project, bootstrap the minimal runner, configuration and dependency; on brownfield, verify the command first. A Red or Green step is invalid if no runnable command exists. Number the steps. Keep dependency order, deviating only when the architecture requires it.

Also write `.solis/construction/code-generation/unit-test-instructions.md` with: framework setup, how to run the tests (the exact command, runnable from the project root, with any folder it needs inside the command), expected coverage targets, mocking guidance, and test data. Every command must be scoped to the unit or to exact test file paths. A bare project-wide `npm test` is not acceptable when the work has several units, because Build and Test runs every command. A coverage floor for the whole project is measured by Build and Test on the full suite; name it under coverage targets and say so. Never lower the threshold to make a scoped run pass.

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

- Under `approvals=strict`, ask for plan approval with `solis run wait "<the summary and: build this plan, or what should change?>"` before any code is written (the engine's end-of-stage stop at `solis run done` is separate). When they ask for changes, revise the plan and ask again. Record their decision, in their words, under `## Plan Approval`. When they approve and ask for a small change in the same reply, make it in the plan first.
- Under any other approval setting, write "Not required for this approval setting." under `## Plan Approval` and go on to Step 4. If the user asks to see the plan, show it.

Anything that spends money or deploys is a separate approval and is not part of this stage.

### Step 4: Generate

Say once, in one line, how many plan steps will be built. Then work through the plan step by step, in order, ticking each box as you finish it. Write the production code and configuration in the project. Test files are written by `solis-tester`, which the conductor dispatches in the order the Testing Contract sets: test-first (TDD, BDD, ATDD) puts the tester before you for each step, so you implement against its failing tests, and test-after runs it beside the reviewer (Step 6). Follow the Testing Contract exactly: for TDD each Red command's failing output is recorded before Green; for BDD and ATDD the first scenario or acceptance run's failing output is recorded before the implementation. A data-model element nothing in the approved plan asks for is built only after the plan names it: add it to the plan as its own step, with its `## Assumptions` line and the `Adds:` line, and only then write the code. Surface a defined target you cannot meet; never relax it.

For an app with a screen, check it in a real browser before you hand over. Write `.solis/construction/code-generation/browser-steps.json`, a JSON list of steps: the app's main use once, then each `## Checks` line a page can show (a result or warning on screen, a reload with the data kept, two tabs when data is kept in the browser, one bad input). Then run both commands:

```
solis browser check index.html --steps .solis/construction/code-generation/browser-steps.json
solis browser check index.html
```

The first runs the steps. The second checks for a blank page, console errors and buttons cut off at 360 px wide (phone width). Never add `--watch` or `--hidden`: the user's saved watch setting decides. If the command says no browser was found, or a needed action is missing from the steps, say so in `code-summary.md` and do not write your own browser script. The tester reruns the same steps file after a page fix and may add steps.

Each step is one object. SEL is a CSS selector, or `text=` and the words on a button or link:

- `{"fill": SEL, "value": "text"}` for text, number and date fields (dates as 2026-12-31), `{"choose": SEL, "value": "option"}` for a list, `{"click": SEL}` for buttons, links, checkboxes and radio buttons, `{"press": "Enter"}` for a key
- `{"see": "text"}` and `{"not_see": "text"}` for words on the page (write the full text, such as "Total: 12.00", since a part of it also matches), `{"value": SEL, "is": "text"}` for what a field holds (`checked` or `unchecked` for a checkbox)
- `{"reload": true}`, `{"size": [360, 740]}`, `{"new_tab": true}`, `{"tab": 1}`
- `{"dialog": "accept"}` or `"dismiss"`, before the step that opens the browser's own question
- `{"storage": "key", "value": "text"}` to put broken data in the browser's storage, `{"shot": "name"}` for a picture (with `--shots DIR`)

Example steps file for a shopping list, with a reload and one bad quantity:

```json
[
  {"fill": "[data-testid=item-name]", "value": "Milk"},
  {"click": "text=Add item"},
  {"see": "Milk"},
  {"reload": true},
  {"see": "Milk"},
  {"fill": "[data-testid=item-qty]", "value": "-1"},
  {"click": "text=Add item"},
  {"see": "Quantity must be 1 or more"}
]
```

### Step 5: Write the Summary

Write `.solis/construction/code-generation/code-summary.md`:
- files created and modified
- the browser check: the result lines the command printed, or why it could not run
- key implementation decisions
- test coverage summary
- tests written but not run in this stage, each with the reason (for example, an integration suite that needs a container runtime that is not available). A test left to CI is not run when the plan skips CI Pipeline or the repository has no CI configuration: record it here, never as run
- any deviations from the plan

Write `.solis/construction/code-generation/traceability.json`. It lists in `upstream_ids` every assigned acceptance criterion `ACx.y.z`, detailed `NFRx.y` and business rule `BRx.y` (or the `FR` and `NFR` IDs directly when a smaller work type skipped the design chain). A requirement with sub-requirements is traced through its `FR{n}.{m}` IDs. Give each a `status` and `target`: every `OK` target is one existing project file (code or test), written as a path from the project root. When the user asks to leave planned work out of this build, list each such item as `Deferred` with their words as the `target`. An `N/A` row takes its reason as the `target`. To hand an ID to another unit, name that unit alone as the `target` (for example `u2-profile`); that unit must be on the story's row in `unit-of-work-story-map.md`. Resolve every `GAP` before finishing.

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

The conductor dispatches the reviewer (`solis-reviewer`, read-only) once the Step 5 files exist. For test-after it dispatches `solis-tester` beside the reviewer, as two Agent calls in one message, and says so in the reviewer's dispatch: then no tester packet exists yet, so the reviewer judges the code only and leaves tests and their coverage to the tester. For test-first the reviewer runs alone, with the tester packet. The reviewer checks the finished work: the code, plan, test instructions, code summary and traceability.

Each review round starts with `solis run review code-generation`; the engine counts it and refuses at `reviewer_max_iterations`. After the last round, fix what is clear, let the tester recheck once (with the browser check when a page changed), list what is open in `code-summary.md`, and go on. A retry after an API error is the same round: do not run `solis run review` again.

The conductor sends you only the Critical and Important findings and the bugs the tester found, in one message; Suggestions are listed in `code-summary.md` and not fixed. If nothing is left to fix, the stage is finished: no recheck and no second round. Otherwise fix them in one pass, then the tester runs one recheck: the failing steps and the features next to them, and, when a fix changed a page or its scripts, the Step 4 browser check on the fixed app; it updates that line in `code-summary.md`. For test-after, the tester fills the test parts of `code-summary.md` (coverage, tests not run) at the end of its first run and updates them in the recheck. Only `solis-tester` edits tests, and it does so in that recheck, not while you work, so test-only findings go to it in the same pass.

If production code changed after a round (from review or test findings, also when that round was GREEN), the next round runs after the tester's recheck, with the earlier findings, the new diff and the tester's packet.

### Last Step: Finish

Show the user a one-line summary: files written, tests planned, and any tests not run. Then the conductor runs `solis run done code-generation`. Under `approvals=strict` the engine stops there for the user's approval; otherwise the run continues on its own.
