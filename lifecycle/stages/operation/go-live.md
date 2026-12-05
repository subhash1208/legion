---
slug: go-live
phase: operation
execution: CONDITIONAL
condition: Skip when the user said not now, when the user chose ready-only, or when a bugfix, refactor or security-patch run has no redeploy answer.
lead_agent: pipeline-deploy
support_agents: []
mode: inline
produces:
  - go-live-log
consumes:
  - artifact: deploy-ready
    required: false
  - artifact: hosting-decision
    required: false
requires_stage:
  - deploy-ready
  - go-live-offer
scopes:
  - feature
  - mvp
  - express
  - classic
  - bugfix
  - refactor
  - security-patch
  - deploy
inputs: The deploy status, the deploy files from deploy-ready, the chosen host from hosting-decision, and the deploy answer
outputs: "go-live-log.md under .legion/operation/go-live/"
---

# Go-Live

Lead: `pipeline-deploy`. Put the project on the chosen host, but only after the user says yes in their own words. This stage runs inline: the conductor walks the user through each step and asks the user to run the login and secret commands themselves. Keep the words plain. Point to `/legion:explain` when the user seems unsure.

Never open `.env` or any `.env*` file other than `.env.example`. Never ask the user for a key or a password in chat. Nothing goes live without `legion run approve deploy --said "<the user's words>"` first.

## Steps

### Step 1: Read the Deploy Status

Run `legion deploy status --json`. When `declined_this_run` or `ready_only` is true, run `legion run skip go-live --reason "<plain reason>"` and stop. For a bugfix, refactor or security-patch run, skip unless the deploy answer says `redeploy`.

### Step 2: Check the Account

Check the host's command line tool. If it is missing, explain the install in one line and ask with `legion run wait "<the install, in one line: install it, yes or no?>"`. When the user answers, run `legion run continue`.

Ask the user to log in themselves by typing `! <host> login` in the prompt. Then check the login with the host's read-only who-am-I command from its official docs. Do not run the login for them.

### Step 3: Walk Through the Secrets

Walk the user through each key in `.env.example`. Tell them to put each value into the host's dashboard, or into an env command they run themselves. Never ask for a value.

If the user pastes a key into the chat, reply with exactly this line, and nothing more about the key:

Please don't paste keys here. Treat that key as leaked: make a new one on <host> and delete the old one.

### Step 4: Ask, Then Deploy

Ask with `legion run wait "Deploy to <host> now?"`. When the user answers, run `legion run continue`.

- When the answer is no, run `legion run skip go-live --reason "The user did not say yes to the deploy."` and stop.
- When the answer is yes, run `legion run approve deploy --said "<their exact words>"`. If the host charges more than the budget recorded, also run `legion run approve spend --said "<their exact words>"`.
- Only then run the deploy. For a host that deploys on a plain push to the main branch, record the approval before that push.

### Step 5: Check and Record

Run `legion deploy check <url>`. It prints `Smoke check: <status>`. Then run `legion deploy record --url <url> --host <host>`.

### Step 6: Write the Log

Write `go-live-log.md` under `.legion/operation/go-live/`. It holds the URL, the last lines of the deploy command's output with any secret removed, and the `Smoke check:` line.

### Step 7: Handle a Failure

If the deploy or the smoke check fails, explain what failed in plain words, and point to `DEPLOY.md`. Leave the stage for the user to retry or stop. Do not run `legion run done go-live`.

### Last Step: Finish

Show the user a one-line summary: the address, and whether the smoke check passed. Then run `legion run done go-live`.
