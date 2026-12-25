# Use Legion in the cloud

This page is for Claude Code on the web (the version that runs in your browser, on a computer Anthropic hosts for you).
That computer starts fresh each time, so Legion, which lives on your own computer, is not there. A short setup script
fixes that. Legion's repository is public, so the cloud computer can download it.

Tested in a real cloud session on 2026-12-22 with Legion 0.3.6: all six setup steps finished, and Legion's skills were there.

**Project threads (tested 2026-12-22):** an ordinary cloud session needs only the setup script below. A project thread needs the setup script and Legion added on claude.ai too: open Customize, then Plugins, add the marketplace `subhash1208/legion`, then add the `legion` plugin. Adding `ponytail`, `property-based-testing` and `mutation-testing` too is optional and makes Legion better. With only the script, the plugin and its guards are off in threads.

In a thread, Legion asks in the chat when it needs your OK. Reply `yes` plus the check's code (for example `yes 5c5d`) to run that one call. If Legion asks again, reply again with the new code.

- Type your reply in the thread itself, not in the project's main chat.
- If Claude shows only a code, ask it to post Legion's full check.

A typed `yes` in a project thread needs Legion 0.8.0 or newer. Claude Code changed how it records replies, and Legion 0.7.2 and older refuse them. See [Update Legion in the cloud](#update-legion-in-the-cloud). More on approving from your phone: [away.md](away.md).

## Get the script with `legion cloud`

Run this on your own computer, in a terminal or in Claude Code:

```
legion cloud
```

It prints the setup script with your setup answers already in it (your agent's name, your name, how Legion addresses you, your plan and your approval stops). Paste those lines into the "Setup script" box of your cloud environment (claude.ai/code, New, Environments).

The script picks **automatic** safety mode by default. To print it for manual mode instead, run `legion cloud --security manual`.

If some answers are missing, `legion cloud` says so. Run `/legion:start` on your computer first, then run `legion cloud` again.

## Or paste the script by hand

If you do not want your answers in the script, paste these lines into the "Setup script" box instead:

```
rm -rf /tmp/legion
git clone --depth 1 --branch main https://github.com/subhash1208/legion /tmp/legion
sh /tmp/legion/install.sh --cloud --security automatic
```

What each line does:

1. `rm -rf /tmp/legion` removes an old copy, if there is one, so the next line cannot fail on a folder that already exists.
2. `git clone --depth 1 --branch main ... /tmp/legion` downloads a copy of Legion into a temporary folder on the cloud computer.
   `--branch main` takes the released version, and `--depth 1` fetches only its newest copy, which is faster. Nothing is added to your project.
3. `sh /tmp/legion/install.sh --cloud --security automatic` runs Legion's installer in cloud mode. It asks you nothing and installs no
   programs, because the cloud computer already has Git, Python and Claude Code. It adds Legion and its helper plugins to Claude Code
   and sets up Legion's safety rules. The two optional helpers (memory and step-by-step thinking) are skipped, because
   they need a newer Node.js than the cloud has. Legion works without them.

To fill in your answers by hand, use this third line instead. Replace the words in capitals, and use `plan=max` on a Max plan. Leave the `--profile` parts out and Legion works with its defaults in cloud sessions:

```
sh /tmp/legion/install.sh --cloud --security automatic --profile agent_name="AGENT NAME" --profile user_name="YOUR NAME" --profile address="YOUR NAME" --profile plan=pro
```

Without `--security`, `install.sh --cloud` stays in manual mode, so an older script you already pasted does not change.

## Which sessions run the script

The script runs only in sessions started in that environment. On the new-session screen, choose Environments, then yours. "Auto" does not run it. Legion's commands appear after the session has started.

**Projects:** a project's threads use the environment set in that project's own settings, so choose the environment there. For Legion in those threads, see "Project threads" at the top of this page.

## When the script runs

The script runs at the start of a new session, before Claude Code starts. Claude Code keeps a copy of the prepared computer and reuses it for about two days, or until you change the script or the allowed network hosts.

If the install fails, the cloud session will not start, or it starts without Legion. To see why, open the setup log on the environment's page and look for a line starting with "Problem:".

## Update Legion in the cloud

`legion update` is not for the cloud. Claude Code reuses the prepared computer for about two days, so a new Legion version may not show up at once. To update now:

1. Change the setup script. Adding a first line such as `# Legion 0.8.0` is enough.
2. Save it.
3. Start a **new** session or thread.
4. Check the version: ask Claude to run `claude plugin list`.

For a project, open the project, then its settings icon, Environment, Edit, Setup script.

If you also added Legion on claude.ai, the copy from the setup script wins.

**Old setup scripts:** a script from before Legion 0.5.0 that calls `/tmp/legion/bin/legion` stops working. Paste the current script from this page instead.

## Changed an answer?

Run `legion cloud` again on your computer and paste the new script into the environment.

## Where your answers are

Your name and answers sit in the setup script, where anyone who can use the environment can read them. Never put secrets there.

## Safety mode

The script picks **automatic**: Claude does most things on its own, and Legion's safety rules still block dangerous commands. To have Claude ask before most actions, change the word to `manual` in the third line, or run `legion cloud --security manual`.

## Never paste secrets

Do not put passwords, tokens or keys in the environment variables box of the cloud environment. Legion does not need
any. Add a secret there only if a guide tells you exactly why and which one.

## Check that it worked

Start a new cloud session and type `/legion:settings`. If Legion shows your answers, it worked. If it says there is no
profile yet, the script had no answers in it. If the command is not found, open the setup log as described above.
