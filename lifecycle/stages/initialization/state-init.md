---
slug: state-init
name: State Initialization
phase: initialization
execution: ALWAYS
condition: The conductor confirms the run with `solis run status` — auto-proceeds
lead_agent: conductor
support_agents: []
mode: inline
produces: []
consumes: []
requires_stage:
  - workspace-detection
scopes:
  - enterprise
  - feature
  - mvp
  - poc
  - bugfix
  - refactor
  - infra
  - security-patch
  - classic
  - workshop
  - express
  - setup
  - deploy
inputs: workspace classification from workspace-detection, work type chosen by composer
outputs: none (the run was recorded by `solis run start` before this stage)
---

<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: e9b5c183b1b5000ad996d4d49cd1713fbf6b2ef3 -->
# State Initialization

The conductor has already run `solis run start` before the first stage, so the run exists when this stage executes. This stage only confirms it. There is nothing for a lead to write by hand.

`solis run start` recorded the work type (chosen earlier by `solis-composer`) and the ordered list of stages, in `.solis/state.yaml`. The approval profile is read from the Solis profile in the user's home folder, not from the run. Nobody edits that file; `solis run` owns it.

## Steps

1. The conductor runs `solis run status` and checks that the run shows the expected work type and a stage list that begins with the initialization stages. If there is no run, the conductor runs `solis run start` once and checks again.
2. On a greenfield project the `reverse-engineering` stage skips itself; on brownfield it runs. The conductor does not decide this.
3. The conductor says one plain line to the user, for example "Set up. First stage: intent capture."
4. If `solis run next --json` gives `check: "failed"`, say nothing about documents and go on: the readers see every existing document as unknown. If `outdated_documents` is not empty, the code changed since those documents were written. Files changed by Solis's own last run are normal, and never read the whole project again when a `changed` list is given. Open every file in `changed` of each entry without `written_again_by` first and write its `- read` line (below). When `changed` is null, or `changed_count` is higher than the paths listed, read the files the scope names instead and write a `- read` line for each code file you open. Then compare numbers, limits, names, messages and behaviour with each document. While a changed file is unopened, no document can be marked "still fits". Decide per document, by its `kind`:
   - `written_again_by` is set: leave it; that stage writes it new in this run.
   - `describes`: not affected by the change: "still fits". Affected: change only the affected parts so they say what the code does now, and dispatch the lead of the stage named in its `stage` field, together in one message when there are several; no full rewrite.
   - `asked`: never change it, unless the user has just told you to (below). If the code still does what it says: "still fits". For a document other than requirements.md, when requirements.md already settles the conflict, write "still fits" and do not ask again. If the code seems to break it: ask now, before any other stage starts, with `solis run wait "<question>"`, in plain words, what the user asked for, what the code does now, and which one is right; then write "asked the user". If the user says the code is right: when this run has a requirements-analysis stage (`solis run status`), write their words below the entry's line as `  answer: <their words>`; requirements analysis carries them into this run's request and does not ask again. When it has none, change only the line of the document that says what the user asked for to what they said, and write "asked the user". If the document is right, the fix is part of this run.
   - Write `.solis/initialization/state-init/documents-check.md`: its first line is `run: <run_id>` (the `run_id` field of the JSON), then one line per entry that has no `written_again_by`: `- <path>: updated`, `- <path>: still fits` or `- <path>: asked the user`. "updated" needs changed contents; "still fits" needs unchanged contents for a `describes` document. Also one line per changed code file: `- read <path>: <what it does now that the documents speak about, or "nothing the documents mention">`, at least 15 characters after the colon; a deleted file gets `- read <path>: deleted, ...`. A `- read` line is not an answer.
   - When every entry has `written_again_by`, do not read the changed files and say nothing to the user. Otherwise say the one line that `solis run done state-init` prints for you, word for word; the texts live in the engine. An empty `outdated_documents`: say nothing.
5. The conductor runs `solis run done state-init`, then `solis run next`. This stage has no approval and never asks the user anything, except a question for an `asked` document under step 4.
