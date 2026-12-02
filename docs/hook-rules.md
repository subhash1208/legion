# Hook rules

The safety floor. Each row is pinned by a case in `tests/test_guards.py` (`RULES`, by ID), and the IDs
match. "Ask" means Claude Code asks the user to confirm; "block" means the call never runs.

## safety-guard (shell commands)
| ID | Rule | Result |
|---|---|---|
| S1 | `git push --force` / `-f` | block |
| S2 | `git reset --hard` | block |
| S3 | `git clean -f` / `-fd` | block |
| S4 | SQL `DROP` | block |
| S5 | SQL `TRUNCATE` | block |
| S6, S7 | `DELETE FROM` without `WHERE` | block |
| S8 | `npm publish` | block |
| S9 | `pip` / `twine upload` | block |
| S10 | `git commit --no-verify` | block |
| S12 | `sudo` | block |
| S13 | Permission change on `.claude/` | ask |
| S14 | `mv` / `ln` / `install` touching `.claude/` | ask |
| S15 | In-place edit under `.claude/` | ask |
| S16 | Redirection into `.claude/` | ask |
| S17 | PowerShell write cmdlet on `.claude/` | ask |
| S18 | Force push in any form: `--force-with-lease`, `--mirror`, a short flag cluster with `f` (`-uf`), a `+refspec`, also after git global options such as `--git-dir .git` | block |
| S19 | Write into `.claude/`: `cp` / `Copy-Item` / `rsync` destination, `rm`, `tee`, `truncate`, `touch`, `dd of=`, and `python -c` / `node -e` / `perl -e` / `pwsh -c` one-liners that name `.claude/` with a write call. Reads (`cat`, `ls`, `grep`, `Get-Content`, `git diff`) stay allowed | ask |
| S20 | Download piped into a shell (`curl … \| sh`, `iwr … \| iex`, `iex (iwr …)`, `bash <(curl …)`) | block |
| S21 | Permission bypass switches: `--dangerously-skip-permissions`, `bypassPermissions`, `disableBypassPermissionsMode` | block |
| S22 | Recursive delete (`rm -r`, `Remove-Item -Recurse`, `rd /s`) of the project folder itself or any path outside it, including `/`, `~`, `$HOME` and other drives | block |

S22 resolves each target against the shell's working folder and compares it with `CLAUDE_PROJECT_DIR`.
Targets built from other variables (`$DIR/x`) are not judged.

## settings-guard (Write, Edit, MultiEdit, NotebookEdit and shell commands)
Blocks any file-tool write to `.claude/settings*.json` (for example `settings.json`, `settings.local.json`),
and any shell command that names such a file together with a write form: `>`, `>>`, `tee`, `Set-Content`,
`Out-File`, `Add-Content`, `cp`, `mv`, `Copy-Item`, `Move-Item`, `rm`, `del`, `Remove-Item`, `Rename-Item`,
`New-Item`, `ln`, `open(`, `writeFile`, `write_text`, `sed -i` or `perl -i`. Reading settings stays allowed.
The message points to `legion security`, which changes settings from your own terminal. Pinned by
`tests/test_settings_guard.py`.

## secret-path-guard (all tools)
| ID | Rule | Result |
|---|---|---|
| P1 | `.env` files | block |
| P2 | `secrets/` directory | ask |
| P3 | Key, certificate or keystore files | block |
| P4 | Credentials files | block |
| P5 | SSH private keys | block |
| P6 | `.ssh`, `.aws` or certs directories | block |
| P7 | Registry credential files | block |
| P8 | Data files named secret, api key or token | block |
| P9 | `.claude.json` | block |
| P10 | Backup suffix hiding a secret name | ask |
| P11 | Glob that can match a secret file | block |
| P12 | Grep file glob matching a secret file | ask |
| P13 | Shell command naming a secret path | ask |
| P14 | Reading `.env` or key material into the transcript | block |
| P15 | Environment dump (`env`, `printenv`, `set \| grep`) | block |
| P16 | Reading a secret-bearing variable | block |
| P17 | Upload to a remote host | block |
| P18 | AWS keys | block |
| P19 | GitHub tokens | block |
| P20 | Live or AI provider keys | block |
| P21 | Resend key | block |
| P22 | Slack token | block |
| P23 | Inline private key | block |
| P24 | Nested path in a multi-edit | block |
