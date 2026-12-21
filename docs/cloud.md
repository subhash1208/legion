# Use Legion in the cloud

This page is for Claude Code on the web (the version that runs in your browser, on a computer Anthropic hosts for you).
That computer starts fresh each time, so Legion, which lives on your own computer, is not there. A short setup script
fixes that.

**This works once Legion is public.** Until then the cloud computer cannot download it.

**Not yet tested.** The setup-script route below has not been tried in a real cloud session. Step 10 of the [release checklist](release-checklist.md) is where that gets tested.

**Why not the Plugins page on claude.ai?** The Plugins page on claude.ai skips any plugin that ships a top-level `bin/` folder, because those programs would run without showing on the admin approval screen. Legion needs `bin/legion` (every skill runs through it), so Legion cannot be added there. Use the setup script below instead.

## The setup script

In your cloud environment settings, find the box called "Setup script" and paste these three lines:

```
rm -rf /tmp/legion
git clone --depth 1 --branch main https://github.com/subhash1208/legion /tmp/legion
sh /tmp/legion/install.sh --cloud
```

What each line does:

1. `rm -rf /tmp/legion` removes an old copy, if there is one, so the next line cannot fail on a folder that already exists.
2. `git clone --depth 1 --branch main ... /tmp/legion` downloads a copy of Legion into a temporary folder on the cloud computer.
   `--branch main` takes the released version, and `--depth 1` fetches only its newest copy, which is faster. Nothing is added to your project.
3. `sh /tmp/legion/install.sh --cloud` runs Legion's installer in cloud mode. It asks you nothing and installs no
   programs, because the cloud computer already has Git, Python and Claude Code. It adds Legion and its helper plugins to Claude Code
   and sets up Legion's safety rules. The two optional helpers (memory and step-by-step thinking) are skipped, because
   they need a newer Node.js than the cloud has. Legion works without them.

The setup script runs when the cloud computer is prepared. When that is, and how often, is not yet confirmed; step 10 of the [release checklist](release-checklist.md) tests it.

If the install fails, the cloud session will not start. This is on purpose: a half-installed safety layer is worse than none. To see why, open the setup log on the environment's page and look for a line starting with "Problem:".

## Safety mode

Cloud mode picks **manual**, the safest choice: Claude asks before it acts. To pick another, add `--security automatic`
(or `sandboxed`) to the third line, for example `sh /tmp/legion/install.sh --cloud --security automatic`.

## Never paste secrets

Do not put passwords, tokens or keys in the environment variables box of the cloud environment. Legion does not need
any. Add a secret there only if a guide tells you exactly why and which one.

## Check that it worked

Start a new cloud session and type `/legion:start`. If Legion answers with its first-time setup, it worked. If the
command is not found, open the setup log as described above.
