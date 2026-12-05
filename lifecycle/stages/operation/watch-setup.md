---
slug: watch-setup
phase: operation
execution: CONDITIONAL
condition: Skip when the app is not live.
lead_agent: operations
support_agents: []
mode: inline
produces:
  - watch
consumes:
  - artifact: go-live-log
    required: false
requires_stage:
  - go-live
scopes:
  - feature
  - mvp
  - express
  - classic
  - deploy
inputs: The go-live log and the deploy status
outputs: "watch.md under .legion/operation/watch-setup/"
---

# Watch Setup

Lead: `operations`. Turn on the free alerts and log views the host already gives, and recommend one free uptime monitor. This stage runs inline and asks no questions.

## Steps

### Step 1: Check the Deploy Status

Run `legion deploy status --json`. When `declined_this_run` is true, run `legion run skip watch-setup --reason "The user said not now."` and stop. Read `.legion/operation/go-live-offer/deploy-answer.md`. Unless it says `answer: yes` or `answer: redeploy`, run `legion run skip watch-setup --reason "The user did not ask to go live."` and stop (this holds in a deploy run too). When `live` is not true, run `legion run skip watch-setup --reason "This app is not live, so there is nothing to watch."` and stop.

### Step 2: Turn On the Free Watching

Turn on the host's free built-in alerts or log views where the host's command line tool or dashboard allows it. Use the host's official docs for the command.

Recommend one free uptime monitor for the user to sign up for themselves. Do not sign up for it, and do not ask for its login.

### Step 3: Write the Watch Record

Write `watch.md` under `.legion/operation/watch-setup/`. It says what is watched, where alerts go, how to see the logs on this host, and how to roll back on this host.

### Last Step: Finish

Show the user a one-line summary of what is watched. Then run `legion run done watch-setup`.
