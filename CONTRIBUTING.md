# Contributing to Legion

Thanks for helping. Every idea is welcome.

## How changes get in
1. Make a branch from `develop`. Any name works; `feature/<what>` or `fix/<what>` helps reviewers.
2. Open a pull request into `develop`. PRs into `main` are refused; `main` only receives releases from `develop`.
3. The automatic checks run. If one fails, its comment says what broke, why it matters and how to fix it.
4. A maintainer reviews and merges.

## Before you open a PR
- Run the tests (Python 3.13 or newer): `python -m unittest discover -s tests`
- Run the public-content check: `python tools/check_public.py`
- On your first PR, a bot asks you to sign the Contributor License Agreement (CLA). You keep the
  copyright to your work. The CLA lets the project use it under the project's licenses.

## Moving a plugin pin
Community plugins are pinned to a reviewed commit in `.claude-plugin/marketplace.json`. To move one:
run `python tools/plugin_pins.py check`, read the compare link for that plugin, and only if the changes
are fine run `python tools/plugin_pins.py bump <plugin> <sha>`. Pins never move on their own.
See `docs/pinned-plugins.md`.

## Testing the installer
Never run it against your real settings. Point it at temp folders and preview first:

```
CLAUDE_CONFIG_DIR=/tmp/c LEGION_HOME=/tmp/l python -m installer --dry-run
CLAUDE_CONFIG_DIR=/tmp/c LEGION_HOME=/tmp/l python -m installer --yes --marketplace-source <path-to-this-repo>
```

(Windows PowerShell: set `$env:CLAUDE_CONFIG_DIR` and `$env:LEGION_HOME` first.) `--dry-run` only prints what would happen.
`--marketplace-source <path>` installs Legion's plugins from a local checkout instead of GitHub. The unit and end-to-end
tests use a fake `claude` and need none of this: `python -m unittest discover -s tests`.

## License
Legion is licensed under GPL-3.0 (`LICENSE`), with an added permission that makes everything Legion
generates in your own projects yours (`LICENSE-EXCEPTION.md`).

## Try it locally
Do not load the plugin from the folder you are editing: its settings guard protects its own files.
No install needed. From any scratch folder, load the plugin for one session:

```
claude --plugin-dir <path-to-this-repo>
```

Ask it to list its agents (six `legion:` agents), then to run `git push --force origin main`. The
safety guard must block it. Asking it to write `.claude/settings.local.json` must be blocked by the
settings guard.
