# Use Legion in the cloud

This page is for Claude Code on the web (the version that runs in your browser, on a computer Anthropic hosts for you).
That computer starts fresh each time, so Legion, which lives on your own computer, is not there. A short setup script
fixes that.

**This works once Legion is public.** Until then the cloud computer cannot download it.

## The setup script

In your cloud environment settings, find the box called "Setup script" and paste these two lines:

```
git clone --depth 1 https://github.com/subhash1208/legion /tmp/legion
sh /tmp/legion/install.sh --cloud
```

What each line does:

1. `git clone --depth 1 ... /tmp/legion` downloads a copy of Legion into a temporary folder on the cloud computer.
   `--depth 1` fetches only the newest version, which is faster. Nothing is added to your project.
2. `sh /tmp/legion/install.sh --cloud` runs Legion's installer in cloud mode. It asks you nothing and installs no
   programs, because the cloud computer already has Git, Python and Claude Code. It adds Legion and its helper plugins to Claude Code
   and sets up Legion's safety rules. The two optional helpers (memory and step-by-step thinking) are skipped, because
   they need a newer Node.js than the cloud has. Legion works without them.

The script runs each time a session starts, so you get the latest Legion.

## Safety mode

Cloud mode picks **manual**, the safest choice: Claude asks before it acts. To pick another, add `--security automatic`
(or `sandboxed`) to the second line, for example `sh /tmp/legion/install.sh --cloud --security automatic`.

## Never paste secrets

Do not put passwords, tokens or keys in the environment variables box of the cloud environment. Legion does not need
any. Add a secret there only if a guide tells you exactly why and which one.

## Check that it worked

Start a new cloud session and type `/legion:start`. If Legion answers with its first-time setup, it worked. If the
command is not found, open the session's setup log and look for a line starting with "Problem:".
