---
slug: go-live-offer
phase: operation
execution: CONDITIONAL
condition: Skip for a bugfix, refactor or security-patch run when the app is not live yet, and when the tests failed or nothing runnable changed.
lead_agent: pipeline-deploy
support_agents: []
mode: inline
produces:
  - deploy-answer
consumes:
  - artifact: build-test-results
    required: false
requires_stage:
  - build-and-test
scopes:
  - feature
  - mvp
  - express
  - classic
  - bugfix
  - refactor
  - security-patch
  - deploy
inputs: The deploy status from `solis deploy status --json`, and the build and test results when this run has them
outputs: "deploy-answer.md under .solis/operation/go-live-offer/"
---

# Go-Live Offer

Lead: `pipeline-deploy`. Ask the user once whether to put this project on the internet, or to put a change live if the app already is. This stage runs inline: the conductor asks the question and records the answer in the user's own words. Keep the questions plain. Point to `/solis:explain` when the user seems unsure what a word means. The answer file is always rewritten in this run, so a `yes` or `redeploy` left by an earlier run is never read.

## Steps

### Step 1: Read the Deploy Status

Run `solis deploy status --json`. It reports `budget_amount`, `budget_currency`, `host`, `url`, `deployed_at`, `ready_only`, `live` and `declined_this_run`.

### Step 2: Check the Work Type

Run `solis run status` and read the work type. For a bugfix, refactor or security-patch run, when `live` is not true, write `answer: skipped` to `.solis/operation/go-live-offer/deploy-answer.md` (overwriting any old file), then run `solis run skip go-live-offer` in one command together with each later go-live stage that `solis run status --json` lists as pending, with `--reason "This app is not live yet, so there is nothing to update."`, and stop.

### Step 3: Check the Tests

A deploy run has no test results in this run, so go on. Otherwise read the build and test results from `.solis/construction/build-and-test/` (if they exist). If build-test-results does not exist and build-and-test was not skipped, ask with `solis run wait "I cannot find the test results. Go on anyway, yes or no?"`, then `solis run continue`, and follow the answer. If they say no, write `answer: skipped` to `.solis/operation/go-live-offer/deploy-answer.md` (overwriting any old file), then run `solis run skip go-live-offer` with each later go-live stage that `solis run status --json` lists as pending, `--reason "The user did not want to go on without test results."` and stop. If they say yes, go on. If the tests failed, or build-and-test was skipped and nothing runnable changed, write `answer: skipped` to `.solis/operation/go-live-offer/deploy-answer.md` (overwriting any old file), then run `solis run skip go-live-offer` with each later go-live stage that `solis run status --json` lists as pending, `--reason "<plain reason>"`, and stop.

### Step 4: Ask the Question

Ask one question with `solis run wait "<question>"`:

- When `live` is not true, the question is `Want to put this on the internet now?`
- When `live` is true, the question is exactly `Put these changes live at <url>?`

Your whole reply is these three lines and nothing else, with no heading, list or recap before or after:

```
<one plain sentence: what was built and whether its tests pass>
<the question>
Yes: I help pick where to host it and show the cost before anything is paid. Not now: nothing goes online, and you can ask me any time.
```

If the owner must know a risk before answering (something untested, a security problem), add it to the first line in everyday words. Everything else you built, decided or skipped stays in `.solis/`. No file names, commands, status codes, stage names or technical terms.

When the user answers, run `solis run continue`. Keep their answer in their words. When `live` is true and they said yes, ask the follow-up only now: `solis run wait "Are the host, <host>, and this address still right?"`, then `solis run continue`.

If the user says the app is gone, run `solis deploy record --forget-url`, treat the app as not live, and ask the first question instead.

If the user says no to the follow-up because the host or address is wrong, run `solis deploy record --forget-url`. In a bugfix, refactor or security-patch run, write `answer: skipped` to `.solis/operation/go-live-offer/deploy-answer.md` (overwriting any old file), then skip the stage as in Step 2. Otherwise treat it as a first-time yes (`answer: yes`).

### Step 5: Record the Answer

- **Not now:** run `solis deploy record --declined`. Write `deploy-answer.md` with `answer: not now`. Tell the user they can run `/solis:deploy` any time they want to put this on the internet. Skip the later stages of this run that are still pending (`hosting-choice`, `deploy-ready`, `go-live` and `watch-setup`, only those `solis run status --json` lists) in one command: `solis run skip <slugs> --reason "The user chose not to go online now."`. Never ask again in this run.
- **Yes, first time:** write `answer: yes`.
- **Yes, to put changes live:** write `answer: redeploy`.

Write the user's words under `## Their Words` in `deploy-answer.md`. Where their words go in a `--said "..."`, first remove double quotes, backticks and `$` from them.

### Last Step: Finish

Show the user a one-line summary of the answer. Then run `solis run done go-live-offer`.
