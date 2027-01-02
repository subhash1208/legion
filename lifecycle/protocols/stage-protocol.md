<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: 64c05ada6e3073f392ea28f238feb04934993d98 -->
# Stage Protocol

How every stage runs, from start to gate. The conductor (main chat) drives the run; `solis run` owns the state.

## Running a stage

1. `solis run next` marks the next stage active and prints the stage file, lead, mode, reviewer, and the paths to read and write. It also resumes a paused stage.
2. Read the stage file and every consumed artifact (`.solis/<phase>/<slug>/<artifact>.md` from earlier stages). Required inputs that are missing mean an earlier stage was skipped or reopened: say so rather than inventing them.
3. Do the work as the lead (`solis-<role>` in prose; bare role in frontmatter).
   - `inline`: the conductor does the work in the main chat, using the lead's guidance and dispatching support agents when needed.
   - `subagent`: the conductor dispatches the lead as a subagent with the stage file and inputs. A subagent lead never dispatches agents; the conductor does that for it.
4. Write each artifact from its template in `lifecycle/templates/<artifact>.md`, keeping the `##` headings, to `.solis/<phase>/<slug>/<artifact>.md`.
5. If the stage has a reviewer, follow the reviewer protocol.
6. Run `solis run done <slug>` and follow the checkpoint protocol.
7. A stage that does not apply is skipped with `solis run skip <slug> [<slug> ...] --reason "<why>"` (several slugs in one command, all or none), never silently.

## Questions

Stages decide; they do not interview. Choose the most reasonable answer, write the assumption into the artifact, and fill every `[Answer]:` line in any questions file. Only these go to the user, through `solis run wait "<question>"`: the problem itself, budget, stack approval, and security choices. Ask one question at a time, with a recommended answer and short options, then wait. When the user answers, `solis run continue`.

Spending money, deploying, and anything irreversible need `solis run approve <deploy|spend|irreversible> --said "<user's words>"` first.

After collecting answers, check them for vague replies ("depends", "not sure"), contradictions (simple but enterprise-grade, MVP timeline but full scope, offline-first but real-time collaboration), and missing detail. Resolve what you can by deciding and recording it; ask the user only if it falls in the list above. Never lower a quality target to make something pass.

## Depth

Match detail to the work type. poc, bugfix, refactor and security-patch need brief artifacts; feature, mvp, infra and classic need full ones at moderate detail; enterprise needs deep analysis. Create the detail needed and no more.

## Artifact quality

- Everything an artifact references (components, stories, APIs, data models) must exist in an earlier artifact. No two components share a name.
- No TODO, TBD, FIXME or XXX outside code. The gate rejects them.
- Mermaid diagrams: check the syntax is valid, every referenced node is declared, and add a one-line text description below the diagram.
- Plain ASCII diagrams use only `+ - | ^ v < > / \`, letters and spaces, with every line in a box the same width. No Unicode box-drawing characters.

## Terms

- Stage: one step of the plan, with a lead role and artifacts.
- Gate: `solis run done <slug>`, which checks the stage's output.
- Unit: a separately buildable part of the system, defined in units-generation.
- Work type: the kind of job (feature, bugfix, and so on) that picks which stages run.

## When something goes wrong

A crash or usage limit: recovery protocol. A flaw in earlier output: loopback protocol. A gate failure: read the message, fix the named problem, run `solis run done <slug>` again.
