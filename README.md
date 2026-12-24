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

On Windows, install Git first. Without Git Bash (it comes with Git), Legion's checks cannot run and Claude's commands are blocked.

```
claude plugin marketplace add subhash1208/legion#main
claude plugin install legion-full@legion
```

The plugin gives you Legion's skills, rules, guards, helper agents and the `legion` command inside Claude. Safety rules in
Claude's settings, a security mode and the `legion` command in your own terminal need the installer above.

What you need:

| Tool | Needed | Recommended |
| --- | --- | --- |
| Python | 3.9 or newer works | 3.14 |
| Node.js | optional (only two extra helpers need it: memory and step-by-step thinking) | 26 |
| Git | any version | |

Claude Code 2.1.354 or newer, for Legion's model choices (`claude update` gets it if yours is older).

Then open Claude Code and say hi: Legion offers `/legion:start`, a short first-time setup. See
[docs/install.md](docs/install.md#first-session).

Using Claude Code on the web? See [docs/cloud.md](docs/cloud.md).

Away from your computer? See [docs/away.md](docs/away.md).

It is safe to run twice. See `docs/install.md` for what each step does.

To update later, run `legion update` in your own terminal. From version 0.8.0 you can also ask Claude to update Legion; it asks you every time. The first update to 0.8.0 still needs your own terminal. Once installed, you can delete the folder you downloaded: Legion runs from its own copy and updates come from GitHub. Plugin-only installs have no `legion` command: update them with `claude plugin marketplace update legion`, then `claude plugin update legion@legion`.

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
- You log in to the host yourself, and you type the secret keys into the host's dashboard only. Legion never asks for them, and a guard (a safety check that stops a command) blocks the common commands that print their values.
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
| `enterprise` | Regulated work, every stage written down |
| `classic` | Full ceremony through design and code |
| `workshop` | A facilitated group session |
| `setup` | Study this project and write its skills (`/legion:setup-project`) |

It stops only when it needs you: a question only you can answer, spending money, deploying, or anything that cannot be
undone. For those, Claude must ask you first, and it records your yes with `legion run approve`, which accepts only
words you really typed. A yes lasts up to 60 minutes. Inside a run it also ends when that stage does. If you hit a usage limit
the run pauses; say continue later and it picks up where it was. If Claude stops while stages remain, it is sent back
to work, and after 3 tries with no progress the run is marked stuck and you are told.

Check on it any time with `legion run status`. Other commands: `legion run start`, `work-types`, `next`, `done`, `skip`,
`wait`, `continue`, `pause`, `reopen`, `approve`. The run file `.legion/state.yaml` is never edited by hand; a guard blocks it.

## What Legion changes on your computer
- **Claude settings** (`settings.json` in your Claude folder): safety rules, the helper setting (`CLAUDE_CODE_FORK_SUBAGENT`, so helpers finish before Claude carries on), your security mode, and the main model and effort once you pick a plan. Legion keeps a backup copy first.
- **Agent files** in `~/.claude/agents`: the `legion-*.md` files. Your own agent files are never touched.
- **Plugins and marketplaces**: Legion's marketplace (`subhash1208/legion`) and Claude's official one (`anthropics/claude-plugins-official`), with the plugins Legion, Context7, security-guidance, ponytail, property-based-testing and mutation-testing. `--with` adds superpowers and pstack.
- **Automatic updates**, only if you accept them: Legion's marketplace entry in your Claude settings is set to update itself.
- **Programs, only when missing**: Git, mise and Claude Code (on Windows, Git and mise come through winget). Through mise: Node 26 and Python 3.14.
- **The `legion` command**: a copy of Legion's code in `~/.legion/app` and the command in `~/.local/bin`. That folder is put on your PATH: in your shell profile on macOS, Linux and WSL2; in your Windows user Path when Claude Code is in it.
- **Two helper servers** (memory and step-by-step thinking), only with Node 24 or newer.
- **mise**: Node 26 and Python 3.14 as mise's global defaults, set only when mise does not already give them. Mise's shims folder goes on your shell profile (macOS, Linux, WSL2) or your Windows user Path.
- **In each project you use**: `.legion/` appears after a run or setup, and `legion-*` skills in `.claude/skills/` after `/legion:setup-project`. `legion security <mode> --project` writes that project's `.claude/settings.local.json`.

**Plugin-only installs** (the plugin added from Claude Code, without the installer) get Legion with its guards and skills. The three helper plugins (ponytail, property-based-testing and mutation-testing) are optional there: `legion-full@legion` installs Legion with all three, and `legion@legion` installs Legion alone, which works without them and tells you once how to add any that are missing. Legion's agent files are written at the first session, with the Pro table; the main model waits until you choose a plan. They do not get the safety rules, helper setting, security mode, the `legion` command in your own terminal, the two helper servers, or the mise and PATH changes.

## Skills
Type these in Claude Code:

- `/legion:start`: first-time setup, one question at a time.
- `/legion:settings`: show or change Legion's settings.
- `/legion:setup-project`: study a project and write its skills.
- `/legion:run`: drive a whole build run from one request.
- `/legion:plan`: plan a task without implementing it.
- `/legion:review`: read-only bug hunt on your uncommitted changes.
- `/legion:run-repo-tests`: run the exact test or lint command for a repo.
- `/legion:explain`: explain the last question or term in plain words.
- `/legion:remember`: save the session's durable facts to memory.
- `/legion:deploy`: put the project on the internet, each step with your yes.

## Privacy
- **Stored on your computer** in `~/.legion` (or the folder named by `LEGION_HOME`): your saved answers, the memory file (`memory.jsonl`), the folders where Legion has been used with their first and last dates (`projects.json`, listed by `legion projects`), and the last 10 prompts you typed in each project, as plain text in `user-words`.
- **Command text on disk**: a question waiting for your answer is kept in `asks` as plain text with the command it is about. An expired one is removed only when a later question is asked. The rules you save for those questions (`approvals-asks.json`) hold command text too: `legion security forget` clears this project's, and `legion security forget --all` clears every project's.
- **Contacted over the internet**: a version check once a day to `raw.githubusercontent.com` (turn it off with `LEGION_NO_UPDATE_CHECK=1`); downloads during install of any tool the installer is missing (Git, mise, Node, Python, Claude Code) and the helper packages; plugin marketplaces on GitHub when plugins are added or updated; and the Context7 plugin, which receives the lookup queries Claude writes.

## Uninstall
Full setup: run `legion uninstall` in your own terminal, not inside Claude, and close every Claude Code window first. It lists what Legion installed and asks about each part. `legion uninstall --dry-run` shows the list and changes nothing. If Legion's folder holds a memory file, uninstall first copies it to `legion-memory-backup.jsonl` in the folder above Legion's folder.

Plugin only: clone the repo, then run the uninstaller from the clone (use `python3` on macOS and Linux):

```
git clone --depth 1 --branch main https://github.com/subhash1208/legion
cd legion
python -m installer.legion_cli uninstall
```

## License

Apache License 2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE). Copyright 2026 Subhash Medaka.
