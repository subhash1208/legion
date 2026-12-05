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

Run `legion deploy status --json`. When `declined_this_run` or `ready_only` is true, run `legion run skip go-live --reason "<plain reason>"` and stop. Read `.legion/operation/go-live-offer/deploy-answer.md`. Unless it says `answer: yes` or `answer: redeploy`, run `legion run skip go-live --reason "The user did not ask to go live."` and stop (this holds in a deploy run too). For a bugfix, refactor or security-patch run, skip unless the deploy answer says `redeploy`.

### Step 2: Check the Account

Check the host's command line tool. If it is missing, explain the install in one line and ask with `legion run wait "<the install, in one line: install it, yes or no?>"`. When the user answers, run `legion run continue`. If the answer is no, run `legion run skip go-live --reason "The host's tool is not installed."`, point to `DEPLOY.md`, and stop.

Ask the user to log in themselves by typing `! <host> login` in the prompt. Do not run the login for them. If the login asks a question there, tell them to open a terminal window and run it there. Then run `legion run wait "<tell me when you have logged in>"`, and when the user answers, run `legion run continue`. Then check the login with the host's read-only who-am-I command from its official docs. If the who-am-I check fails, ask again once: run `legion run wait "<the login did not check out; log in again, then tell me>"`, and when the user answers, run `legion run continue`, then check once more. After two failed checks, run `legion run skip go-live --reason "<plain reason>"`, point to `DEPLOY.md`, and stop. No loops.

### Step 3: Walk Through the Secrets

Walk the user through each key in `.env.example`. Tell them to put each value into the host's dashboard only. Never tell them to type a value into a `!` command in this chat, and never ask for a value. Never run a command that prints or downloads setting values (for example `heroku config`, `railway variables`, `netlify env:list`, `vercel env pull`); the guard blocks them. Ask the user to confirm each one is set instead. After each secret, run `legion run wait "<tell me when that one is set>"`, and when the user answers, `legion run continue`, before the next one.

If the user pastes a key into the chat, reply with exactly this line, and nothing more about the key:

Please don't paste keys here. Treat that key as leaked: make a new one on <host> and delete the old one.

### Step 4: Ask, Then Deploy

Ask with `legion run wait "Deploy to <host> now? It costs <monthly price from hosting-decision> a month."`. When the user answers, run `legion run continue`.

- When the answer is no, run `legion deploy record --declined`, then `legion run skip go-live --reason "The user did not say yes to the deploy."` and stop.
- When the answer is yes, run `legion run approve deploy --said "<their words>"`. If the monthly price is above 0, also run `legion run approve spend --said "<their words>"`. In `--said`, first remove double quotes, backticks and `$` from their words.
- Only then run the deploy. For a host that deploys on a plain push to the main branch, record the approval before that push.

When hosting-choice did not run in this run (`legion run status --json` shows it skipped or absent), the plan was chosen before, even if an old `.legion/operation/hosting-choice/hosting-decision.md` is still there, so the deploy question does not state a price. Ask `legion run wait "Deploy to <host> now on the plan you chose before?"` instead, then `legion run continue`. Record no spend approval for it. If the user says they are changing plan, ask `legion run wait "What is the new monthly price for the plan you are changing to?"`, then `legion run continue`. Treat that price as in the first-time case: ask the deploy question again with that price, and approve spend when it is above 0.

### Step 5: Check and Record

The URL comes from the deploy command's output. If the host prints none (Pages-style), ask the user for it with `legion run wait`, then `legion run continue`. As soon as the deploy command succeeds, run `legion deploy record --url <url> --host <host>`. Then run `legion deploy check <url>`. It prints `Smoke check: <status>`.

### Step 6: Write the Log

Write `go-live-log.md` under `.legion/operation/go-live/`. It holds the URL, the last lines of the deploy command's output with any secret removed, and the `Smoke check:` line.

### Step 7: Handle a Failure

If the deploy or the smoke check fails, explain what failed in plain words, and point to `DEPLOY.md`. Leave the stage for the user to retry or stop. A deploy yes lasts 60 minutes; before a retry deploy after that, ask the deploy question again and record the new yes. A retry after a successful deploy runs only `legion deploy check <url>`, never a second deploy. Do not run `legion run done go-live`.

### Last Step: Finish

Show the user a one-line summary: the address, and whether the smoke check passed. Then run `legion run done go-live`.
