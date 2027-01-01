---
slug: build-and-test
name: Build and Test
phase: construction
execution: ALWAYS
condition: Always executes once, after code generation.
lead_agent: tester
support_agents:
  - devsecops
mode: inline
reviewer: reviewer
reviewer_max_iterations: 2
produces:
  - build-instructions
  - build-and-test-summary
  - build-test-results
  - cross-unit-traceability
optional_produces:
  - integration-test-instructions
  - performance-test-instructions
  - security-test-instructions
consumes:
  - artifact: code-generation-plan
    required: true
  - artifact: unit-test-instructions
    required: true
  - artifact: code-summary
    required: true
requires_stage:
  - code-generation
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
inputs: all code generation outputs
outputs: build-instructions.md, build-and-test-summary.md, build-test-results.md, cross-unit-traceability.md, CONDITIONAL integration-test-instructions.md (Standard and above), performance-test-instructions.md and security-test-instructions.md (Comprehensive) under .solis/construction/build-and-test/
---

<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: 1860db5ca8ed0c986bda9dd24e710de537a7b2d4 -->
# Build and Test

Lead: `tester`, supported by `solis-devsecops` when security tests apply, reviewed by `solis-reviewer`. This stage runs inline: the conductor dispatches `solis-devsecops` only when security tests apply, and the reviewer as Step 7 says. Build the whole project, run every test, and check the result against the quality targets. Only `solis-tester` edits tests.

## Steps

### Step 1: Analyze Testing Requirements

Read the code summary and unit test instructions from `.solis/construction/code-generation/` (`code-summary.md`, `unit-test-instructions.md`, `code-generation-plan.md`).

Before writing instructions, build a complete inventory of every measurable quality target. Read:
- every artifact under `.solis/construction/nfr-requirements/`
- every artifact under `.solis/construction/nfr-design/`
- the `## Testing Contract` in `code-generation-plan.md`

A CI obligation (the contract line "Run the selected tests in CI before merge.", or a memory note about CI execution before merge) applies only when the plan runs CI Pipeline. When the plan does not run it, record that target `N/A` with the reason "the plan runs no CI Pipeline"; it is never `Unverified` and never a failure. While CI Pipeline is still ahead in the plan, record Owning Stage `ci-pipeline`, Verdict `N/A`, and the reason "CI Pipeline, later in this plan, sets up CI to run these tests before merge".

For each target record a stable ID (derive one from the source path and section if the source has none), the source, the expected value, the check that will produce the actual value, and the later stage that owns it when this stage cannot run it locally. List all the test types the inventory calls for.

### Step 2: Write the Build Instructions

Write `.solis/construction/build-and-test/build-instructions.md`:
- dependency installation
- environment setup (variables, config files, local services)
- build commands (compile, bundle, transpile)
- build verification
- for infrastructure-as-code, the static checks for each changed root: format and validation, synth or lint, plus any policy-as-code rules the project runs
- troubleshooting for common build problems

### Step 3: Write the Test Instructions

Scale with the depth chosen in Requirements Analysis:
- **Minimal**: no extra instruction files. Unit tests are covered by Code Generation.
- **Standard**: `integration-test-instructions.md` (key boundary tests and cross-unit interaction).
- **Comprehensive**: `integration-test-instructions.md` (cross-unit interaction, external dependency handling), `performance-test-instructions.md` (when performance NFRs exist: load tests, benchmarks, regression detection), `security-test-instructions.md` (when security NFRs exist: static and dynamic scanning, auth and injection tests), plus other types as needed (contract, end-to-end, accessibility) in specifically named files.

These are guidelines: write another test type at any depth if the context demands it (a Minimal security patch may still warrant security tests). All files go in `.solis/construction/build-and-test/`. Each one has: framework setup, how to run the tests, expected coverage targets for the depth, and test data and environment setup.

### Step 4: Write the Summary

Write `.solis/construction/build-and-test/build-and-test-summary.md`:
- overall build status and prerequisites
- the test types written
- coverage expectations for the project and each unit
- a `## Target Verification Matrix` with one row per target and the columns Target ID, Source, Expected, Actual, Evidence, Owning Stage, Verdict. Each applicable target starts with Actual, Evidence and Verdict `Pending`. `N/A` is valid only when the inventory found no measurable target (then write one explanatory `N/A` row), or for a target the plan makes inapplicable, as Step 1 says. An applicable target never gets `N/A`.
- readiness (build-ready, test-ready, deployment-ready)
- known limitations or outstanding items

### Step 5: Run the Build and Tests

Run the commands you documented, each once. Do not repeat a check code-generation already ran on unchanged code: for the browser check (`solis browser check` with its steps file, code-generation Step 4) of an app with a screen, point to its line in `code-summary.md`, which code-generation keeps current for the final code.

