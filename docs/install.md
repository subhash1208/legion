# Installing Legion

This guide is for anyone, technical or not. Setup takes a few minutes and mostly runs itself.

## What you need
- A computer running Windows, macOS, Linux, or Windows with WSL2.
- A Claude subscription that includes Claude Code. The installer sets up Claude Code if it is missing.
- An internet connection.

You do not need administrator rights for the tools mise installs (more on mise below).

## Install in one command
Download or clone Legion, open a terminal in its folder, and run the line for your system.

- **Windows (PowerShell):** `powershell -ExecutionPolicy Bypass -File install.ps1`
- **macOS, Linux, WSL2:** `sh install.sh`

Add `--dry-run` (Windows: `-DryRun`) to see what would happen without changing anything.

If you already have Claude Code, there is a shorter route: run `claude plugin marketplace add subhash1208/legion`, then
`claude plugin install legion@legion`. That adds only the Legion plugin; the one command above sets up everything.

## What each step does
1. **Check your computer.** Looks for Git, Python, Node and Claude Code. It installs nothing.
2. **Plugins.** A plugin is an add-on for Claude Code. This adds Legion and its helpers:
   `legion@legion`, `context7@claude-plugins-official`, `security-guidance@claude-plugins-official`,
   `ponytail@legion`, `property-based-testing@legion` and `mutation-testing@legion`.
3. **Memory and thinking tools.** Adds two small helper programs Claude can call (called MCP servers):
   `memory` gives Claude a memory between chats, and `sequential-thinking` helps it think step by step.
4. **Safety floor.** Adds rules to your Claude settings that stop Claude from reading your secrets, wiping folders,
   force-pushing, running downloaded scripts blindly, or loosening its own permissions.
5. **Security mode.** You choose how much Claude does without asking (see below).

When it finishes it says: *Open Claude Code anywhere and say hi.*

## Why the community plugins are pinned
Plugins written by other people are locked to a version the Legion team has reviewed, so a later change by a stranger
cannot reach your machine without a review. Details: `docs/pinned-plugins.md`.

## Why mise
mise is one small tool that installs the right Node 24 and Python 3.13 for you, without administrator rights and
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
by a command you run yourself in your own terminal, never by Claude and never from chat. A `legion security` command for
that comes in a later release.

## What the installer never does
- It never asks for, reads or prints a password, key or token.
- It never pipes a download straight into a shell: downloads are saved to a file first, then run.
- It never weakens your security: it only adds safety rules, never removes yours, and keeps one backup of your settings
  (`settings.json.legion-backup`) before the first change.

## Later
For Python projects Legion will suggest `uv` during project setup. The installer does not install it.
