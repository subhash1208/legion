# Installing Legion

This guide is for anyone, technical or not. Setup takes a few minutes and mostly runs itself.

## What you need
- A computer running Windows, macOS, Linux, or Windows with WSL2.
- A Claude subscription that includes Claude Code. The installer sets up Claude Code if it is missing.
- An internet connection.

| Tool | Needed | Recommended |
| --- | --- | --- |
| Python | 3.9 or newer works | 3.14 |
| Node.js | optional (only two extra helpers need it: memory and step-by-step thinking) | 26 |
| Git | any version | |

The installer installs Python 3.14 only when Python is missing or older than 3.9. If you have Python 3.9 or 3.10 it
leaves it alone and adds a note, because those versions no longer get security fixes. Without Node, the installer
skips the two extra helpers and carries on.

You do not need administrator rights for the tools mise installs (more on mise below).

## Install in one command
Download or clone Legion, open a terminal in its folder, and run the line for your system.

- **Windows (PowerShell):** `powershell -ExecutionPolicy Bypass -File install.ps1`
- **macOS, Linux, WSL2:** `sh install.sh`

Add `--dry-run` (Windows: `-DryRun`) to see what would happen without changing anything.

If you already have Claude Code and Python 3.9 or newer, there is a shorter route: run `claude plugin marketplace add
subhash1208/legion`, then `claude plugin install legion@legion`. That adds the Legion plugin and its three helper plugins (ponytail, property-based-testing, mutation-testing). It does not
set Legion's safety floor or security mode, add the `legion` command to your own terminal, or add the memory and thinking
tools; the one command above sets up everything. Without Python 3.9 or newer, Legion blocks actions until you run the installer or turn it off with
`claude plugin disable legion`.

## What each step does
1. **Check your computer.** Looks for Git, Python 3.9 or newer, Claude Code and (optionally) Node. It installs nothing.
2. **Plugins.** A plugin is an add-on for Claude Code. This adds Legion and its helpers:
   `legion@legion`, `context7@claude-plugins-official`, `security-guidance@claude-plugins-official`,
   `ponytail@legion`, `property-based-testing@legion` and `mutation-testing@legion`.
3. **Memory and thinking tools (optional, needs Node 24 or newer).** Skipped with a plain note when Node is missing. Adds two small helper programs Claude can call (called MCP servers):
   `memory` gives Claude a memory between chats, and `sequential-thinking` helps it think step by step.
4. **Safety floor.** Adds rules to your Claude settings that stop Claude from reading your secrets, wiping folders,
   force-pushing, running downloaded scripts blindly, or loosening its own permissions.
5. **Security mode.** You choose how much Claude does without asking (see below).
6. **The `legion` command.** Copies Legion's code to `~/.legion/app`, adds the `legion` command to `~/.local/bin`
   (`legion.cmd` too on Windows), and sets up Legion's agents with the right model for each job. If that folder is
   not on your PATH, the installer tells you the full path to use.

When it finishes it says: *Open Claude Code anywhere and say hi.*

## Why the community plugins are pinned
Plugins written by other people are locked to a version the Legion team has reviewed, so a later change by a stranger
cannot reach your machine without a review. Details: `docs/pinned-plugins.md`.

## Why mise
mise is one small tool that installs the right Node 26 and Python 3.14 for you, without administrator rights and
without touching the Python or Node your other projects use. Legion's safety checks run in a plain shell that does not
read your personal startup files, so they need to find Python by themselves. The installer therefore puts mise's
"shims" folder on your PATH. The PATH is the list of folders your computer searches when you type a program name;
a shim is a tiny stand-in that points to the right version.

## Running it again
Safe any time. A second run checks each step, reports `Already done, nothing changed.` and changes nothing. If a step
had a problem, fix what it says and run it again; only the missing pieces are added. Anything you already set up
yourself (a plugin or a server with the same name) is left as it is.

