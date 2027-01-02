# Installing Solis

This guide is for anyone, technical or not. Setup takes a few minutes and mostly runs itself.

## What you need
- A computer running Windows, macOS, Linux, or Windows with WSL2.
- A Claude subscription that includes Claude Code. The installer sets up Claude Code if it is missing.
- An internet connection.
- Claude Code 2.1.354 or newer, for Solis's model choices. `claude update` gets it if yours is older.

| Tool | Needed | Recommended |
| --- | --- | --- |
| Python | 3.9 or newer works | 3.14 |
| Node.js | optional (only two extra helpers need it: memory and step-by-step thinking) | 26 |
| Git | any version | |

The installer sets mise's global defaults to Node 26 and Python 3.14, unless mise already gives those versions, even if
you already have Python 3.9 or newer. It does not remove your own Python or Node, but the defaults change which versions your terminal uses (see
[Why mise](#why-mise)). If you have Python 3.9 or 3.10, the installer adds a note that those versions no longer get
security fixes. The two extra helpers (memory and step-by-step thinking) need Node 24 or newer; without it the
installer skips them with a plain note and carries on.

You do not need administrator rights for the tools mise installs (more on mise below). On Linux there are several
exceptions, all run with sudo (administrator rights): when Git, curl or libatomic is missing, the installer installs it with your package
manager (on Debian and Ubuntu it first refreshes the package list, and curl comes with ca-certificates); and when mise is not installed, the installer enables the mise package repository, through `extrepo` on Debian
or Ubuntu and the jdxcode/mise COPR repository on Fedora. Uninstall leaves curl and libatomic, since other programs share them. On a Mac, Homebrew is the exception: it needs an administrator account.

On a Mac without Homebrew, when Git or mise is missing, the installer first explains Homebrew and asks "Install Homebrew too?". A yes runs Homebrew's own installer, which needs an administrator account, may ask for your Mac password and installs Apple's command line tools. A no installs nothing and shows the command to run yourself. Homebrew's installer no longer works on Intel Macs: on one without Homebrew, the installer stops before installing anything and tells you to install Git with `xcode-select --install` and mise from [mise's install page](https://mise.jdx.dev/installing-mise.html). An Intel Mac that already has Homebrew keeps working as before. If Terminal runs in Intel mode (Rosetta) on an Apple Silicon Mac, the installer stops and says how to turn Rosetta off for Terminal. Uninstall never removes Homebrew. If the installer put it there, uninstall says it was left and links to [Homebrew's uninstall help](https://github.com/Homebrew/install#uninstall-homebrew).

## Install in one command
Download or clone Solis, open a terminal in its folder, and run the line for your system.

- **Windows (PowerShell):** `powershell -ExecutionPolicy Bypass -File install.ps1`
- **macOS, Linux, WSL2:** `sh install.sh`

Add `--dry-run` (Windows: `-DryRun`) to see what would happen without changing anything. On macOS, Linux and WSL2 it
previews every step. On Windows, `-DryRun` previews only the tool steps (Git, mise, Node, Python, Claude Code) and not
the Solis steps; to preview those, run `python -m installer --dry-run` from this folder once Python is installed.

If you add only the plugin on Windows, install Git first: without it Claude Code cannot add the plugin, and Solis's checks cannot run.
The installer gets Git and mise through winget, Microsoft's own installer. Installing them accepts their licence terms
and winget's terms; to read about them first, run `winget show Git.Git` or `winget show jdx.mise`. Windows may ask you to
allow changes (for Git, and for Microsoft Visual C++, which mise needs). Choose Yes.

If you already have Claude Code and Python 3.9 or newer, there is a shorter route: run `claude plugin marketplace add
subhash1208/legion-marketplace#main`, then `claude plugin install solis-full@legion`. That adds the Solis plugin and its three helper plugins (ponytail, property-based-testing, mutation-testing).
To add Solis alone, install `solis@legion` instead: Solis and its guards work without the helpers, and Solis tells you once which ones are missing.
If you later remove `solis-full` but want to keep Solis, do not run `claude plugin prune`, even if Claude Code suggests it: it would remove Solis and its guards too. The same can happen if you moved from the old `legion` plugin. To prevent it, run `claude plugin install solis@legion` once, or `solis-full@legion` if you had `legion-full`: Claude Code then keeps it, because you installed it yourself.
To turn Solis off when you installed `solis-full`, disable `solis-full` first.
What works: Solis's skills, rules, guards, helper agents, and the `solis` command inside Claude. What needs the
installer: Solis's safety rules in Claude's settings, a security mode, the `solis` command in your own terminal, and
the memory and thinking tools. The one command above sets up everything. Without Python 3.9 or newer, Solis blocks
actions until you run the installer or turn it off with `claude plugin disable solis`.

## What each step does
1. **Check your computer.** Looks for Git, Python 3.9 or newer, Claude Code and (optionally) Node. It installs nothing. It lists the versions Solis uses, and any other Python or Node versions it finds.
2. **Plugins.** A plugin is an add-on for Claude Code. This adds Solis and its helpers:
   `solis@legion`, `context7@claude-plugins-official`, `security-guidance@claude-plugins-official`,
   `ponytail@legion`, `property-based-testing@legion` and `mutation-testing@legion`.
3. **Memory and thinking tools (optional, needs Node 24 or newer).** Skipped with a plain note when Node is missing. Adds two small helper programs Claude can call (called MCP servers):
   `memory` gives Claude a memory between chats, and `sequential-thinking` helps it break complex tasks into steps.
4. **Safety rules.** Adds rules to your Claude settings that stop Claude from reading your secrets, wiping folders,
   force-pushing, running downloaded scripts blindly, or loosening its own permissions. Solis's safety checks also get their
   own fixed Python. It also turns off Claude Code's fork mode (the `CLAUDE_CODE_FORK_SUBAGENT` setting in `env` becomes `0`),
   so helpers now finish before Claude carries on.
5. **Security mode.** You choose how much Claude does without asking (see below).
6. **The `solis` command.** Copies Solis's code to `~/.solis/app`, adds the `solis` command to `~/.local/bin`
   (`solis.cmd` too on Windows), and sets up Solis's agents with the right model for each job. If that folder is
   not on your PATH, the installer tells you how to add it, so you can type `solis` in your own terminal. Claude does not
   need that folder on its PATH: Solis sets up the command for Claude at the start of each session.

When it finishes it says: *Next: open a new terminal window, type claude and press Enter. Sign in if it asks, then say hi.*

You can then delete the folder you downloaded. Solis runs from its own copy in `~/.solis/app`, and `solis update` gets new versions from GitHub.

## Why the community plugins are pinned
Plugins written by other people are locked to a version the Solis team has reviewed, so a later change by a stranger
cannot reach your machine without a review. Details: `docs/pinned-plugins.md`.

## Why mise
mise is one small tool that installs Node 26 and Python 3.14 for you, without administrator rights. The installer runs
`mise use -g node@26 python@3.14`, which sets them as mise's global defaults. It skips this when mise already gives Node 26 and Python 3.14. Your own Python and Node installs are kept.
Projects that set their own versions with mise (for example in a `.mise.toml` file) keep using those.

Solis's safety checks (its hooks) run in a plain shell that does not read your personal startup files, so they need
to find Python by themselves. The installer therefore puts mise's "shims" folder on your PATH. The PATH is the list of
folders your computer searches when you type a program name; a shim is a tiny stand-in that points to the right
version. On macOS, Linux and WSL2 the installer adds the shims folder to the front of your PATH in your shell profile,
so new terminals use the mise versions by default. On Windows it adds the folder to your user Path. If your Path has the
Microsoft Store's `WindowsApps` folder, its `python` is not a real Python, and no later entry of your Path holds a
Python or Node, the folder goes just before that entry, so `python` finds mise's Python first.
Otherwise it goes at the end, so a Python or Node already on your Path still runs first for `python` and `node`.

Solis's hooks run on the Python the installer finds first through mise and saves in `~/.solis/python`, so they use
that known Python and not whichever one is first on your PATH. The checks need Python 3.9 or newer; 3.14 is the
recommended version.

## Running it again
Safe any time. A second run checks each step, reports `Checked.` for the first step and `Already done, nothing changed.` for the rest, and changes nothing. If a step
had a problem, fix what it says and run it again; only the missing pieces are added. Anything you already set up
yourself (a plugin or a server with the same name) is left as it is.

## Updating
To get a newer Solis, ask Claude to update Solis (it asks you every time), or run `solis update`
in your own terminal. Either way, it updates the plugin, then runs
the installer from the updated copy. When Claude runs it, the installer asks
nothing and adds no optional extras. It may still install newer versions of tools Solis needs, such as Python or Node.
Claude can only do this with the full setup, a saved security mode and Solis's released version; otherwise it tells you
to use your terminal. Updating a cloud session works differently: see [cloud.md](cloud.md#update-solis-in-the-cloud).
Working from your phone? See [away.md](away.md). Coming from Legion 0.8 or older? See [Coming from Legion 0.8 or older](#coming-from-legion-08-or-older).

The plugin update alone leaves the `solis` command on the old copy, because the installer is what refreshes
it in `~/.solis/app`. If Solis is already up to date it says so and stops; `solis update --force` runs the installer anyway.
Plugin-only installs have no `solis` command: update them with `claude plugin marketplace update legion`, then `claude plugin update solis@legion`.
The installer asks whether Claude Code should keep Solis updated automatically (or pass `--auto-update`).
Either way, Solis checks once a day and tells you when a newer version is out; set `SOLIS_NO_UPDATE_CHECK=1` to turn
that check off.

**The addresses changed in 0.9.1.** Solis's code is at `subhash1208/legion-solis` now, and its marketplace, the list Claude Code
installs from, at `subhash1208/legion-marketplace`. The first address, `subhash1208/legion`, keeps working. `solis update` moves the
marketplace to its new address and keeps your plugins and your choice about automatic updates. If that fails, for example
because GitHub did not answer, the old address stays in use and the next `solis update` tries again. Never remove the `legion`
marketplace to do this by hand: that also removes Solis and its helpers.
A fork, another branch or a folder of yours stays as it is. But if you installed with `--marketplace-source subhash1208/legion#main`,
that counts as the first address, so the next `solis update` moves it too.
Added only the plugin, without the installer? You stay on the first address and get updates from there. You do not need to do anything.

## Coming from Legion 0.8 or older
Solis is Legion under its new name. How you move depends on how you installed it:

- **From 0.8.1:** run `legion update` in your own terminal once. Asking Claude to update Legion also works.
- **From an older version:** `legion update` cannot finish the move, so run the installer from a fresh copy: get the code as in the
  [README](../README.md#install), then run the installer from that folder.
- **Only the plugin, without the installer:** run these in this order, so the safety checks are never off:

  ```
  claude plugin marketplace update legion
  claude plugin install solis@legion
  claude plugin list
  ```

  The list must show `solis@legion` as enabled. The old `legion` entry may still show as disabled once; it is gone the next time. If you had `legion-full`, use `solis-full` in line two.
  Your settings stay in `~/.legion`, and Solis keeps using them there.
- **Added on claude.ai (project threads):** open Customize, then Plugins, and add `solis` **first**. Until you do, project threads can be
  without safety checks. Then remove `legion` there. If you already added the marketplace there, turn on **Sync automatically** for it (see [cloud.md](cloud.md)); without it, press **Check for updates** after a release. Start a new chat to get a new version.

What moves with the installer or `legion update`:

- **Settings:** your settings are copied from `~/.legion` to `~/.solis`. The old folder is kept. If the copy fails, Solis keeps using `~/.legion` and says why; run the installer again to retry.
- **Terminal command:** `solis` is the command now. `legion` still works.
- **Helpers:** the helper agents (`legion-*.md` in your Claude agents folder) are replaced by `solis-*.md`, and the memory and thinking helper tools are set up again for the new folder. Your own agent files are not touched.
- **Project folders:** when you open a project in Claude Code, its `.legion` folder is renamed to `.solis`, and its generated `legion-*` skills become `solis-*`. This waits while a run in that project is unfinished, or while git is in the middle of a merge, rebase, cherry-pick, revert or bisect. It also waits when the rename would show git files that you told it to ignore. Git shows the rename as renamed files; nothing is committed.

After the update:

- Chats that are already open keep the old version, and its checks do not protect the new `~/.solis` folder. Type `/reload-plugins` in them,
  or close them and start a new chat. On your phone, start a new chat.
- The old plugin named `legion` disappears from your plugin list. `solis` replaces it. It may show as disabled once.
- If an old copy of the `legion` plugin is still on through your claude.ai account, questions can come twice. Remove it on claude.ai: Customize, then Plugins.
- Answers you saved for `legion ...` commands match by their text, so Solis may ask once more for the same kind of `solis ...` command.
- If others work on the same project, they should update Solis before its `.legion` folder is renamed.

## Optional extras
Add them with `--with`, for example `--with superpowers,pstack` (Windows: `-With superpowers,pstack`). The extras are
`superpowers@claude-plugins-official` and `pstack@legion`. In a terminal the installer also offers them as yes/no questions.

**Optional tip: Claude in Chrome.** With Anthropic's "Claude in Chrome" extension and `claude --chrome`, Claude can also work in a browser window you can watch. It is optional, needs a paid Claude plan, does not work inside WSL, and it uses the browser you are signed in to, so approve sites with care. Solis never installs it or switches it on. Details: https://code.claude.com/docs/en/chrome

## The three security modes
You pick one in the terminal. Nothing is chosen for you; with no terminal the choice is left open and the installer
tells you to run it again.
- **Automatic:** Claude does most things on its own and only asks for the risky ones. Fastest, less control.
- **Manual:** Claude asks before most things. Slowest, most control.
- **Sandboxed:** Claude's commands run in a locked box that cannot reach the rest of your files or the internet freely;
  safe ones run on their own, the rest ask. Not offered on plain Windows, because the locked box does not run there.
  Install WSL2 and run Solis inside it to get this mode.

Your choice is saved in `~/.solis/security.json` (or the folder named by `SOLIS_HOME`). Security can be loosened only
by a command you run yourself in your own terminal, never by Claude and never from chat: `solis security <mode>`.
It asks you to type `yes`. Claude can make security stricter for you, but never looser.
The answers you saved to Solis's asks (the "always allow" rules) are listed by `solis security rules`, and cleared by `solis security forget` (this project) or `solis security forget --all`. To clear one, run `solis security forget <number or rule>`, with the number from `solis security rules`.

## First session
Open Claude Code and say hi. Solis notices it is not set up yet and offers `/solis:start`, a short chat, one question
at a time:
1. What to call the agent, your name, and how it should address you.
2. Whether you have Claude Pro or Max. Claude Code can't see your plan, and Solis uses it to pick which models do
   which job.
3. A quick machine check. On a computer with 8 GB of memory or less, or a spinning disk, it suggests lite mode: fewer
   agents at once, and heavy work offered to a cloud session.
4. Your security mode (loosening it is done by you, in your terminal).
5. A first project folder.

Solis also sets the approval rule without asking: it saves `approvals=needed`, so it stops only where it truly needs
you, and always before spending money, deploying, or anything that can't be undone.

When the memory helper is installed (it needs Node 24 or newer), every answer is also saved to Solis's memory. Change any answer later with `/solis:settings`, or from your terminal:

| Command | What it does |
|---|---|
| `solis` | Shows your answers and the main commands |
| `solis profile` | Shows your answers |
| `solis profile set plan=max` | Changes one answer (`agent_name`, `user_name`, `address`, `plan`, `approvals`, `lite`, `watch`, `project`) |
| `solis machine` | Checks memory and disk; `--save` stores the lite-mode suggestion |
| `solis projects` | Lists the folders where Solis has been used and what it left there. Read-only. |
| `solis security` | Shows the security mode; `solis security <mode>` changes it |
| `solis apply` | Updates Solis's agents and main model after a plan change |
| `solis update` | Updates Solis: the plugin, then the installer. Ask Claude, or run it in your own terminal. See [Updating](#updating). |
| `solis cloud` | Prints the setup script for Claude Code cloud environments |
| `solis browser check PAGE` | Checks a local page in a hidden Chrome or Edge on this computer (content, console errors, cut-off buttons at 360 px). `--steps FILE` runs a steps file (its actions are listed by `solis browser check --help`), `--watch` shows the window, `--hidden` forces no window. `solis browser open PAGE` opens it in your own browser. `solis browser --help` lists the rest |
| `solis run` | Drives a lifecycle run from your terminal (`start`, `status`, `pause`, ...). `solis run --help` lists them |
| `solis uninstall` | Removes what Solis installed, asking about each part. `--all` removes every part without asking about each one, but still asks about the tools and waits for a typed yes; `--dry-run` only shows. Run it in your own terminal. See [Uninstalling](#uninstalling). |
| `solis --version` | Shows which Solis version you have |

Solis writes its agents as `~/.claude/agents/solis-*.md`. It never touches an agent file of yours, and it only sets
the main model if you have not picked one yourself. The plugin also lists its agents as `solis:<role>`, so they work before those copies exist.

## Your first run
In a project folder, open Claude Code and say `/solis:run fix the typo in the README`. Solis picks a work type (here
`bugfix`), tells you in one sentence, and starts. Each stage prints one plain line as it finishes; the files it writes
are under `.solis/` in your project. You do not need to answer anything unless it asks.
If the code changed since Solis last wrote its notes, the next run checks them against the code first. Which notes were written against which code is recorded in `.solis/documents.json`, and the code fingerprints are in `.solis/code-versions/`.

- Where it is: `solis run status`.
- It stops for a question, or before it spends money, deploys or does something that cannot be undone. Answer in your
  own words; Solis records your yes with `solis run approve`, and only your typed words count.
- Usage limit: the run pauses by itself. Open Claude Code later and say continue.
- To stop: tell Claude to stop or pause; it runs `solis run pause` and ends the turn. A new Claude Code session also starts a running run paused. Say continue to go on (`solis run next`).
- Want a pause after every stage? `solis profile set approvals=strict`.
- Stuck: say continue, and Solis runs `solis run continue` to try again. To start over instead: `solis run start --work-type NAME --request "TEXT" --replace` moves the old run aside.

## Setting up a project
In a project that is not set up yet, every run asks first whether to set it up: yes studies the project and writes its
skills, then does your request; no counts for that run only, and the next run asks again. Once set up, runs do not ask. For a new project, Solis asks for the idea only when your request does not say it.
You can also run `/solis:setup-project` in a project folder at any time. The steps and the question are in the
[README](../README.md#setting-up-a-project).

## What the installer never does
- It never asks for, reads or prints a password, key or token.
- It never pipes a download straight into a shell: downloads are saved to a file first, then run.
- It never weakens your security: it only adds safety rules, never removes yours, and keeps one backup of your settings
  (`settings.json.solis-backup`, or `settings.json.legion-backup` if Legion 0.8 or older made it) before the first change.

## Uninstalling
Run `solis uninstall` in your own terminal, not inside Claude Code, and close every Claude Code window first.

It lists the parts Solis installed and asks about each one. `solis uninstall --all` removes every part without asking
about each one. `solis uninstall --dry-run` shows the list and changes nothing. A normal run then asks whether to keep the tools the
setup installed (Git, mise, Node, Python, Claude Code) or remove them too. Only `remove` removes them; anything else keeps
them, and Solis shows the commands to remove them later. Before the final question it lists what will be removed and what
stays. To go ahead, type `yes`; anything else changes nothing. `--all` asks this too.

Project skills: the `solis-*` (and, from Legion 0.8 or older, `legion-*`) skill folders Solis wrote in each project's `.claude/skills` are removed as their own
part, even if you edited or committed them. Answer no when asked about them to keep them, or copy them somewhere else
first; `--all` removes them without asking.

What stays: the `.solis` folder (or `.legion` from Legion 0.8 or older) in each of your projects (your run files), and anything you had before Solis, or
anything Solis cannot tell it installed. The folders Solis added to your PATH (the Windows user Path, or the lines in your shell
profile) stay while Claude Code, Node, Python or other programs still use them; Solis says which ones it left and why.

If Solis's folder holds a memory file, uninstall copies it to `solis-memory-backup.jsonl` in the folder above Solis's
folder before it deletes anything, and says where it went.

Plugin only (you added just the plugin, so there is no `solis` command): clone Solis and run the uninstaller from the
clone. Use `python3` on macOS and Linux.

```
git clone --depth 1 --branch main https://github.com/subhash1208/legion-solis
cd legion-solis
python -m installer.solis_cli uninstall
```

## Undo
The command above does these steps for you. If you want to do them by hand, or Solis's record is missing, this is
what Solis changes. These steps do not remove Git, mise, Node, Python or Claude Code; `solis uninstall` offers to, or remove them with
the tool you installed them with. Each step below is independent.

- **Turn Solis off:** `claude plugin disable solis`. To remove a plugin completely, run `claude plugin uninstall`
  with its id from [What each step does](#what-each-step-does), for example `claude plugin uninstall solis@legion`.
- **Marketplaces:** `claude plugin marketplace remove legion`. The installer also adds `claude-plugins-official` when
  you do not have it; remove that one only if you do not use the other plugins from it.
- **Memory and thinking helpers:** `claude mcp remove memory --scope user` and
  `claude mcp remove sequential-thinking --scope user`.
- **Safety rules, main model, security mode and automatic updates:** all are written to `settings.json` in your Claude folder
  (`~/.claude`, or the folder named by `CLAUDE_CONFIG_DIR`). Before the first change the installer copies the file to
  `settings.json.solis-backup` in the same folder (an install from Legion 0.8 or older may have made `settings.json.legion-backup` instead, and that copy counts too). Copying the backup back over `settings.json` restores the file as
  it was before Solis, but it also drops any change you made to that file after the install. To undo only the helper
  setting, delete `CLAUDE_CODE_FORK_SUBAGENT` from the `env` object in that file (Claude then runs helpers in the background again).
- **Solis's folder:** delete `~/.solis` (or the folder named by `SOLIS_HOME`), and `~/.legion` if Legion 0.8 or older left it. It holds Solis's code copy
  (`app`), the helper programs (`mcp`), your saved answers (`profile.json`), the security mode record
  (`security.json`), the record of agent and model settings (`applied.json`), the record of what the installer added
  (`installed.json`), the folders where Solis has been used (`projects.json`), the daily update check
  (`update-check.json`), the helper plugins it told you are missing (`companions.json`), the saved "always allow" rules (`approvals-asks.json`), the questions waiting for your answer
  (`asks`), the last prompts you typed (`user-words`), the pinned Python (`python`) and the memory file
  (`memory.jsonl`). Deleting it also deletes that memory, so copy it first if you want to keep it.
- **The `solis` command:** delete `solis` in `~/.local/bin` (and `solis.cmd` there on Windows), or in the folder
  named by `SOLIS_BIN`. The same goes for `legion` (and `legion.cmd`) from Legion 0.8 or older, or in `LEGION_BIN`.
- **Agents:** delete the `solis-*.md` files in `~/.claude/agents/` that Solis wrote. Each one has a line starting
  with `<!-- solis-routed`. From Legion 0.8 or older, the same goes for `legion-*.md` files with a line starting
  with `<!-- legion-routed`. Solis never touches an agent file of yours.
- **Shell profile (macOS, Linux, WSL2):** the installer adds one block to one file: `~/.zprofile` for zsh,
  `~/.bash_profile` or `~/.profile` for bash, and `~/.profile` for other shells. Delete the lines from
  `# solis: mise shims` down to `# solis: end mise shims`. A block from Legion 0.8 or older runs from
  `# legion: mise shims` to `# legion: end mise shims`.
- **Windows user Path:** remove `%LOCALAPPDATA%\mise\shims` from your user Path (Environment Variables in System
  settings). The installer may also have added `%USERPROFILE%\.local\bin`; keep that one if `claude` still needs it.
- **mise defaults:** `mise unuse -g node python` removes the global Node and Python versions the installer set.

## Later
For Python projects Solis will suggest `uv` during project setup. The installer does not install it.
