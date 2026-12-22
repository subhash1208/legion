# Legion

Designed by [Subhash Medaka](https://github.com/subhash1208).

An agentic crew setup that takes one prompt to production.

*One prompt. A legion of agents.* · *No team? No problem.*

## Install
Get the code: `git clone --branch main https://github.com/subhash1208/legion` (or download [the main branch as a ZIP](https://github.com/subhash1208/legion/archive/refs/heads/main.zip) and unpack it), then open a terminal in that folder.

Run the one-command installer from that folder. It sets up everything (Python, Node, helper
plugins, safety rules, security mode):

- Windows: `powershell -ExecutionPolicy Bypass -File install.ps1`
- macOS, Linux, WSL2: `sh install.sh`

Or add only the plugin from Claude Code. (A marketplace is the list of plugins Claude Code installs from.) This needs Python 3.9 or newer already installed; without it Legion's safety
checks block actions and the plugin is no use:

```
claude plugin marketplace add subhash1208/legion#main
claude plugin install legion@legion
```

The plugin gives you Legion's skills, rules, guards, helper agents and the `legion` command inside Claude. Safety rules in
Claude's settings, a security mode and the `legion` command in your own terminal need the installer above.

What you need:

| Tool | Needed | Recommended |
| --- | --- | --- |
| Python | 3.9 or newer works | 3.14 |
| Node.js | optional (only two extra helpers need it: memory and step-by-step thinking) | 26 |
| Git | any version | |

Then open Claude Code and say hi: Legion offers `/legion:start`, a short first-time setup. See
[docs/install.md](docs/install.md#first-session).

Using Claude Code on the web? See [docs/cloud.md](docs/cloud.md).

It is safe to run twice. See `docs/install.md` for what each step does.

To update later, run `legion update` in your own terminal. Once installed, you can delete the folder you downloaded: Legion runs from its own copy and updates come from GitHub.

## Setting up a project
Run `/legion:setup-project` in a project folder. Legion studies the project and writes its skills: the house
style the team already follows, the rules it has written down, and safety practice for its stack.

- For a new project with no code yet, Legion first asks you to describe the problem and approve a recommended stack, then writes the skills.
- For existing code, Legion asks one question: should these be the project's rules from now on?
- Skills go in `.claude/skills/`. Legion does not commit them; review the files and commit them yourself.
- If your team has changed a skill, Legion leaves your version alone and puts the new draft beside it.
- Run `/legion:setup-project` again whenever the project changes: it studies the project afresh and refreshes the skills. Your edits are kept.

## Going live
At the end of a build run Legion asks once whether to put the project on the internet. Say no and nothing happens; you can ask later with `/legion:deploy`.

- Legion asks once how much you can spend a month on hosting. Say `0` if you want free only.
- It looks up current hosts and their prices, and recommends one that fits the project and your budget.
- You log in to the host yourself, and you type the secret keys into the host's dashboard only. Legion never asks for them, and a guard (a safety check that stops a command) blocks any command that prints their values.
- Nothing goes live without your yes. Legion asks before each deploy and states the monthly price of a new plan.
- After the deploy, Legion checks that the address answers, and turns on the host's free alerts and logs where the host allows it, and suggests a free uptime monitor you can sign up for yourself.
- If you have no account yet, or a login fails, Legion writes `DEPLOY.md` and the files you need, then stops.
- Once the app is live, later runs ask "Put these changes live?" themselves. `/legion:deploy` is for going live any other time.

## How a run works
Say `/legion:run` and what you want ("add a login page", "fix the typo in the README"). Legion picks a work type (the kind of job: a small fix, a new feature, a deploy),
then walks it stage by stage (a stage is one step of the job: requirements, design, code, tests, and a deploy plan). Each stage must write real files
under `.legion/` before it counts as done, and a stage with a leftover `TODO` is sent back.

| Work type | For |
|---|---|
| `express` | Lightest run, requirements to deploy |
| `poc` | Prove an idea fast |
| `mvp` | Ship the core, skip the heavy operations |
| `feature` | A new feature, practical depth |
| `bugfix` | Fix one specific bug |
| `refactor` | Clean up existing code |
| `security-patch` | Respond to a CVE |
| `infra` | Infrastructure changes |
| `deploy` | Put the project on the internet, or update it (`/legion:deploy`) |
| `enterprise` | Regulated work, full audit trail |
| `classic` | Full ceremony through design and code |
| `workshop` | A facilitated group session |
| `setup` | Study this project and write its skills (`/legion:setup-project`) |

It stops only when it needs you: a question only you can answer, spending money, deploying, or anything that cannot be
undone. For those, Claude must ask you first, and it records your yes with `legion run approve`, which accepts only
words you really typed. A yes covers the stage it was given in, for up to 60 minutes (or 60 minutes outside a run). If you hit a usage limit
the run pauses; say continue later and it picks up where it was. If Claude stops while stages remain, it is sent back
to work, and after 3 tries with no progress the run is marked stuck and you are told.

Check on it any time with `legion run status`. Other commands: `legion run work-types`, `next`, `done`, `skip`,
`wait`, `continue`, `reopen`, `approve`. The run file `.legion/state.yaml` is never edited by hand; a guard blocks it.

## License

Apache License 2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE). Copyright 2026 Subhash Medaka.
