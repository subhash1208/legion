# Changelog

## 0.13.0

- **Solis checks its notes against the code before every run.** If the code changed since Solis last wrote about it, by you or by an earlier run, it opens the changed files first and updates only the notes the change touches. It tells you in one line.
- **It asks when the code seems to break something you asked for.** Solis says what you asked for and what the code does now, and asks which is right before any other work starts. It never changes your requirement on its own.
- When Solis cannot tell whether a note is current, it treats it as unknown and checks it. That includes notes from older versions and plans from a run you dropped halfway.
- A request right after a build also starts with this check, because that build changed the code. In our test it took about 17 seconds on a small app.
- Files that look like keys or passwords are never opened for this check, and nothing runs in the background.
- Solis keeps the records for this in your project, in `.solis/documents.json` and `.solis/code-versions/`. They hold file names and fingerprints, not your code.

## 0.12.0

- **Solis always asks about project setup first.** When a project isn't set up yet, every Solis run asks one short question before work starts, in empty folders and for small fixes too. Setup gives Solis best-practice rules for the tools the project uses, so the code follows them.
- A yes sets the project up and then goes straight on to what you asked. A no starts your request at once and counts for that run only, so the next one asks again. Once a project is set up, Solis doesn't ask.
- A no you gave in an earlier version is no longer remembered.
- In a new project, setup no longer asks what you want to build when your request already says it.
- Setup adds time: in our one test build, about 3.5 minutes to a small app that took 17 minutes without it.
- For scripts: `solis run start` stops in a project that isn't set up, unless you add `--without-setup`. The `solis setup decline` command is gone.

## 0.11.0

- **Small apps are built faster.** In our tests the same small app took 17 to 20 minutes instead of 25 to 37, with a little over half the usage. Solis gives its builder a list of common mistakes first, tests and reviews side by side, and sends only real problems back.
- **Solis tries your app in a real browser before handing it over.** It uses the Chrome or Edge you already have and installs nothing. Your own tabs, logins and history are never touched, and the page being tested cannot reach the internet.
- **You choose whether to watch.** `/solis:start` asks once: a window you can watch, or a hidden browser. Change it any time with `/solis:settings`. Solis always says which one it is using.
- When a finished app is a page on your computer, Solis asks whether to open it for you.
- **Fewer needless safety questions.** Going into a project folder and reading files there, listing `.json` files, everyday PowerShell with variables and searching for ordinary text no longer stop Solis. Commands that could change settings, deploy, delete or install are still checked.
- Two gaps in the safety checks are closed: a hidden change to a looser security mode (`solis $X automatic`), and a key file named inside a list (`cat {a,server.key}`).
- Solis counts its own review rounds and retries, and asks you before it tries the same work a fourth time.
- New commands: `solis browser check` and `solis browser open`. `solis run skip` takes several stages at once.
- Setup and the install guide mention Anthropic's Claude in Chrome extension as an optional extra. Solis never installs it or turns it on.
- Text files in the Solis repository use LF line endings on every system, and a check makes sure the public plugin list names the right version.

## 0.10.0

- On a Mac without Homebrew, the installer asks first, then installs Homebrew with Homebrew's own installer. It explains what happens, including the Mac password and Apple's command line tools. A no installs nothing and shows the command to run yourself.
- On an Intel Mac, the installer stops before it installs anything and says what to do instead. Homebrew's installer no longer works on Intel Macs. An Intel Mac that already has Homebrew keeps working as before. In Intel mode (Rosetta) on Apple Silicon, the installer stops and says how to turn Rosetta off for Terminal.
- On Mac and Linux, Claude Code's own installer now really runs. Before, its download failed and Solis used npm.
- In fish, the installer prints the one command to run, because fish does not read the lines Solis adds to a profile.
- Run with `sudo` from a normal account, the installer stops at once and asks you to run it again without sudo: Solis asks for your password itself when it needs it.
- On Mac and Linux, uninstall and loosening security now ask their questions. Before, they always stopped with nothing changed.
- Works on a bare Debian, with no Git, curl, Node or Python: the installer refreshes apt's package list and installs curl and libatomic when they are missing. Ubuntu gets the same steps.
- Uninstall never removes Homebrew. If the installer put it there, uninstall says it was left and links to Homebrew's uninstall help.

## 0.9.4

- The plugin now brings its helper agents itself, instead of only writing them as files after a chat starts. Before, a cloud project thread with only the claude.ai copy of Solis could say "Agent type 'solis-researcher' not found".
- The cloud guide says to choose the environment in the project's settings. Without that, the setup script does not run in project threads.
- Safety checks no longer ask about `stat`, a command that only reads file details. Before, a cloud thread asked about a plain listing.

## 0.9.3