## Optional extras
Add them with `--with`, for example `--with superpowers,pstack` (Windows: `-With superpowers,pstack`). The extras are
`superpowers@claude-plugins-official` and `pstack@legion`. In a terminal the installer also offers them as yes/no questions.

## The three security modes
You pick one in the terminal. Nothing is chosen for you; with no terminal the choice is left open and the installer
tells you to run it again.
- **Automatic:** Claude does most things on its own and only asks for the risky ones. Fastest, least control.
- **Manual:** Claude asks before most things. Slowest, most control.
- **Sandboxed:** Claude's commands run in a locked box that cannot reach the rest of your files or the internet freely;
  safe ones run on their own, the rest ask. Not offered on plain Windows, because the locked box does not run there.
  Install WSL2 and run Legion inside it to get this mode.

Your choice is saved in `~/.legion/security.json` (or the folder named by `LEGION_HOME`). Security can be loosened only
by a command you run yourself in your own terminal, never by Claude and never from chat: `legion security <mode>`.
It asks you to type `yes`. Claude can make security stricter for you, but never looser.

## First session
Open Claude Code and say hi. Legion notices it is not set up yet and offers `/legion:start`, a short chat, one question
at a time:
1. What to call the agent, your name, and how it should address you.
2. Whether you have Claude Pro or Max. Claude Code can't see your plan, and Legion uses it to pick which models do
   which job.
3. A quick machine check. On a computer with 8 GB of memory or less, or a spinning disk, it suggests lite mode: fewer
   agents at once, and heavy work offered to a cloud session.
4. Your security mode (loosening it is done by you, in your terminal).
5. Whether it stops only where it truly needs you, or also at the end of each stage. It always stops before spending
   money, deploying, or anything that can't be undone.
6. A first project folder.

Every answer is also saved to Legion's memory. Change any answer later with `/legion:settings`, or from your terminal:

| Command | What it does |
|---|---|
| `legion profile` | Shows your answers |
| `legion profile set plan=max` | Changes one answer (`agent_name`, `user_name`, `address`, `plan`, `approvals`, `lite`, `project`) |
| `legion machine` | Checks memory and disk; `--save` stores the lite-mode suggestion |
| `legion security` | Shows the security mode; `legion security <mode>` changes it |
| `legion apply` | Updates Legion's agents and main model after a plan change |

Legion writes its agents as `~/.claude/agents/legion-*.md`. It never touches an agent file of yours, and it only sets
the main model if you have not picked one yourself.

## Your first run
In a project folder, open Claude Code and say `/legion:run fix the typo in the README`. Legion picks a work type (here
`bugfix`), tells you in one sentence, and starts. Each stage prints one plain line as it finishes; the files it writes
are under `.legion/` in your project. You do not need to answer anything unless it asks.

- Where it is: `legion run status`.
- It stops for a question, or before it spends money, deploys or does something that cannot be undone. Answer in your
  own words; Legion records your yes with `legion run approve`, and only your typed words count.
- Usage limit: the run pauses by itself. Open Claude Code later and say continue.
- To stop: tell Claude to stop or pause; it runs `legion run pause` and ends the turn. A new Claude Code session also starts a running run paused. Say continue to go on (`legion run next`).
- Want a pause after every stage? `legion profile set approvals=strict`.
- Stuck: say continue, and Legion runs `legion run continue` to try again. To start over instead: `legion run start --work-type NAME --request "TEXT" --replace` moves the old run aside.

## Setting up a project
`/legion:setup-project` in a project folder studies that project and writes its skills. The steps and the one question
it asks are in the [README](../README.md#setting-up-a-project).

## What the installer never does
- It never asks for, reads or prints a password, key or token.
- It never pipes a download straight into a shell: downloads are saved to a file first, then run.
- It never weakens your security: it only adds safety rules, never removes yours, and keeps one backup of your settings
  (`settings.json.legion-backup`) before the first change.

## Later
For Python projects Legion will suggest `uv` during project setup. The installer does not install it.