1. **Build**: run the build commands from `build-instructions.md` and capture the output.
2. **Unit tests**: collect every command from `unit-test-instructions.md`, remove duplicates, and run each distinct command once. Report pass and fail without double counting. When a coverage floor applies to the whole project (from the Testing Contract, a team rule, or the project's coverage configuration), run the project's full-suite coverage command once on the whole project and record its command, exit code and report in `build-test-results.md`. That run, never a scoped one, is the evidence for a project-wide coverage floor. A scoped command whose only cause of a non-zero exit is the whole-project floor's threshold, with every selected test passing, counts as passed: record its exit code and this reason. That holds only when the exit stopped no later step of the command (a chained `&& lint`, a hook, a later task). Any other non-zero exit is a failed command. A coverage target for one unit needs its own check on that unit's scope.
3. **Integration tests**, when applicable.
4. **Other checks**: run every applicable command from the performance, security, contract, end-to-end and accessibility files. A check that needs a deployed or production-like environment may be deferred only when a later stage in the plan owns it explicitly (for example `performance-validation`): record the owning stage and the expected evidence. A deferred target stays `Unverified` and cannot contribute to a successful result. With no later owning stage, it is `Unverified`. A preview of infrastructure changes against a real environment (`terraform plan` and the like) is such a check when it needs credentials or remote state. Never apply or deploy from this stage.
5. **Record the results**: write `.solis/construction/build-and-test/build-test-results.md`, and update the summary, on every exit path including failure:
   - build status and output
   - test totals (total, passed, failed, skipped)
   - failure details (test name, assertion, stack trace)
   - the coverage report, if the framework supports it
   - the finished Target Verification Matrix: actual value, evidence (a path or command output), owning stage, and exactly one verdict per applicable target: `Met`, `Not Met` or `Unverified`. No `Pending` may remain.
   - wherever you report browser behavior as tested, name where the check ran: Node, a DOM emulator (jsdom, Happy DOM), or a real browser engine (for example Chrome driven by `solis browser check`). Node and DOM-emulator runs are integration evidence, not browser evidence. Only a run in a real browser engine makes a browser-behavior target `Met`; otherwise it is `Unverified`.
   - a `## Loop-Back Log`, only when you loop back (rung 3 below): one `### Loop-back N - <ISO timestamp>` entry per attempt with Diagnosis, Root-cause stage, Planned fix, and Estimated impact. It is append-only and must survive re-runs.

**Failure rule.** The stage has failed when any build or test command fails, or any applicable target is `Not Met` or `Unverified`. One exception: a browser target whose only gap is that no real browser ran it is stated in the summary, not handled as a failure. Finalize the matrix and summary with all the evidence you have before handling a failure. Weakening, relaxing, lowering or disabling a quality target is never an acceptable fix.

**On failure**, work down this ladder for command failures, `Not Met` targets and `Unverified` targets:

1. **Fix it here (at most 2 attempts).** For causes inside this stage (test configuration, build scripts, environment, an executable target check): read the evidence, fix it, re-run the step, and refresh the matrix.
2. **Classify and estimate.** When those attempts are used up, or the cause is upstream, decide whether the cause is in the generated code or tests (any size) or in an approach chosen at code generation (library or version, container image, instance type, algorithm, flag). Look for a fix in a swappable dimension (a newer image, driver or flag) and estimate its impact: effort, money, risk. Never rule out a feasible path without estimating it.
3. **Loop back.** When a fix with an estimated impact exists, record the diagnosis and fix plan in the log (add to the results file; never rewrite it, so the log survives). For a defect in the code, the conductor then runs `solis run reopen code-generation --reason "<the diagnosed defect>"`, which sets code-generation and every later stage back to pending; when code-generation is done again, this stage runs again. The engine refuses a reopen after 3 send-backs of a stage. For a defect only in the tests, the conductor sends it to `solis-tester` and no reopen is needed. A fix that spends money needs an approval first.
4. **Ask.** When there is no estimated fix, or the engine refuses the reopen, write the failure to `build-test-results.md` and ask the user with `solis run wait "<question>"`, listing every candidate fix with its estimated impact. When no fix exists, say so and drop the "retry with a fix" option. Giving up is the user's decision, never yours.

**On success**: only when every command passed and every applicable target is `Met` (or the single explanatory `N/A` row stands), mark the summary's readiness as successful.

### Step 6: Cross-Unit Coverage Check

Write `.solis/construction/build-and-test/cross-unit-traceability.md`. Read every `traceability.json` under `.solis/` (inception and construction) and list every requirement and acceptance criterion this run traced: whether it is built or marked `N/A` with its reason, which unit and file build it, and a pass or fail verdict with every uncovered element. Any uncovered ID is a finding to state in the summary. An ID one unit marked `N/A` by handing it to another unit, when no unit built it, is uncovered: say who handed it to whom.

### Step 7: Review

This step runs only when `next --json` names a reviewer for this stage; a work type can drop it (express does). The reviewer (`solis-reviewer`, read-only) checks the results and the matrix. Each round starts with `solis run review build-and-test`; the engine refuses at `reviewer_max_iterations`, and then you fix what is clear, list what is open, and go on. Fix what it finds.

### Last Step: Finish

Show the user a one-line summary: build and test status, and the readiness. When a target that needs a browser was checked only in Node or a DOM emulator, say so in one line, naming what and where it ran (for example "The transfer journey was checked in Happy DOM, not a real browser."). Then run `solis run done build-and-test`. Under `approvals=strict` the engine stops there for the user's approval; otherwise the run continues on its own.
