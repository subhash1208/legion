<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: 689cd7775e3df08296812de217309a36b4039f93 -->
# Stage Definition

Each stage is one markdown file at `lifecycle/stages/<phase>/<slug>.md`: a frontmatter block the engine reads, then instructions for the lead.

## Frontmatter fields

| Field | Meaning |
|---|---|
| `slug` | Unique stage id; also the folder name `.legion/<phase>/<slug>/` and the argument to `legion run done` |
| `phase` | initialization, ideation, inception, construction, or operation |
| `execution` | `ALWAYS` or `CONDITIONAL` |
| `condition` | Plain-English rule for when a CONDITIONAL stage runs |
| `lead_agent` | Role that does the work (bare role, e.g. `architect`) |
| `support_agents` | Other roles the stage may call on |
| `mode` | `inline` (the conductor runs it in the main chat) or `subagent` (the lead runs as a subagent; the conductor dispatches it) |
| `name` | Informational: the engine does not read it. Human-readable stage title |
| `review_class` | Informational: the engine does not read it. Which kind of review the stage expects |
| `produces_kinds` | Informational: the engine does not read it. The kind (document, code, and so on) of each produced artifact |
| `summary_confirmation` | Informational: the engine does not read it. Under approvals=strict the run stops after every stage |
| `reviewer` | Role that reviews the output; omit for no review |
| `reviewer_max_iterations` | Most reviews to run before moving on |
| `produces` | Artifacts the stage must write; `legion run done` requires them |
| `optional_produces` | Artifacts written only when relevant |
| `consumes` | Artifacts read from earlier stages, each with `required: true/false` |
| `requires_stage` | Stages that must come before this one when both are in the plan |
| `scopes` | Work types that include this stage |
| `inputs`, `outputs` | Human-readable lists of what goes in and out |

## Body

Write for the lead: a short purpose, the steps, what each artifact contains, how to handle assumptions (decide and write them down; only ask the user about the problem, budget, stack approval, or security choices), and the closing step: `legion run done <slug>`.

## Rules

- A `produces` name with a template under `lifecycle/templates/<name>.md` must have its `##` headings; the gate checks those headings. Most names have no template; for those the gate checks the file is non-empty, has no placeholder words and no unclosed code block.
- Roles must exist in `agent-templates/` (or be `conductor`).
- A subagent-mode lead never dispatches other agents; the conductor does.
- Never name a command that `legion run` does not have.
