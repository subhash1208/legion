# Contributing to Legion

Thanks for helping. Every idea is welcome.

Open pull requests against the develop branch. main only receives releases from develop.

## How changes get in
1. Make a branch from `develop`. Any name works; `feature/<what>` or `fix/<what>` helps reviewers.
2. Open the pull request. PRs into `main` are refused.
3. The automatic checks run. If one fails, its comment says what broke, why it matters and how to fix it.
4. A maintainer reviews and merges.

## Before you open a PR
- Run the tests (Python 3.9 or newer): `python -m unittest discover -s tests`
- Run the public-content check: `python tools/check_public.py`
- By opening a PR you agree that your contribution is released under the project's license (Apache 2.0,
  section 5). You keep the copyright to your work. There is no separate agreement to sign.

## Moving a plugin pin
Community plugins are pinned to a reviewed commit in `.claude-plugin/marketplace.json`. To move one:
run `python tools/plugin_pins.py check`, read the compare link for that plugin, and only if the changes
are fine run `python tools/plugin_pins.py bump <plugin> <sha>`. Pins never move on their own.
See `docs/pinned-plugins.md`.

## Testing the installer
Never run it against your real settings. Point it at temp folders and preview first:

```
CLAUDE_CONFIG_DIR=/tmp/c LEGION_HOME=/tmp/l LEGION_BIN=/tmp/b python -m installer --dry-run
CLAUDE_CONFIG_DIR=/tmp/c LEGION_HOME=/tmp/l LEGION_BIN=/tmp/b python -m installer --yes --marketplace-source <path-to-this-repo>
```

Windows PowerShell, the same three settings and the same preview:

```
$env:CLAUDE_CONFIG_DIR="$env:TEMP\lc"; $env:LEGION_HOME="$env:TEMP\ll"; $env:LEGION_BIN="$env:TEMP\lb"; python -m installer --dry-run
```

`LEGION_BIN` keeps
the `legion` command out of your real `~/.local/bin`. `--dry-run` only prints what would happen.
`--marketplace-source <path>` installs Legion's plugins from a local checkout instead of GitHub. The unit and end-to-end
tests use a fake `claude` and need none of this: `python -m unittest discover -s tests`.

## License
Legion is licensed under the Apache License 2.0 (`LICENSE`, with credit in `NOTICE`). What Legion generates in your own projects is yours.

## Try it locally
Do not load the plugin from the folder you are editing. Make a copy of this repo in a scratch folder, then run `claude --plugin-dir <path-to-that-copy>` from there.

```
claude --plugin-dir <path-to-that-copy>
```

Ask it to list its agents (the legion-* agents, for example legion-implementer), then to run `git push --force origin main`. The
safety guard must block it. Asking it to write `.claude/settings.local.json` must be blocked by the
settings guard.

## Re-importing the AWS content
The stages, work types and knowledge under `lifecycle/` come from AWS AI-DLC, pinned to one commit. To refresh them,
check out that commit of `aidlc-workflows` somewhere and run:

```
python tools/import_aidlc.py <path-to-aidlc-workflows> --check
python tools/import_aidlc.py <path-to-aidlc-workflows>
```

`--check` writes nothing and lists the files that would change. Four engine-only files are left out on purpose (the
`DROPPED` list in the script: `audit-format`, `state-template`, `worktree-info-schema`, `adding-a-repo`).

Each imported file carries an `import-hash` line. If the text no longer matches that hash, someone edited it by hand:
the importer leaves it alone and keeps the edit. To overwrite one anyway, name it: `--force <path-under-lifecycle>`
(repeat the flag for more files). Make Legion's own changes below the header line, never above it.

## Where the `legion` command lives
`installer/legion_cli.py` is the command. `bin/legion` and `bin/legion.cmd` run it for Claude (a plugin's `bin/` folder
is on Claude's PATH); the installer writes the user's own copies to `~/.local/bin`, pointing at `~/.legion/app`.
Every launcher runs Python with `-P`, so a project's own `installer/` folder can never run in its place.
