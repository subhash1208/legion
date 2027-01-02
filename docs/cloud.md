# Use Solis in the cloud

This page is for Claude Code on the web (the version that runs in your browser, on a computer Anthropic hosts for you).
That computer starts fresh each time, so Solis, which lives on your own computer, is not there. A short setup script
fixes that. Solis's repository is public, so the cloud computer can download it.

Tested in a real cloud session on 2026-12-22 with Legion 0.3.6: all six setup steps finished, and Solis's skills were there.

**Project threads (tested 2026-12-22, with the marketplace's first address, `subhash1208/legion`):** an ordinary cloud session needs only the setup script below. A project thread needs the setup script and Solis added on claude.ai too: open Customize, then Plugins, add the marketplace `subhash1208/legion-marketplace`, then add the `solis` plugin. Adding `ponytail`, `property-based-testing` and `mutation-testing` too is optional and makes Solis better. With only the script, the plugin and its guards are off in threads.

**Updates on claude.ai (seen 2026-12-30):** when you add the marketplace, turn on **Sync automatically** for it (it is offered for marketplaces added from GitHub). Without it, press **Check for updates** after a release. Start a new chat to get a new version. If you added the marketplace earlier, turn on the same setting there.

Choose the environment in the project's settings (Project settings, Environment, Cloud environment). With "Select a cloud environment" still showing, the setup script does not run, and threads use only the claude.ai copy of Solis, which can be an older version. Tested 2026-12-30.

**Did you add the `legion` plugin on claude.ai before?** Add the `solis` plugin there first, then remove the `legion` plugin, not the marketplace of the same name. `legion` is the old name and its last versions are empty, so until `solis` is added, project threads can be without safety checks.

In a thread, Solis asks in the chat when it needs your OK. Reply `yes` plus the check's code (for example `yes 5c5d`) to run that one call. If Solis asks again, reply again with the new code.

- Type your reply in the thread itself, not in the project's main chat.
- If Claude shows only a code, ask it to post Solis's full check.

A typed `yes` in a project thread needs Legion 0.8.0 or newer; every Solis version has it. Claude Code changed how it records replies, and Legion 0.7.2 and older refuse them. See [Update Solis in the cloud](#update-solis-in-the-cloud). More on approving from your phone: [away.md](away.md).

## Get the script with `solis cloud`

Run this on your own computer, in a terminal or in Claude Code:

```
solis cloud
```

It prints the setup script with your setup answers already in it (your agent's name, your name, how Solis addresses you, your plan and your approval stops). Paste those lines into the "Setup script" box of your cloud environment (claude.ai/code, New, Environments).

The script picks **automatic** safety mode by default. To print it for manual mode instead, run `solis cloud --security manual`.

If some answers are missing, `solis cloud` says so. Run `/solis:start` on your computer first, then run `solis cloud` again.

## Or paste the script by hand

If you do not want your answers in the script, paste these lines into the "Setup script" box instead:

```
rm -rf /tmp/legion
git clone --depth 1 --branch main https://github.com/subhash1208/legion-solis /tmp/legion
sh /tmp/legion/install.sh --cloud --security automatic
```

What each line does:

1. `rm -rf /tmp/legion` removes an old copy, if there is one, so the next line cannot fail on a folder that already exists.
2. `git clone --depth 1 --branch main ... /tmp/legion` downloads a copy of Solis into a temporary folder on the cloud computer.
   `--branch main` takes the released version, and `--depth 1` fetches only its newest copy, which is faster. Nothing is added to your project.
3. `sh /tmp/legion/install.sh --cloud --security automatic` runs Solis's installer in cloud mode. It asks you nothing and installs no
   programs, because the cloud computer already has Git, Python and Claude Code. It adds Solis and its helper plugins to Claude Code
   and sets up Solis's safety rules. The two optional helpers (memory and step-by-step thinking) are skipped, because
   they need a newer Node.js than the cloud has. Solis works without them.

To fill in your answers by hand, use this third line instead. Replace the words in capitals, and use `plan=max` on a Max plan. Leave the `--profile` parts out and Solis works with its defaults in cloud sessions:

```
sh /tmp/legion/install.sh --cloud --security automatic --profile agent_name="AGENT NAME" --profile user_name="YOUR NAME" --profile address="YOUR NAME" --profile plan=pro
```

Without `--security`, `install.sh --cloud` stays in manual mode, so an older script you already pasted does not change.

## Which sessions run the script

The script runs only in sessions started in that environment. On the new-session screen, choose Environments, then yours. "Auto" does not run it. Solis's commands appear after the session has started.

**Projects:** a project's threads use the environment set in that project's own settings, so choose the environment there: Project settings, Environment, Cloud environment. With "Select a cloud environment" still showing, the setup script does not run. For Solis in those threads, see "Project threads" at the top of this page.

## When the script runs

The script runs at the start of a new session, before Claude Code starts. Claude Code keeps a copy of the prepared computer and reuses it for about two days, or until you change the script or the allowed network hosts.

If the install fails, the cloud session will not start, or it starts without Solis. To see why, open the setup log on the environment's page and look for a line starting with "Problem:".

## Update Solis in the cloud

`solis update` is not for the cloud. Claude Code reuses the prepared computer for about two days, so a new Solis version may not show up at once. To update now:

1. Change the setup script. Adding a first line such as `# Solis 0.12.0` is enough.
2. Save it.
3. Start a **new** session or thread.
4. Check the version: ask Claude to run `claude plugin list`.

For a project, open the project, then its settings icon, Environment, Edit, Setup script.

If you also added Solis on claude.ai, the copy from the setup script wins. To update that claude.ai copy, see **Updates on claude.ai** near the top of this page.

**Old setup scripts:** a script from before Legion 0.5.0 that calls `/tmp/legion/bin/legion` stops working. Paste the current script from this page instead.

## Changed an answer?

Run `solis cloud` again on your computer and paste the new script into the environment.

## Where your answers are

Your name and answers sit in the setup script, where anyone who can use the environment can read them. Never put secrets there.

## Safety mode

The script picks **automatic**: Claude does most things on its own, and Solis's safety rules still block dangerous commands. To have Claude ask before most actions, change the word to `manual` in the third line, or run `solis cloud --security manual`.

## Never paste secrets

Do not put passwords, tokens or keys in the environment variables box of the cloud environment. Solis does not need
any. Add a secret there only if a guide tells you exactly why and which one.

## Check that it worked

Start a new cloud session and type `/solis:settings`. If Solis shows your answers, it worked. If it says there is no
profile yet, the script had no answers in it. If the command is not found, open the setup log as described above.
