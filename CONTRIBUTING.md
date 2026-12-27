# Contributing to Legion Solis

Thanks for helping. Every idea is welcome.

Open pull requests against the develop branch. GitHub suggests main, so change the base branch to develop
when you open one. main only receives releases from develop.

## How changes get in
1. Make a branch from `develop`. Any name works; `feature/<what>` or `fix/<what>` helps reviewers.
2. Open the pull request with `develop` as the base branch. PRs into `main` are refused.
3. The automatic checks run. If one fails, open the failed check to see its log.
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
Users get the new pin once the maintainer brings it to the product list after a release. See `docs/pinned-plugins.md`.

## Testing the installer
Never run it against your real settings. Point it at temp folders and preview first:

```
CLAUDE_CONFIG_DIR=/tmp/c SOLIS_HOME=/tmp/l SOLIS_BIN=/tmp/b python -m installer --dry-run
CLAUDE_CONFIG_DIR=/tmp/c SOLIS_HOME=/tmp/l SOLIS_BIN=/tmp/b python -m installer --yes --marketplace-source <path-to-this-repo>
```

Windows PowerShell, the same three settings and the same preview:

```
$env:CLAUDE_CONFIG_DIR="$env:TEMP\lc"; $env:SOLIS_HOME="$env:TEMP\ll"; $env:SOLIS_BIN="$env:TEMP\lb"; python -m installer --dry-run
```

`SOLIS_BIN` keeps
the `solis` command out of your real `~/.local/bin`. `--dry-run` only prints what would happen.
`--marketplace-source <path>` installs Solis's plugins from a local checkout instead of GitHub. The unit and end-to-end
tests use a fake `claude` and need none of this: `python -m unittest discover -s tests`.

## License
Legion Solis is licensed under the Apache License 2.0 (`LICENSE`, with credit in `NOTICE`). What Solis generates in your own projects is yours.

## Try it locally
Do not load the plugin from the folder you are editing. Make a copy of this repo in a scratch folder, then run `claude --plugin-dir <path-to-that-copy>` from there.

```
claude --plugin-dir <path-to-that-copy>
```

Ask it to list its agents (the solis-* agents, for example solis-implementer), then to run `git push --force origin main`. The
safety guard must block it. Asking it to write `.claude/settings.local.json` must be blocked by the
settings guard.

## Re-importing the AWS content
The stages, work types and knowledge under `lifecycle/` come from AWS AI-DLC, pinned to one commit. To refresh them,
check out that commit of `aidlc-workflows` somewhere and run:

```
python tools/import_aidlc.py <path-to-aidlc-workflows> --check
python tools/import_aidlc.py <path-to-aidlc-workflows>
```

`--check` writes nothing and lists the files that would change. Six engine-only files are left out on purpose (the
`DROPPED` list in the script: `audit-format`, `state-template`, `worktree-info-schema`, `adding-a-repo`, `memory-template`,
`rules-reading`).

Each imported file carries an `import-hash` line. If the text no longer matches that hash, someone edited it by hand:
the importer leaves it alone and keeps the edit. To overwrite one anyway, name it: `--force <path-under-lifecycle>`
(repeat the flag for more files). Make Solis's own changes below the header line, never above it.

## Where the `solis` command lives
`installer/solis_cli.py` is the command. Claude runs `launcher/solis` (a shell script, not on PATH): with only the plugin
installed, `hooks/session-rules.py` writes a `solis` shell function into Claude's `CLAUDE_ENV_FILE` that calls it. There is
no top-level `bin/` folder, because claude.ai refuses a plugin that has one. The installer writes the user's own copies to
`~/.local/bin`, pointing at `~/.solis/app`, for the user's own terminal. Claude needs no PATH entry: at session start,
`launcher_env` points the function at the installer's `solis` shim when that folder is not on PATH. The function is only
appended to `CLAUDE_ENV_FILE`, because other plugins write there too. Every launcher drops the current folder
from Python's path (not with `-P`, which needs Python 3.11), so a project's own `installer/` folder can never run in its place.
