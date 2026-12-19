---
slug: practices-discovery
phase: inception
execution: CONDITIONAL
condition: Always rerun for freshness. Brownfield discovers from evidence and reverse-engineering artifacts. Greenfield uses sensible defaults, marked as assumptions.
lead_agent: pipeline-deploy
support_agents:
  - tester
  - implementer
  - devsecops
mode: inline
summary_confirmation: required
produces:
  - team-practices
  - discovered-rules
  - evidence
  - practices-discovery-timestamp
  - tester-contribution
  - implementer-contribution
  - devsecops-contribution
consumes:
  - artifact: stack-decision
    required: false
    conditional_on: greenfield
  - artifact: code-structure
    required: false
    conditional_on: brownfield
  - artifact: technology-stack
    required: false
    conditional_on: brownfield
  - artifact: dependencies
    required: false
    conditional_on: brownfield
  - artifact: code-quality-assessment
    required: false
    conditional_on: brownfield
  - artifact: architecture
    required: false
    conditional_on: brownfield
  - artifact: business-overview
    required: false
    conditional_on: brownfield
requires_stage:
  - state-init
  - reverse-engineering
  - stack-selection
scopes:
  - enterprise
  - feature
  - mvp
  - infra
  - classic
  - workshop
  - setup
inputs: Existing project memory (.legion/memory/project.md) and, for brownfield, the reverse-engineering evidence
outputs: "team-practices.md, discovered-rules.md, evidence.md, practices-discovery-timestamp.md, plus one contribution file per support agent, under .legion/inception/practices-discovery/. The practices are also written into .legion/memory/project.md."
---

<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: 1e538428a58b44c1d7cbd7c4f7fc8d401fc3021b -->
# Practices Discovery

Lead: `pipeline-deploy`, supported by `tester`, `implementer` and `devsecops`. Discover how the team works: way of working, walking-skeleton stance, testing posture, deployment, and code style. This stage runs inline: the conductor works as the pipeline-deploy lead and dispatches the support agents itself. The lead drafts; the support agents inspect the draft independently; the lead settles the practice choices and writes the result into the project memory.

## Steps

### Step 1: Check Conditions

- **Brownfield (existing code):** use the reverse-engineering artifacts under `.legion/inception/reverse-engineering/` and the repository itself (git history, CI and deployment configuration) as evidence.
- **Greenfield (new project):** there is no evidence yet. Use common defaults for the stack as suggestions, not as facts about the team.
- **Re-run:** if `.legion/memory/project.md` already has affirmed practice sections, treat them as the current baseline.

Do not skip this stage because of the project type. If the stage truly does not apply (for example the work changes no code), run `legion run skip practices-discovery --reason "<plain reason>"`.

### Step 2: Lead Draft

The lead (the conductor, in the `legion-pipeline-deploy` role) drafts all four artifacts under `.legion/inception/practices-discovery/`:

- **Brownfield:** inspect git history, CI and deployment configuration, and the reverse-engineering artifacts. Infer branching strategy, deployment cadence, environment topology and visible team conventions.
- **Greenfield:** propose defaults for the five areas. On greenfield, base the defaults on stack-decision.md.
- **Re-run:** start from the existing sections of `.legion/memory/project.md`.

Only the lead edits these four artifacts.

### Step 3: Independent Support Review

The conductor dispatches each support agent (`legion-tester`, `legion-implementer`, `legion-devsecops`) as a subagent, one brief each, in parallel when you can. Each gets only the draft paths and the paths of the evidence; no brief contains another agent's contribution, so the reviews stay independent. Roster:

- `legion-tester`: testing posture, coverage tooling, CI quality gates, test patterns, and gaps
- `legion-implementer`: naming, layer boundaries, error handling, file organization, code-style conventions
- `legion-devsecops`: lint and format rules, static and dynamic security scanning, secret and dependency scanning, supply-chain controls

Each writes `.legion/inception/practices-discovery/contributions/<role>.md`. Its first line names the role (`**Role:** <role>`), followed by `## Contribution` (what it found) and `## Positions` (what it recommends, and where it disagrees with the draft). All three files are required: the stage is not done without them, so the review cannot be skipped.

### Step 4: Settle the Practices

Write `.legion/inception/practices-discovery/practices-discovery-questions.md` covering the five areas: Way of Working, Walking Skeleton, Testing Posture, Deployment, and Code Style. If you use `[Answer]:` tags, fill every one with the decided answer or a stated assumption; never leave one blank.

- **Brownfield:** the evidence and the support reviews usually answer most points. Where evidence only suggests an answer, record it as an assumption.
- **Greenfield:** use sensible defaults for the stack, marked as assumptions.
- **Re-run:** the existing sections are the default.

The Way of Working answer settles the one branch the team's work merges into (the integration branch). When nothing names one, use the repository's default branch. Also record how changes reach it: by pull request or by direct push.

This stage decides for itself. Only a choice that is truly the user's (a budget, a stack choice, a security choice) goes to the user, through `legion run wait "<question>"`. When you do ask, use plain words and gloss each term of art in the question itself. For the walking skeleton, ask: "Build a thin end-to-end slice first? A walking skeleton is a minimal version that runs the whole way through, built first to prove the pieces connect before the real features go in."

### Step 5: Lead Integration

The lead integrates the draft, the support contributions and the answers, and alone updates the four artifacts:

1. **team-practices.md**: five sections (`## Way of Working`, `## Walking Skeleton`, `## Testing Posture`, `## Deployment`, `## Code Style`), in the team's voice. `## Testing Posture` must include:
   - `- **Methodology**: tdd | bdd | atdd | test-after | custom` (exactly one of those values; put the reasons in a `- **Methodology evidence**: ...` bullet)
   - `- **Ordering**: <the ordering in one explicit sentence>`

   Use `custom` when the answer mixes cadences (for example, BDD scenarios before implementation and unit tests after). Keep coverage, tooling, test-type and scope notes as extra bullets.

   `## Way of Working` must include `- **Integration branch**: <branch>` (as git names it, for example `main`) and, when known, `- **Changes reach main**: by pull request` or `- **Changes reach main**: by direct push`.
2. **discovered-rules.md**: `## Mandated` rules in `ALWAYS ...` form and `## Forbidden` rules in `NEVER ...` form, only for hard constraints someone stated. Each rule is one list item (`- ALWAYS ...`); a heading with no rule holds only `None.`
3. **evidence.md**: what each participant inspected or inferred, the decisions made, and any unresolved uncertainty.
4. **practices-discovery-timestamp.md**: one line, `Discovered: <ISO-8601 timestamp> at commit <hash>` (omit the commit if there is none).

### Step 6: Promote to Project Memory

Update `.legion/memory/project.md`: replace the five matching practice sections with those from `team-practices.md`, and append the rules from `discovered-rules.md` under its `## Mandated` and `## Forbidden` headings (create the headings if missing). Write them in plain text and keep existing content that these sections do not replace. Later stages (delivery planning, construction) read their practices from this file.

### Step 7: Review

The reviewer is not required for this stage. Re-read the four artifacts once against the evidence and fix any unsupported claim.

### Last Step: Finish

Show the user a one-line summary of the practices recorded and where they were saved. Then run `legion run done practices-discovery`. Under `approvals=strict` the engine stops there for the user's approval; otherwise the run continues on its own.
