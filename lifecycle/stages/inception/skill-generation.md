---
slug: skill-generation
phase: inception
execution: ALWAYS
condition: Always runs in a setup run.
lead_agent: scribe
support_agents:
  - researcher
mode: inline
reviewer: reviewer
produces:
  - generated-skills
consumes:
  - artifact: team-practices
    required: true
  - artifact: discovered-rules
    required: true
  - artifact: evidence
    required: true
  - artifact: technology-stack
    required: false
  - artifact: code-structure
    required: false
  - artifact: stack-decision
    required: false
requires_stage:
  - practices-discovery
scopes:
  - setup
inputs: The team practices and discovered rules, the stack from reverse-engineering (brownfield) or stack-selection (greenfield), and the code structure when it exists
outputs: "One SKILL.md draft per stack part under .legion/inception/skill-generation/drafts/, then the installed skills under .claude/skills/ and generated-skills.md under .legion/inception/skill-generation/"
---

# Skill Generation

Lead: `scribe`, supported by `researcher`, reviewed by `reviewer`. Write the skills this project's assistant will follow: the team's own house style, the safety practice for each part of the stack, and the project's mandated and forbidden rules. This stage runs inline: the conductor works as the scribe lead and asks the researcher for safety practice.

## Steps

### Step 1: Pick the Stack Parts

Pick at most 6 skills in total. The usual set is:

- the language,
- the main framework,
- the test framework,
- `legion-project-rules`, which always appears.

Read the parts from `technology-stack.md` (brownfield) or `stack-decision.md` (greenfield). Name each skill `legion-<part>` in lowercase with hyphens, for example `legion-python` or `legion-pytest`.

### Step 2: Research Safety Practice

For each stack part except `legion-project-rules`, find current safety best practice. Check context7 first, then the web. Send only the stack and library names. Never send code, file paths or the user's words.

Keep the source URL and the date you read it for every rule. A rule with no source does not go in.

### Step 3: Write the Drafts

Write each draft to `.legion/inception/skill-generation/drafts/legion-<part>/SKILL.md`. Each draft has:

- frontmatter with `name` (the skill's name) and `description` (one line on when to use it),
- the marker line `<!-- legion-skill: legion-<part> -->` directly after the frontmatter. The installer uses it to recognise a Legion skill.
- `## House style` (brownfield only): each rule with one file path as its evidence. Greenfield has no house yet, so leave this section out.
- `## Safety rules`: each rule with its source.
- `## When they disagree`: the text below, word for word:

  > House style wins for style: naming, formatting, file layout, libraries already in use. Safety rules win for safety: security, correctness, error handling, tests. Change only code the task needs.

- `## Sources`: each URL with the date you read it.

`legion-project-rules` carries the Mandated and Forbidden rules from `discovered-rules.md`, one rule per line. It has no safety section of its own.

### Step 4: Brownfield Review

Show the user the list of drafted skills. Under each name, show up to 5 headline rules. Then ask with `legion run wait "Use these as this project's rules from now on?"`, and say what each skill covers in plain words.

After `legion run continue`, run `legion setup install-skills --answer yes` when they said yes, or `legion setup install-skills --answer no` when they said no. Report the result in one line.

### Step 5: Greenfield Install

Greenfield has no question. Run `legion setup install-skills --answer yes` and say so in one line.

The command writes `generated-skills.md` under `.legion/inception/skill-generation/`. It never overwrites a file the team has changed: the new draft goes beside it as `SKILL.proposed.md`. Mention that to the user if it happened.

### Last Step: Finish

Run `legion run done skill-generation`.