- Uninstall keeps any folder on your PATH that Claude Code, Node, Python or other programs still use, so `claude`, `node` and `python` keep working. It says which folders it left and why.
- Uninstall asks "Keep them, or remove them too?" for the tools, and lists what will be removed before the final yes.
- On a new Windows install, typing `python` runs Python instead of pointing you to the Microsoft Store. A Python or Node you already have still comes first.
- After a Windows install, the next terminal you open finds the new programs, such as `claude`. Before, you could have to sign out of Windows first.
- The installer says which programs are missing and what installing them means (winget terms, Windows's permission question) before it asks.
- If Git or mise does not get installed, for example because you said no, the installer names it, links to its page and says what to do.
- Clearer installer messages: plain words for the safety rules, what each optional extra adds, and what to do when it finishes.

## 0.9.2

- The old plugin names `legion` and `legion-full` are gone from the plugin list. It shows `solis`, `solis-full` and the helper plugins.
- An install that still has the old `legion` or `legion-full` plugin is moved to `solis` or `solis-full` by Claude Code itself at its next update.
- **Solis on claude.ai:** if you still have the `legion` plugin there, make sure `solis` is added, then remove `legion`; otherwise an old copy can come back on your computer.
- Uninstall no longer reports a problem when Claude Code has already removed the old plugin.

## 0.9.1

- Solis has new addresses on GitHub: `subhash1208/legion-solis` for its code and `subhash1208/legion-marketplace` for the list Claude Code installs from. The first address, `subhash1208/legion`, keeps working.
- `solis update` moves your marketplace to the new address by itself. Your plugins and your choice about automatic updates stay. If the move fails, Solis says why, the old address stays in use, and the next `solis update` tries again.
- The installer repairs an install whose marketplace is missing or ignored because its saved address does not match. Until then Claude Code does not load Solis or its safety checks. If you chose a fork or another branch yourself, the installer keeps that and says what you can do.
- Turning on automatic updates always saves the address your install really uses.
- An install that followed GitHub's default branch is put on the released version the same way. You no longer need to uninstall for that.
- **Solis on claude.ai:** for a new setup, add the marketplace `subhash1208/legion-marketplace`.

## 0.9.0

- Legion is now Legion Solis, "Solis" for short: `/solis:start` and the other chat commands, the `solis` terminal command, and helper agents named `solis-...`. The old `legion` terminal command still works.
- Updating from 0.8.1 moves you over. Your settings are copied from `~/.legion` to `~/.solis`, and the old folder is kept. From an older version, run the installer from a fresh copy.
- **Only the plugin, or Legion added on claude.ai?** Follow "Coming from Legion 0.8 or older" in `docs/install.md`. On claude.ai add `solis` first: until then, project threads can be without safety checks.
- A project's `.legion` folder is renamed to `.solis` when you open it, unless a run is unfinished, git is in the middle of a merge, or ignored files would become visible to git. Nothing is committed. Everyone on the same project should update first.
- Safety checks protect the old and the new folder and command. A chat still open on 0.8.1 does not protect the new folder until you type `/reload-plugins`.
- Uninstall removes what either name installed, and saves what Claude remembers from both folders.
- A yes that you take back no longer counts: in the same message ("Yes, publish it. Wait, not yet."), or in a later one that starts with a word such as "Wait", "No" or "Don't".
- "Run once" counts only for the reason you were shown. When a second check has a concern too, it asks "Another check also asks", and that question lists everything your yes covers.
- Solis now asks before text that comes out of git is run as commands, such as `git log | sh`.
- Fewer false alarms: searches with quotes in them, writing a text file that only mentions an install or a settings folder, and search patterns next to `2>&1`.
- After an update, Solis also says what to do on a phone: start a new chat.
- Solis says once when an old copy named `legion` is still on through your claude.ai account.

## 0.8.1

- When a typed `yes` does not count, Legion says why, for example that it was typed in another chat.
- Claude is told to show Legion's whole question every time, not only its new code.
- When a tool wants to run code, Legion's question shows the code, and "Run once" fits only that code.
- Fewer false alarms: text about Legion in a pull request, release or commit message, and `legion security` followed by an exit-code check.
- Legion's own terminal command is protected in more spellings, such as after `cd` into its folder.
- `legion update` can follow Legion if its plugin name or GitHub address changes later.

## 0.8.0

- A typed `yes` plus the code works in project threads again, after Claude Code changed how it records replies.
- You can ask Claude to update Legion. It asks you every time. The first update to 0.8.0 still needs your own terminal.
- A saved "Always allow" rule can no longer approve other commands inside a shell loop or `if`, or after a single `&`.
- Fewer false alarms for commands that only read and search.
- Legion asks about a very long or deeply nested command instead of running out of time to check it.
- Messages about loosening security and uninstall now say how to reach your terminal from away.
- New page on working away from your computer: `docs/away.md`.

## 0.7.2

- A plain "yes" now counts when Claude attaches a note, such as the time, to your message.
- A yes can name a version, such as "Yes, publish v0.7.2".
- Text inside an attached note never counts as your approval.

## 0.7.1

- Legion's safety check no longer stops a command that makes a temporary folder with `mktemp` and then moves into it, such as `d=$(mktemp -d) && cd "$d"`.

## 0.7.0

- New `legion-full` plugin: one install adds Legion and its three helper plugins (ponytail, property-based-testing, mutation-testing).
- Legion and its guards now load even when a helper plugin is missing. Before, a missing helper switched Legion off.
- Legion tells you once when a helper plugin is missing, and how to add it. This does not work yet for a copy added on claude.ai.
- The installer leaves a helper plugin you already have from another marketplace alone, instead of adding a second copy.

## 0.6.2

- Legion's agents now use the sequential-thinking tool only to break complex tasks into steps, and skip it for simple ones.
- The docs name the plugins to add on claude.ai, and tell contributors to pick `develop` as the base branch.

## 0.6.1

- The docs match the code in a few more places, including how long a yes lasts and what the run guard blocks.
- Unused settings are removed from the work types.
- Legion now uses its memory helper only when memory tools exist.
- Only this repository's own `develop` branch can open a release pull request into `main`.

## 0.6.0

- The secrets guard now lets you read and write example files such as `.env.example`, and catches secret files named through brace patterns.
- Installing only the plugin no longer sets the main model before your plan is known.
- `legion uninstall` backs up your memory file first, and keeps your own deny rules.
- An upload the guard catches now asks you instead of blocking. A saved "Always allow" rule for `curl` also approves these uploads. Live keys and a piped `.env` still block.
- Fewer false alarms from the safety guard.
- The installer keeps file permissions and does not follow project links.
- The memory reminder stays quiet when there is no memory server.
- "Always allow" is no longer lost when the same step repeats.
- The docs now match the code. The issue form and the code of conduct are updated too.

## 0.5.0

- claude.ai now accepts the Legion plugin. If you added only the plugin, Claude can still run Legion's `legion` command, so `/legion:start` keeps working.
- If you added only the plugin, Legion tells you at the start of each chat until setup is done: the full setup adds safety rules, a security mode and the `legion` command in your own terminal, and how to run it. In a cloud session Legion no longer suggests `/legion:start`, because its answers would not be kept; the cloud guide explains the setup.
- The installer says when the `legion` folder is not on your PATH, and how to add it so you can type `legion` in your own terminal. Claude does not need that folder on its PATH.
- In a chat without the question box (for example a Claude project thread), Legion asks in the chat, and you answer `yes` plus the check's code (for example `yes 5c5d`) to run that one call. The yes lasts two minutes for that same command, like Run once. A chat yes never saves a rule.
- Fixed: a Python path with an apostrophe in it broke the `legion` command.
- Reports from background agents and messages relayed from other sessions are no longer recorded as the user's words for an approval.
- Claude's file tools are blocked from writing Claude Code's chat records (`.jsonl` files under `projects`). A shell command asks first only when it names a `.jsonl` record in Claude's projects folder, or names one while running from Claude's folder, and does more than read.
- The cloud guide now says what was tested on 2026-12-22: a cloud session needs only the setup script, and a project thread also needs Legion added on claude.ai.

## 0.4.0

- New: `legion cloud` prints a setup script for Claude Code cloud environments with your setup answers in it, so cloud sessions no longer ask them again. Its safety mode is automatic by default; `legion cloud --security manual` prints manual instead.
- New: the installer takes `--profile name=value`.
- The cloud guide is updated: the setup script has now been tested in a real cloud session, and the cloud setup script now uses automatic mode.
- When Claude runs Legion's installer, it no longer picks a looser safety mode: Legion asks you first, and the installer sets manual instead of automatic or sandboxed when Claude Code started it. Loosening security is meant to be done by you, in your own terminal.
- Legion's roles now use Claude Opus 5.6 and Claude Sonnet 5.6 instead of the 5.5 models. Haiku 5.5 and each role's effort level stay the same.
- These models need Claude Code 2.1.354 or newer. Run `claude update` if yours is older.
- When Legion changes the main model, it now also removes the effort setting it had saved for the old one.

## 0.3.6

- `legion update` now explains how to reinstall Legion when its marketplace was removed from Claude Code, instead of a failed update message.
- Text from Claude Code no longer shows garbled symbols on Windows.

## 0.3.5

- Installs and updates now follow the main branch by name, so they stay on released versions when GitHub's default branch changes.
- An existing install that follows GitHub's default branch gets a one-line note on how to move it to main.
- CONTRIBUTING now says to open pull requests against the develop branch.

## 0.3.4

- New: `python tools/bump_version.py patch` or `feature` raises the plugin version and adds its CHANGELOG section.
- New: a PR into main fails unless its plugin version is higher than main's and its CHANGELOG has a section for it.
- The installer scripts are checked in CI: shellcheck for install.sh and hooks/run.sh, PSScriptAnalyzer for install.ps1. The checks report warnings and errors.
- A small fix in install.ps1's test switch.
- Dependabot opens weekly PRs to keep the GitHub actions used by CI up to date.

## 0.3.3

- The safety check no longer asks about `sed` when it only prints lines (such as `sed -n 1,60p file`), and treats `sed -i` or a script file as a write.
- The safety check asks, instead of blocking, when a command only names LEGION_HOME as a search pattern. A variable that points into Legion's folder is still blocked.
- New: `legion security forget <number or rule>` clears one saved rule. The numbers come from `legion security rules`.

## 0.3.2

- The safety check no longer blocks quoted search patterns such as ".*", or searches whose pattern holds a | inside quotes.
- The safety check no longer blocks read-only commands that use a plain variable such as $HOME.
- `legion uninstall` now says how to remove a part it leaves alone.

## 0.3.1

- The safety check no longer blocks harmless commands that only mention security in a file name.
- When it cannot read part of a security command, it asks you instead of blocking.

## 0.3.0

- New: `legion uninstall` removes what Legion installed, asking about each part (or `--all`). Your project run files stay, and anything you had before Legion is left alone.
- The installer now keeps a record of what it adds, so uninstall removes exactly that.

## 0.2.1

- The safety check no longer blocks a command just because a commit message or a pull request's title or description mentions a protected file. The text has to be one plain quoted string.

## 0.2.0

- New: `legion projects` lists every folder where Legion has been used and what it left there (run files, project skills, saved approvals). Legion notes a folder each time you open Claude there.
- `legion profile` shows how many folders Legion has been used in.
- One blank line before "Step 1 of 6" instead of two.

## 0.1.6

- Running the installer again no longer asks mise to set up Node and Python when they are already there, so it is faster and quieter.
- The part before step 1 has a "Getting ready" heading and ends with one "Checked." or "Done." line.
- The "open a NEW terminal" note on Windows only shows when the installer changed something.

## 0.1.5

- The installer's first step says "Checked." before the versions it found, instead of "Already done, nothing changed."
- `legion update` shows the moving "Working..." line while it updates the plugin.

## 0.1.4

- Typing `legion` on its own shows your answers and the main commands instead of an error.
- `legion profile` shows your name; `legion --version` shows which Legion you have.
- `legion update` says Legion is already up to date instead of rerunning the installer (`--force` runs it anyway), and reminds you that open chats keep the old version.
- After an automatic update, Legion simply says to run `legion update`.
- The README and install guide explain updating and that the downloaded folder can be deleted.
- While the installer waits on a slow step it shows a moving "Working..." line with a seconds counter and a tip.

## 0.1.3

- New `legion update` command: one command in your own terminal updates the plugin and reruns the installer from the updated copy.
- The daily update check and the auto-update note now say to run `legion update`.
- When the legion command is older than the plugin, Legion gives the full installer command to paste.
- The installer shows the helper-agent refresh on its own line.

## 0.1.2

- Legion checks once a day whether a newer version is out and tells you once. Turn it off with `LEGION_NO_UPDATE_CHECK=1`.
- The installer asks whether Claude Code should keep Legion updated automatically (`--auto-update` to say yes without the question).
- A chat still running an older Legion no longer puts its old agents back over newer ones.
- Helper agents that stop on an API error are retried once, and write files with the file tools instead of the shell.
- Clearer, simpler and safer rules for the implementer and tester agents.

## 0.1.1

- A run that got stuck says why, and goes on once the stage is finished.
- `legion run wait --helper` lets the conductor wait for a background helper without sleeping.
- The safety guard no longer blocks a harmless search with escaped quotes.
- Practices discovery needs the three support reviews before it can finish.
- The release checklist says the default branch is `main`, and that every release raises the plugin version.

## 0.1.0 (2026-12-05)

- Install Legion as a Claude Code plugin with one command.
- Onboarding walks you through what Legion does and what it needs before any work starts.
- Project setup creates the working folder, its settings and its first plan for you.
- The lifecycle runner moves work through each stage and stops for your approval where a decision is yours.
- Going live is a separate, explicit step that needs your yes.
- Released under the Apache License 2.0.
- Safety guards block risky commands and protect secrets and settings files.
- Trials run a real end-to-end check on four sample projects and produce a scored report.
