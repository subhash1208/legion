# Legion Solis

Designed by [Subhash Medaka](https://github.com/subhash1208).

"Solis" for short. Legion 0.8 and older is this same product under its old name; coming from it? See [docs/install.md](docs/install.md#coming-from-legion-08-or-older).

An agentic crew setup that takes one prompt to production.

*One prompt. A legion of agents.* · *No team? No problem.*

## Install
Get the code: `git clone --branch main https://github.com/subhash1208/legion-solis` (or download [the main branch as a ZIP](https://github.com/subhash1208/legion-solis/archive/refs/heads/main.zip) and unpack it), then open a terminal in that folder.

Run the one-command installer from that folder. It sets up everything (Python, Node, helper
plugins, safety rules, security mode):

- Windows: `powershell -ExecutionPolicy Bypass -File install.ps1`
- macOS, Linux, WSL2: `sh install.sh`

On a Mac without Homebrew, the installer asks first and then installs it with Homebrew's own installer. Homebrew's installer no longer works on Intel Macs; on those, the installer says what to install by hand. See [docs/install.md](docs/install.md).

Or add only the plugin from Claude Code. (A marketplace is the list of plugins Claude Code installs from.) This needs Python 3.9 or newer already installed; without it Solis's safety
checks block actions and the plugin is no use:

On Windows, install Git first: without it Claude Code cannot add the plugin, and Solis's checks cannot run.

```
claude plugin marketplace add subhash1208/legion-marketplace#main
claude plugin install solis-full@legion
```

The plugin gives you Solis's skills, rules, guards, helper agents and the `solis` command inside Claude. Safety rules in
Claude's settings, a security mode and the `solis` command in your own terminal need the installer above.

What you need:

| Tool | Needed | Recommended |
| --- | --- | --- |
| Python | 3.9 or newer works | 3.14 |
| Node.js | optional (only two extra helpers need it: memory and step-by-step thinking) | 26 |
| Git | any version | |

Claude Code 2.1.354 or newer, for Solis's model choices (`claude update` gets it if yours is older).

Then open Claude Code and say hi: Solis offers `/solis:start`, a short first-time setup. See
[docs/install.md](docs/install.md#first-session).

Using Claude Code on the web? See [docs/cloud.md](docs/cloud.md).

Away from your computer? See [docs/away.md](docs/away.md).

It is safe to run twice. See `docs/install.md` for what each step does.

To update later, run `solis update` in your own terminal. You can also ask Claude to update Solis; it asks you every time. Once installed, you can delete the folder you downloaded: Solis runs from its own copy and updates come from GitHub. Plugin-only installs have no `solis` command: update them with `claude plugin marketplace update legion`, then `claude plugin update solis@legion`.

## Setting up a project
Every run in a project that is not set up asks first: "This project isn't set up yet. Want me to do that first?" Yes: Solis studies the project, writes its skills (best-practice rules for the tools the project uses, so the code follows them), then does your request. No: this run goes on without setup, and only that run; the next run asks again. Once a project is set up, runs do not ask. You can also run `/solis:setup-project` in a project folder at any time.

- For a new project, Solis asks you to describe the problem only when your request does not say it. It then recommends a stack for you to approve, and writes the skills.
- For existing code, Solis asks one question: should these be the project's rules from now on?
- Skills go in `.claude/skills/`. Solis does not commit them; review the files and commit them yourself.
- If your team has changed a skill, Solis leaves your version alone and puts the new draft beside it.
- Run `/solis:setup-project` again whenever the project changes: it studies the project afresh and refreshes the skills. Your edits are kept.

## Going live
At the end of a build run Solis asks once whether to put the project on the internet. Say no and nothing happens; you can ask later with `/solis:deploy`.

- Solis asks once how much you can spend a month on hosting. Say `0` if you want free only.
- It looks up current hosts and their prices, and recommends one that fits the project and your budget.
- You log in to the host yourself, and you type the secret keys into the host's dashboard only. Solis never asks for them, and a guard (a safety check that stops a command) blocks the common commands that print their values.
- Nothing goes live without your yes. Solis asks before each deploy and states the monthly price of a new plan.
- After the deploy, Solis checks that the address answers, and turns on the host's free alerts and logs where the host allows it, and suggests a free uptime monitor you can sign up for yourself.
- If you have no account yet, or a login fails, Solis writes `DEPLOY.md` and the files you need, then stops.
- Once the app is live, later runs ask "Put these changes live?" themselves. `/solis:deploy` is for going live any other time.

## How a run works
Say `/solis:run` and what you want ("add a login page", "fix the typo in the README"). Solis picks a work type (the kind of job: a small fix, a new feature, a deploy),
then walks it stage by stage (a stage is one step of the job: requirements, design, code, tests, and a deploy plan). Each stage must write real files
under `.solis/` before it counts as done, and a stage with a leftover `TODO` is sent back. If the code changed since Solis last wrote about it, the next run checks its notes first and updates only the ones the change touches. An app with a screen is checked in Chrome or Edge on your computer (`solis browser check`), hidden unless you chose to watch. In a project that is not set up yet, Solis asks first whether to set it up (see [Setting up a project](#setting-up-a-project)).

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
| `deploy` | Put the project on the internet, or update it (`/solis:deploy`) |
| `enterprise` | Regulated work, every stage written down |
| `classic` | Full ceremony through design and code |
| `workshop` | A facilitated group session |
| `setup` | Study this project and write its skills (`/solis:setup-project`) |

It stops only when it needs you: a question only you can answer, spending money, deploying, or anything that cannot be
undone. For those, Claude must ask you first, and it records your yes with `solis run approve`, which accepts only
words you really typed. A yes lasts up to 60 minutes. Inside a run it also ends when that stage does. If you hit a usage limit
the run pauses; say continue later and it picks up where it was. If Claude stops while stages remain, it is sent back
to work, and after 3 tries with no progress the run is marked stuck and you are told.

Check on it any time with `solis run status`. Other commands: `solis run start`, `work-types`, `next`, `done`, `skip`,
`wait`, `continue`, `pause`, `review`, `reopen`, `approve`. The run file `.solis/state.yaml` is never edited by hand; a guard blocks it.

## What Solis changes on your computer
- **Claude settings** (`settings.json` in your Claude folder): safety rules, the helper setting (`CLAUDE_CODE_FORK_SUBAGENT`, so helpers finish before Claude carries on), your security mode, and the main model and effort once you pick a plan. Solis keeps a backup copy first.
- **Agent files** in `~/.claude/agents`: the `solis-*.md` files. Your own agent files are never touched.
- **Plugins and marketplaces**: Solis's marketplace (`subhash1208/legion-marketplace`, which gets Solis from `subhash1208/legion-solis`) and Claude's official one (`anthropics/claude-plugins-official`), with the plugins Solis, Context7, security-guidance, ponytail, property-based-testing and mutation-testing. `--with` adds superpowers and pstack.
- **Automatic updates**, only if you accept them: Solis's marketplace entry in your Claude settings is set to update itself.
- **Programs, only when missing**: Git, mise and Claude Code (on Windows, Git and mise come through winget). Through mise: Node 26 and Python 3.14.
- **The `solis` command**: a copy of Solis's code in `~/.solis/app` and the command in `~/.local/bin`. That folder is put on your PATH: in your shell profile on macOS, Linux and WSL2; in your Windows user Path when Claude Code is in it.
- **Two helper servers** (memory and step-by-step thinking), only with Node 24 or newer.
- **mise**: Node 26 and Python 3.14 as mise's global defaults, set only when mise does not already give them. Mise's shims folder goes on your shell profile (macOS, Linux, WSL2) or your Windows user Path.
- **In each project you use**: `.solis/` appears after a run or setup, and `solis-*` skills in `.claude/skills/` after `/solis:setup-project`. `solis security <mode> --project` writes that project's `.claude/settings.local.json`.

**Plugin-only installs** (the plugin added from Claude Code, without the installer) get Solis with its guards and skills. The three helper plugins (ponytail, property-based-testing and mutation-testing) are optional there: `solis-full@legion` installs Solis with all three, and `solis@legion` installs Solis alone, which works without them and tells you once how to add any that are missing. Solis's agent files are written at the first session, with the Pro table; the main model waits until you choose a plan. They do not get the safety rules, helper setting, security mode, the `solis` command in your own terminal, the two helper servers, or the mise and PATH changes.

## Skills
Type these in Claude Code:

- `/solis:start`: first-time setup, one question at a time.
- `/solis:settings`: show or change Solis's settings.
- `/solis:setup-project`: study a project and write its skills.
- `/solis:run`: drive a whole build run from one request.
- `/solis:plan`: plan a task without implementing it.
- `/solis:review`: read-only bug hunt on your uncommitted changes.
- `/solis:run-repo-tests`: run the exact test or lint command for a repo.
- `/solis:explain`: explain the last question or term in plain words.
- `/solis:remember`: save the session's durable facts to memory.
- `/solis:deploy`: put the project on the internet, each step with your yes.

## Privacy
- **Stored on your computer** in `~/.solis` (or the folder named by `SOLIS_HOME`; after an update from Legion 0.8 the old `~/.legion` folder is kept as it was): your saved answers, the memory file (`memory.jsonl`), the folders where Solis has been used with their first and last dates (`projects.json`, listed by `solis projects`), and the last 10 prompts you typed in each project, as plain text in `user-words`.
- **Command text on disk**: a question waiting for your answer is kept in `asks` as plain text with the command it is about. An expired one is removed only when a later question is asked. The rules you save for those questions (`approvals-asks.json`) hold command text too: `solis security forget` clears this project's, and `solis security forget --all` clears every project's.
- **Contacted over the internet**: a version check once a day to `raw.githubusercontent.com` (turn it off with `SOLIS_NO_UPDATE_CHECK=1`); downloads during install of any tool the installer is missing (Git, mise, Node, Python, Claude Code) and the helper packages; plugin marketplaces on GitHub when plugins are added or updated; and the Context7 plugin, which receives the lookup queries Claude writes.

## Uninstall
Full setup: run `solis uninstall` in your own terminal, not inside Claude, and close every Claude Code window first. It lists what Solis installed and asks about each part, including what Legion 0.8 and older installed. `solis uninstall --dry-run` shows the list and changes nothing. A normal run then asks whether to keep the tools the setup installed (Git, mise, Node, Python, Claude Code) or remove them too; anything but `remove` keeps them. Folders on your PATH stay while Claude Code, Node, Python or other programs still use them, and Solis says which ones it left. If Solis's folder holds a memory file, uninstall first copies it to `solis-memory-backup.jsonl` in the folder above Solis's folder.

Plugin only: clone the repo, then run the uninstaller from the clone (use `python3` on macOS and Linux):

```
git clone --depth 1 --branch main https://github.com/subhash1208/legion-solis
cd legion-solis
python -m installer.solis_cli uninstall
```

## License

Apache License 2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE). Copyright 2026 Subhash Medaka.
