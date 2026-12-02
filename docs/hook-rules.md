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
