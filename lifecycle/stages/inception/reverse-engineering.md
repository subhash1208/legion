---
slug: reverse-engineering
phase: inception
execution: CONDITIONAL
condition: Execute when project is brownfield. On rerun, reuse an earlier scan only if the code it covers is unchanged. Skip for greenfield projects.
lead_agent: implementer
support_agents:
  - architect
mode: inline
produces:
  - business-overview
  - architecture
  - code-structure
  - api-documentation
  - component-inventory
  - technology-stack
  - dependencies
  - code-quality-assessment
  - reverse-engineering-timestamp
consumes: []
requires_stage:
  - state-init
scopes:
  - enterprise
  - feature
  - mvp
  - poc
  - bugfix
  - refactor
  - security-patch
  - classic
  - workshop
  - express
  - setup
inputs: The existing codebase
outputs: "business-overview.md, architecture.md, code-structure.md, api-documentation.md, component-inventory.md, technology-stack.md, dependencies.md, code-quality-assessment.md, reverse-engineering-timestamp.md under .solis/inception/reverse-engineering/"
---

<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: 4bd7cb12954157fe9c00e0e8785f93c9415b9981 -->
# Reverse Engineering

Lead: `implementer`, supported by `architect`. This stage runs inline: the conductor dispatches `solis-implementer` and `solis-architect` itself. Analyze an existing codebase and write down what it does, how it is built, and how healthy it is, so later stages design changes that fit it. The scan only reads the code. It runs none of the project's tests, builds or programs unless the user asked for that.

## Steps

### Step 1: Check Conditions

Reverse engineering applies only to existing code. If the project is new (no existing code to analyze), run `solis run skip reverse-engineering --reason "new project, no existing code"` and stop. If the user said this is existing code, do not skip.

Artifacts for this stage live under `.solis/inception/reverse-engineering/`. If it already holds a scan from an earlier run, check whether the code changed since, using the engine, not a commit comparison by hand. `solis run next --json` gives `changed_since` and `changed_count` on each of this stage's own `produces` entries (and lists its optional outputs under `outdated_outputs`) that the code has outrun: a list of files means the code changed since that scan, so open those files and update the scan for them; null, or a `changed_count` higher than the paths listed, means the change is unknown, so rescan; no `changed_since` on any existing one means the code has not changed since that scan. A stage that was sent back (reopened) always rescans what the reason names, whatever `changed_since` says. The commit recorded in `reverse-engineering-timestamp.md` stays there as information. Also look at the paths the scope block says were analyzed. If nothing relevant changed and the earlier scan covers the area this work touches, reuse it and finish with a one-line note. Otherwise rescan: a full rescan replaces all nine artifacts; a focused scan of this work's area merges into them, keeping earlier prose outside that area.

### Step 2: Code Scan

The conductor dispatches `solis-implementer` to scan the codebase, with the repository root, what this work is about, the breadth (the whole repository or a named area), and the depth the plan uses (Minimal, Standard or Comprehensive). Let it find the source itself.

It looks at:
- All packages and modules, and their purposes
- Build systems, configuration and dependency relationships
- External and internal APIs (endpoints, contracts, methods)
- Frameworks and libraries, with versions
- Test directories, test frameworks and coverage configuration
- Code quality indicators (linting, CI/CD, documentation)
- Technical debt signals

Tell it to scan only what people wrote: read the repository's `.gitignore` files, leave out what they ignore, and skip build outputs, dependency folders, and IDE and tool caches without opening them (for example .NET `bin/` and `obj/` beside a project file). Solis's own files are not the project's code either: skip the `.solis/` directory and Solis's agent and hook files under `.claude/`. The "What to Skip" section of `lifecycle/knowledge/implementer/code-analysis-guide.md` lists the rest and how to tell when one of those names holds hand-written code.

The implementer writes its structured results to `.solis/inception/reverse-engineering/developer-scan.md`, following the Developer Code Scan template in `lifecycle/knowledge/implementer/re-artifacts.md`. The file must contain `## Developer Code Scan Results`, `### Scan Coverage` and `## Handoff Summary`. Its Scan Coverage section lists what was analyzed deeply, what was skimmed, and what was left unopened. Check the file exists and has these sections before the next step.

### Step 3: Synthesis

The conductor dispatches `solis-architect` to synthesize the scan into nine artifacts under `.solis/inception/reverse-engineering/`. It reads the scan file and the template `lifecycle/knowledge/implementer/re-artifacts.md`, and follows the same skip rules when it checks the source. If you work alone, the implementer scan and this step are done by the conductor itself.

**Evidence rules.** Existing documents (README, CLAUDE.md, comments, old design notes) are claims to check against the code, not facts. In the artifacts, mark each claim about behaviour as verified (you read the code) or unverified (taken from a document or inferred), and give a file and line for each main flow you trace. Name configuration and environment variables only by name; never open secret files.

1. **business-overview.md**: business domain, purpose, key functionality
2. **architecture.md**: system architecture, patterns, component relationships, with Mermaid diagrams. It must include an Interaction Diagrams section showing how business transactions are implemented across components (sequence or flow diagrams).
3. **code-structure.md**: package and module organization, file classification, code patterns
4. **api-documentation.md**: external and internal API surfaces, endpoints, contracts
5. **component-inventory.md**: every component, with responsibilities and dependencies
6. **technology-stack.md**: languages, frameworks and libraries with versions
7. **dependencies.md**: external dependencies and internal cross-package dependencies
8. **code-quality-assessment.md**: test coverage, linting, CI/CD, documentation quality, technical debt
9. **reverse-engineering-timestamp.md**: when the analysis ran (date and commit hash, if any) under a `## Run Record` heading, ending with the structured `## Scope of Analysis` block from the template. Fill the block from the scan's Scan Coverage: it records what was actually verified deeply, not what was aspired to. A later rerun reads it to judge whether the analysis is still current.

On a focused scan with earlier artifacts, read the existing nine files and their scope block first. Update the sections that cover the newly analyzed area and keep prior sections outside it. Set the block's analyzed paths and components to the union of the earlier and the new ones when the earlier analysis is still current; when the code changed since (so deep coverage can no longer be trusted), set them from this run only and move the earlier paths into the block's shallow paths. A full rescan replaces all nine files and builds the block from this run only. A first-time focused scan is a partial scope; a full scope is valid only when the analyzed paths include `./`.

At Minimal depth, all nine artifacts and every required section still exist. Keep them concise: record each inventory or finding once in its owning artifact and refer to it from the others, rather than repeating the same lists.

If a focused rescan ends up covering less than the earlier analysis (coverage demoted or lost), say so in the summary and name the paths affected.

### Step 4: Review

Re-read the nine artifacts against the scan once, and fix any section that is missing, empty or unsupported by the code.

### Last Step: Finish

Show the user a plain summary of what the scan found in their code: what the system does, its main parts, and anything worrying (including any narrower coverage from Step 3). Then run `solis run done reverse-engineering`. Under `approvals=strict` the engine stops there for the user's approval; otherwise the run continues on its own.
