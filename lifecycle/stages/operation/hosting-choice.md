---
slug: hosting-choice
phase: operation
execution: CONDITIONAL
condition: Skip when the user said not now, or when the app already has a host and the user wants the same host.
lead_agent: researcher
support_agents: []
mode: inline
produces:
  - hosting-decision
consumes:
  - artifact: deploy-answer
    required: false
  - artifact: stack-decision
    required: false
requires_stage:
  - go-live-offer
scopes:
  - feature
  - mvp
  - express
  - classic
  - deploy
inputs: The deploy answer, the deploy status, and the stack from stack-decision or from the project itself
outputs: "hosting-decision.md under .legion/operation/hosting-choice/"
---

# Hosting Choice

Lead: `researcher`. Find a host that fits this project, its database needs and the user's monthly budget, then get the user's yes before anything is set up. This stage runs inline: the conductor researches the options and asks the user. Keep the words plain. Point to `/legion:explain` when the user seems unsure.

## Steps

### Step 1: Read the Deploy Status

Run `legion deploy status --json`. When `declined_this_run` is true, run `legion run skip hosting-choice --reason "The user said not now."` and stop. Read `.legion/operation/go-live-offer/deploy-answer.md`. Unless it says `answer: yes` or `answer: redeploy`, run `legion run skip hosting-choice --reason "The user did not ask to go live."` and stop (this holds in a deploy run too). When `live` is true, or `host` is set and the deploy answer says `redeploy`, run `legion run skip hosting-choice --reason "Same host: the app already runs there."` and stop.

### Step 2: Ask for the Budget

When `budget_amount` is null (0 counts as set), ask with `legion run wait "How much can you spend a month on hosting? 0 is fine."`. When the user answers, run `legion run continue`, then record the amount with `legion deploy record --budget N [--currency XXX]`. Turn "$10" into `--budget 10 --currency USD`.

### Step 3: Read the Stack

Read `stack-decision.md` from `.legion/inception/stack-selection/` if it exists. Otherwise read the project's own files that name its language, framework and database.

### Step 4: Research the Hosts

Start from the hints in `lifecycle/knowledge/hosts.md`. Use the web tools (WebSearch and WebFetch) to check each option against the stack, the database needs and the budget. Record the current monthly price, the free-tier limits, the source URL and the date you checked. Send only stack and library names to these sources. Never send the user's words, file paths or code.

If no web tools are available, give the user the pricing-page URL for each option from `hosts.md` and ask them to check the price with `legion run wait "<the URLs: check the price on each page, and tell me the monthly cost>"`. When they answer, run `legion run continue`. Write `Checked: YYYY-MM-DD (checked by you)` as the date line, and keep the pricing-page URL in `Source:`.

### Step 5: Write the Decision

Write `hosting-decision.md` with these parts:

- `## Options`: one `### <host>` section per option, at least two. When only one host fits, list the next-best as the second option. Each holds a `Price:` line, a `Free tier:` line, a `Source:` line with the URL, a `Checked:` line with the date as YYYY-MM-DD, and a `Fits because:` line.
- One line that starts with `Recommended: <host> — <plain reasons>`. Use exactly one such line.

### Step 6: Ask for the Host

Ask with `legion run wait "<the recommended host, its monthly price, and why it fits: use <host>, yes or no?>"`. When the user answers, run `legion run continue`. If they pick another option, use theirs. If they name a host you did not research, research it first (Step 4) and add it as an option. If they reject every option, go to Step 7 (ready-only). Then run `legion deploy record --host <host>`.

### Step 7: Handle No Host

If the user will not pay and nothing free fits, or the user will not make an account, run `legion deploy record --ready-only`. Tell them they will get the files and a guide to deploy it themselves later.

### Last Step: Finish

Show the user a one-line summary of the host chosen, or of the ready-only choice. Then run `legion run done hosting-choice`.
