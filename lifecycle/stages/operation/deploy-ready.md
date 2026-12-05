---
slug: deploy-ready
phase: operation
execution: CONDITIONAL
condition: Skip when the user said not now. Writes files only; nothing goes live here.
lead_agent: pipeline-deploy
support_agents: []
mode: inline
produces:
  - deploy-ready
consumes:
  - artifact: hosting-decision
    required: false
requires_stage:
  - hosting-choice
scopes:
  - feature
  - mvp
  - express
  - classic
  - deploy
inputs: The chosen host from the deploy status and hosting-decision, and the project's own code and config
outputs: "deploy-ready.md under .legion/operation/deploy-ready/"
---

# Deploy Ready

Lead: `pipeline-deploy`. Write the files this project needs to run on the chosen host, and a guide the user follows. Nothing goes live in this stage. This stage runs inline and asks no questions.

Never open `.env` or any `.env*` file other than `.env.example`. Find the settings the app reads by reading the code. Never write a real value into any file.

## Steps

### Step 1: Read the Deploy Status

Run `legion deploy status --json`. When `declined_this_run` is true, run `legion run skip deploy-ready --reason "The user said not now."` and stop. Read `.legion/operation/go-live-offer/deploy-answer.md`. Unless it says `answer: yes` or `answer: redeploy`, run `legion run skip deploy-ready --reason "The user did not ask to go live."` and stop (this holds in a deploy run too). When `ready_only` is true, write the generic files: a `Dockerfile`, and a note in `DEPLOY.md` that the user picks the host.

### Step 2: Write the Files

Write these files in the project. If a Dockerfile, config file or workflow already exists, keep it and update it; never overwrite it.


- The host's own config file and, when the host runs containers, a `Dockerfile`. Use the host's needs from `lifecycle/knowledge/hosts.md`.
- `.github/workflows/test.yml` that runs the project's tests, when the project uses GitHub (it has a `.github/` folder or a github.com remote). Otherwise skip it and note the reason in `deploy-ready.md`.
- `.env.example`: every setting the app reads, each with a placeholder value such as `your-key-here`, and a comment that says where the user gets the real value.
- `.gitignore`: Never leave the real settings file unignored. Make sure `.env` is listed in it; add it if not.
- `DEPLOY.md`: numbered plain steps. Sign up on the host. Log in. Put each setting from `.env.example` into the host's dashboard. Deploy. Check the address.

### Step 3: Write the Record

Write `deploy-ready.md` under `.legion/operation/deploy-ready/`. List each file written, each file skipped and why, and the host the files are for.

### Last Step: Finish

Show the user a one-line summary: the files written and where `DEPLOY.md` is. Then run `legion run done deploy-ready`.
