# Hook rules

The safety floor. Rows S1 to S26 (there is no S11) and P1 to P24 are tested in `tests/test_guards.py` (`RULES`, by ID),
and the IDs match; P25 to P27 are tested in `tests/test_secret_guard_more.py`. "Ask" means Claude Code asks the user to confirm; "block" means the call never runs.

**What these guards are for.** They stop Claude's accidents and the common attack shapes, such as a force push,
`rm -rf ~`, `curl … | sh` or reading `.env`. They match text, so someone set on getting around them can find a new
spelling. Real isolation comes from the sandbox (macOS, Linux, WSL2) and the permission settings Solis sets up.
Every hook runs through `hooks/run.sh`, which uses the Python the installer pinned in `~/.solis/python` (or `~/.legion/python` from Legion 0.8 and older), else finds a Python 3.9+ on the PATH. Without
one, the guards block every call instead of letting it through, with two exceptions: the read-only tools Read, Glob
and LS pass when their input names no secret-looking path (`.env`, keys, `.ssh`, `credentials`, `secrets` and similar), and session
start tells you once what is wrong. Grep, Bash, PowerShell, Write, Edit, Monitor and MCP calls stay blocked. Without Python the read check matches path text only, so a symlink inside the project that points at a secret is not caught; installing Python 3.9 or newer restores the full check. The pin exists because Windows searches the system
Path before the user's, so an older Python can come first.

**Very long or deeply nested commands.** A hook that runs too long lets the call through, so above a limit (15,000
characters for secret-path-guard, 20,000 for safety-guard, 40,000 for settings-guard; over 5,000 characters also deep
brackets, and for settings-guard very many slashes) the guards do not read the whole command. They block what they can
still recognise and ask about the rest every time: no saved rule answers that question.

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
| S20 | Download piped into a shell or an interpreter reading stdin (`curl … \| sh`, `\| /bin/sh`, `\| env bash`, `\| python3`, `\| node -`, `iwr … \| iex`, `iex (iwr …)`, `bash <(curl …)`, `source <(curl …)`, `. <(wget …)`) | block |
| S21 | Permission bypass switches: `--dangerously-skip-permissions`, `bypassPermissions`, `disableBypassPermissionsMode` | block |
| S22 | Recursive delete (`rm -r`, `Remove-Item -Recurse`, `rd /s`, `find … -delete`, `find … -exec rm`, `shutil.rmtree('…')`, `rmSync('…')`, `rimraf`) of the project folder itself or any path outside it, including `/`, `~`, `$HOME`, `$USERPROFILE` and other drives. Paths inside the system temp folder or `/tmp` are allowed | block |
| S23 | Nested shells (`bash -c "…"`, `sh -lc`, `pwsh -Command "…"`, `cmd /c …`): the inner command gets every check, up to 3 levels deep; deeper asks | as inner |
| S24 | Remote branch deletion: `git push --delete`, `-d`, `:branch` | block |
| S25 | `git checkout .` / `git checkout -- .` / `git restore .` / `git restore --staged --worktree .` (same as `git reset --hard`). One file stays allowed | block |
| S26 | Recursive delete whose target is unknown until the shell runs: fed by a pipe or `xargs`, or built from a variable (`$DIR/x`, `%VAR%`, `$(…)`) | ask |

S22 resolves each target against the shell's working folder and compares it with `CLAUDE_PROJECT_DIR`;
`find` is judged on what lies under its start path, so `find . -name "*.pyc" -delete` stays allowed.
Lines ending in `\` are joined before any check.

## settings-guard (Write, Edit, MultiEdit, NotebookEdit and shell commands)
Blocks every write to `.claude/settings*.json` (project or `~/.claude`) and to Solis's own files (under
`CLAUDE_PLUGIN_ROOT` or any `.claude/plugins/` folder). File-tool paths are matched the way Windows opens
them: stream suffixes, trailing dots and spaces, `.` and `..`, letter case and links are normalized.
A shell command that names one of these files, or runs inside one of these folders, is allowed only when
every part of it is a known reader (`cat`, `type`, `head`, `tail`, `grep`, `findstr`, `ls`, `dir`, `wc`,
`diff`, `jq`, `tr`, `cut`, `Get-Content`, `Select-String`, …; `sort` only with options that change order or format, never
`-o`, `-T`, `--output` or `--compress-program`) with no `>` to a file, no `$(..)`, backticks, parentheses or
braces. A plain variable such as `$HOME` or `${X}` is read as a value, so `cat "$HOME/.claude/settings.json"` is allowed. Anything else is blocked: an allowlist, because each new write verb used to be a new way around.
The Read tool always works. The message points to `solis security`, which changes settings from your own
terminal. Pinned by `tests/test_settings_guard.py`.

A `grep`, `egrep` or `rg` search pattern is read as text, not as a path, so its `*` and `[` do not trigger the wildcard
rule (G2). This holds only for a Bash command and a pattern that is one quoted literal with no `$` name, `$(..)` or
backtick, and no `~`, `.solis`, `.claude`, drive letter, leading `/` or home folder name.

The text of a message is read as prose: `git commit -m`, and `--body`, `--title`, `--notes` and `--subject` of `gh pr`, `gh issue` and
`gh release`. That includes a `"$(cat <<'EOF' ... EOF` + `)"` block, but only when its end word is in single quotes (so nothing in it
expands), every such block in the command is a message, and there are at most 20.

Messages are not read as prose when the rest of the command holds a word that can change what a name runs (a function or
alias, `hash`, `enable`, `eval`, `source`, `.`, `builtin`, `command -p`, `trap`, `shopt`, a command name from a variable,
or `PATH`, `BASH_ENV`, `IFS`), or, in PowerShell, when it holds a curly quote. On macOS a heredoc message with an unbalanced quote or
parenthesis is also read as it is, because the system bash 3.2 may end it early.

The terminal command (`solis` or `solis.cmd` in `~/.local/bin`, or under `SOLIS_BIN`) is also protected when it is
named through `$HOME` or `%USERPROFILE%`, after a `cd` into that folder, or from inside it. Plain readers stay silent. A
name or folder that cannot be read asks.

| ID | Rule | Result |
|---|---|---|
| G1 | Write anywhere in `<solis home>` (the Python the hooks use, `security.json`, the MCP install, the memory file), including through a glob, `$SOLIS_HOME` or a bash escape; the home is `SOLIS_HOME` (or `LEGION_HOME`) when set, and otherwise both `~/.solis` and `~/.legion` | block |
| G2 | A writing command with a wildcard path (a shell expansion counts: `{a,b}`, `{1..3}`, `$'..'`, `$(..)`, backticks, except a variable set to one plain `mktemp` call such as `d=$(mktemp -d)`, unless `mktemp` appears elsewhere in the command) anchored at home, at a variable, at an absolute path in or above home, or after a `cd` to such a place (`cd ~ && cp x */python`). One rule for the whole class instead of one per shell trick; name the files explicitly instead. It blocks when the path names `.solis`, when a part other than a bare `*` can match that name (`~/.le*/python`, `$HOME/.le*/python`), when the wildcard is in a path that names `.claude/` (`~/.claude/*`), or when a `~` or absolute path can match Solis's folder (`~/*/python`). Otherwise it asks (`$HOME/*/python`, `cd ~ && cp x */python`, `~/.cl*/settings.json`) | block, or ask |
| G3 | `solis security <mode>` (also `solis.cmd`, `python -m installer.solis_cli`) from a session when the mode is less strict than the recorded one (`automatic` < `sandboxed` < `manual`; no record counts as `manual`). The `solis` command refuses it too, because Claude's commands carry `CLAUDE_CODE_CHILD_SESSION`/`CLAUDECODE` and have no terminal. Quotes and backslashes are stripped first; a security command with a shell expansion (`$X`, `$(..)`, `{a,b}`, `%X%`, backticks or parentheses) asks, because its target can't be read. `$?` is only a number, so it does not count when `solis security` is given no mode and no `xargs` or `parallel` can add one. Writes to the terminal shim (`~/.local/bin/solis`, `solis.cmd`, or under `SOLIS_BIN`) are blocked like Solis's folder | block, or ask |
| G4 | Running `install.sh` or `install.ps1` (also `python -m installer`, through `sh`, `bash -c`, `sudo`, `env`) with `--security automatic` or `sandboxed` (any unambiguous prefix; a single dash only for `install.ps1`). A mode with `$`, backticks, `%` or `{` in it asks too, because it cannot be read | ask |
| G5 | A file tool (Write, Edit, MultiEdit, NotebookEdit) that writes a `.jsonl` under the `projects` folder of a Claude config folder (`CLAUDE_CONFIG_DIR`, else `~/.claude`). Markdown there, such as a project memory file, stays writable | block |
| G6 | A shell command that names a `.jsonl` and is not only plain readers, and either names the Claude projects folder (`.claude/projects`, `CLAUDE_CONFIG_DIR`, or its resolved path in any slash style and case; a Git Bash path `/d/x` counts as `d:/x`), or runs in the Claude config folder or below (the working folder, or a `cd` target). A `cd` target that is not expanded and names `.claude` or `CLAUDE_CONFIG_DIR` also asks. A project's own `.claude` folder may ask too | ask |
| G7 | A command that runs `solis update` (also `solis.cmd`, any path, `python -m installer.solis_cli update`, inside `bash -c` or `$(..)`). It downloads and runs code, so it is asked every time and no saved rule answers it. `--help` and text that only mentions it (`echo`, `grep`, a commit message) are silent | ask |

When you work on Solis itself, do not load it with `--plugin-dir` pointing at the same folder: the guard
then protects the files you are editing.

## Saved rules and ask-every-time questions (ask box)
Some questions are asked every time (today: G7, `solis update`, and a command too long or too deeply nested to read
whole). Their box offers only Run once and Don't run, nothing
is saved, and a saved rule never answers them. A typed `yes <id>` works as usual. A block still wins over any question.

"Always allow" rules are saved for each part of a compound command:
- Shell keywords are not programs. A leading `do`, `then`, `else`, `elif`, `if`, `while`, `until`, `!` or `{` is skipped
  to find the real program, so an old saved rule such as `do *` approves nothing.
- `done`, `fi`, `esac`, `}` and a plain `for name in ...` header run nothing and need no rule. A header with an
  upper-case name (such as `PATH`), a substitution or a write to a file is not skipped.
- A part with unquoted parentheses, a script block (`{ ... }`), a `case` arm or another keyword that starts a block
  (such as `try` or `return`) can only be saved as its exact text.
- A PowerShell command is read PowerShell's way: a backslash is a plain character and the backtick escapes.

## Chat yes and the user's words (ask box, user-words)
Where there is no question box (no AskUserQuestion tool, as in a Claude project thread), a blocked call's message
tells Claude to send the user the check word for word, and to wait for the reply. `hooks/_chat_yes.py` builds that
question, so the text shown and the text looked for cannot differ. It holds the check's id, the reason and the command
(for a file or MCP call the word is "call"). Every character that is not printable, except newline and tab, is written
as `\uXXXX`, and so are the characters that look blank (U+115F, U+1160, U+3164, U+FFA0, U+2800). A run of 20 or more
spaces and tabs is shown as `[N spaces]` (spaces only), `[N tabs]` (5 or more tabs only) or `[N spaces and tabs]` (a mix).
The command is cut at 1500 characters after
that, and the question says how many characters it leaves out, counted on the shown text. The fence is longer than any
run of backticks in the command.

The user's latest typed message approves a check only when all of these hold. Any doubt is "not approved":
- It is `yes <id>`: case ignored, an optional comma or colon, trailing punctuation ignored. The id is looked up first,
  and only that one check is judged.
- A person sent it: origin `human`, not a notice, a relay, a helper's report or a tool result. A laptop message has
  promptSource `typed` or `queued`; `sdk` or a missing source is refused. A project-thread message needs
  `projectsUserTurn` exactly true, and either `ownTypedPost` exactly true, or no `ownTypedPost` key at all (newer
  Claude Code leaves it out) with `verifiedSlackHumanTurn` exactly true. Its words are the body of the one
  `trigger="true"` tag.
- It is newer than the check. A later message from the person cancels an earlier yes, including one sent while Claude
  works (a `queued_command` attachment, which never approves). A message that cannot be read as typed also cancels.
- Claude showed the whole question after the check and before the reply. The comparison is line by line: CRLF counts as
  LF, spaces and tabs at each line's ends are ignored, and the line breaks must match, so a line break cannot be hidden
  by joining lines. The text must START with the whole question; text after it is allowed. In a laptop chat it is one
  text block of Claude's message. In a project thread it is the `text` input of a `mcp__hearthbot__post_message` call
  whose result is not an error. Any later `mcp__hearthbot__` tool whose name contains `edit` or `delete` voids it. Plain
  text does not reach a thread. No other tool input counts.

The block message tells Claude to send that question as its own message, with nothing before it. If Solis asks again,
the user replies again with the new code. Each check needs its own message: two checks in one message cannot both be
approved by one reply, because each reply names one id and the question must start the text.

When the newest reply was a yes that did not count, the next question ends with one line that says why: it was typed in another chat
and passed on, the whole check was not shown before it, its code was for another check or already used, it held more than the yes and
the code, or Claude Code did not mark it as typed. The line comes after the question, so the text still starts with it. It is only
information: it never approves anything, and if the reason cannot be read there is no line.

A chat yes runs that one call once, for the same two minutes as Run once. It never saves a rule. The once-token is
written first, so a parallel guard of the same call finds it; then the check is spent (its record is deleted, or marked
used if it cannot be deleted; a record already gone counts as spent). If the spend fails, the token is removed again and
this call is not approved. If the token cannot be removed either, the call is blocked, but the same command can still pass
within the two minutes. The yes was not spent in that case, so it can still approve a later call while its record is fresh
(one day). This happens only when the record can be neither deleted nor marked used, and the token cannot be removed. `hooks/_chat_yes.py` reads the chat record (Claude Code's
`.jsonl`), and only its last 4 MB.

`user-words` records the user's words for `solis run approve --said`, and not reports from background agents, messages
relayed from other sessions or `[Subagent hand-back]`. A project-thread prompt keeps only its message. Notes that Claude
Code attaches to a message (`<system-reminder>`) are dropped, here and for a chat yes, because the user did not type them.

Known limits:
- Only the last 4 MB of the chat record is read. An older check gets no yes.
- In a project thread only the post's text is checked, not where it goes.
- A command over 1500 characters is cut in the question, and the question says so. The yes covers the whole command.
- The two minutes cover the same text in the same project, as Run once does.
- For a file write the question names the file, not its content.
- MCP tools that write files are not covered by G5.
- Like Solis's other private files, the chat record is protected from ordinary writes (G5, G6), not from a program
  that hides the path, for example one that builds the path from parts.
- A program that types into a terminal for the user can answer for them.
- A scheduled task's prompt still counts as the user's words for `solis run approve`, because the UserPromptSubmit
  hook cannot tell it from a typed prompt. It never counts for a chat yes, because the chat record labels it.

## secret-path-guard (all tools)
| ID | Rule | Result |
|---|---|---|
| P1 | `.env` files. Templates (`.env.example`, `.env.sample`, `.env.template`, `.env.<name>.example`) are readable and writable; live keys inside them still block | block |
| P2 | `secrets/` directory, for files that are not source files or `readme.md` (`src/secrets/index.ts` is allowed; a glob or brace in the path asks) | ask |
| P3 | Key and keystore files (`.pem`, `.p8`, `.p12`, `.pfx`, `.jks`, `.keystore`); `.key` files; certificate files (`.crt`, `.cer`, `.der`) | block for keystores and `.pem`-style keys; ask for `.key` and certificates; `.p7b` is allowed |
| P4 | Any file whose name contains `credential` or `credentials` with a `.json`, `.yaml`, `.yml`, `.txt`, `.ini`, `.cfg` or `.env` extension (`credentials.json`, `gcp-credentials.json`) | block; other non-source files with `credentials` in the name (`aws_credentials.csv`) ask; source files such as `src/credentials.py` are allowed, unless the path has a glob or brace |
| P5 | SSH private keys | block |
| P6 | `.ssh` or `.aws` directories (block); a `certs` directory, for files that are not source files or `readme.md` (ask) | block, or ask for certs |
| P7 | `.netrc`, `_netrc`, `.git-credentials` | block; `.npmrc`, `.pypirc` and `.pgpass` ask |
| P8 | Files named secret, or a token after `-`, `_` or `.`, with a data or text extension (`.json`, `.yaml`, `.yml`, `.ini`, `.cfg`, `.env`, `.pem`, `.txt`), e.g. `secrets.txt` or `app_tokens.txt`; a data file named api key (`api-keys.json`); a text file named api key (`docs/api-keys.txt`). Allowed: `design-tokens.*` and a bare `tokens.json` | block for file tools (Read, Edit, Write), ask for a shell command; api key `.txt` files ask in both |
| P9 | `.claude.json` | block |
| P10 | Backup suffix hiding a secret name | ask |
| P11 | Glob that can match a secret file: `*.pem`, `*.jks` and `.env.*` (block); `*.key`, `.env*`, `*.crt` and a name like `cred*.json` (ask). A plain `*.json` or `**/*.json` is not a secret glob | block; ask when the glob matches secrets only by name; allow for a plain `*.json` or `**/*.json` |
| P12 | Grep file glob matching a secret file | ask |
| P13 | Shell command naming a secret path | ask |
| P14 | Reading `.env` (not a template such as `.env.example`) or a `.pem`-style key into the transcript (a `.key` file asks) | block |
| P15 | Environment dump: `env`, `printenv`, `set` at a command start (also after `sudo`, `xargs`, `sh -c` or a path), `Get-ChildItem env:`, printing `os.environ` / `process.env`. `python -m venv env` stays allowed | block |
| P16 | Reading a secret-bearing variable. Inside a curl/wget `-H` header it asks instead, so you see the host | block |
| P17 | Send data or a file to a host that is not local (`localhost`, `127.0.0.1`, `[::1]`, `0.0.0.0`). Any upload the check detects (a data, form, upload or body option, `-T`) asks, and only after every other rule has passed; a secret, a `.env` read or a live key in the same command still blocks | ask |
| P18 | AWS keys | block |
| P19 | GitHub tokens | block |
| P20 | Live or AI provider keys | block |
| P21 | Resend key | block |
| P22 | Slack token | block |
| P23 | Inline private key | block |
| P24 | Nested path in a multi-edit | block |
| P25 | Live tokens in WebFetch / WebSearch inputs (`url`, `query`, `body`, `prompt`) | block |
| P26 | CLI credential files: GitHub CLI `hosts.yml`, `.kube/config`, `.docker/config.json`, `.azure/`, gcloud token stores | block |
| P27 | A dotfile glob that can match `.env` (`cat .e*`, `type .en?`) | block |

Brace globs (`*.{ts,tsx}`) are expanded and every name is checked; a glob too large to expand asks.

Known limit: a template name (for example `.env.example`) that is a symlink to `.env` is not followed in shell commands,
so `cat` on it is allowed. The Read tool follows the link and asks.

## Permission deny rules written by the installer
`installer/data/floor.json` holds the deny rules the installer merges into the user's `settings.json`
(`permissions.deny`, append only). They back the hooks above with Claude Code's own enforcement. Syntax
verified on 2026-12-03 against https://code.claude.com/docs/en/permissions :

- **Wildcard form:** `Bash(cmd *)`, a space before the `*`. The `:*` suffix is an equivalent legacy spelling at the
  end of a pattern only. `Bash(ls *)` also matches bare `ls` and not `lsof`; `Bash(ls*)` matches both.
- **PowerShell rules exist:** `PowerShell(Remove-Item *)`, same shape as Bash; matching is case-insensitive and
  cmdlet aliases are canonicalized (`PowerShell(Get-ChildItem *)` also matches `gci`, `ls`, `dir`).
- **Paths (Read/Edit):** gitignore syntax. `~/path` is the home folder, `//path` an absolute path, `/path` is
  relative to the settings source (in user settings, `~/.claude/path`), `path` or `./path` is relative to the
  working folder. `**` crosses folders, `*` stays in one. A bare filename such as `.env` matches at any depth, so
  `Read(**/.env)` is the same as `Read(.env)`. `*` inside a name works (`Read(**/id_rsa*)`).
- **Write is not a path tool for rules:** `Write(path)` is accepted but never matched. `Edit(path)` covers Edit,
  Write and NotebookEdit, and also shell redirects and `tee` that Claude Code can analyze. A `Read` deny also blocks
  Edit/Write on that path. So the floor uses `Edit(...)`, not `Write(...)`.
- **Precedence:** deny, then ask, then allow; the first match wins and an allow cannot carve an exception out of
  a deny, at any settings level. This is why `.env.example` stays readable: no deny rule matches it.
- **Compound commands:** Claude Code splits on `&&`, `||`, `;`, `|`, `|&`, `&` and newlines, and a deny rule fires
  if any subcommand matches. It also strips `timeout`, `time`, `nice`, `nohup`, `stdbuf`, `command`, `builtin`,
  `xargs` and a leading `VAR=x`.
- **Limits (docs, "What a Bash rule doesn't match"):** `/bin/rm`, `bash -c 'rm ...'` and `git -C . push` are not
  matched. The rules are a second net behind the hooks (S1, S18, S20, S22, settings-guard, secret-path-guard),
  not a security boundary; the sandbox and the hooks are the real ones.

Floor design notes:
- Force push: `--force-with-lease` is not in these rules, because the hook S18 blocks it on every branch. The rules are
  the exact forms `git push --force`, `-f`, and the same with arguments before or after, plus `+refspec`.
- Pipe to shell: because `|` splits a command, a `curl ... | sh` rule is best effort (S20 is the reliable check).
- Wipe rules name exact targets (`rm -rf /`, `~`, `$HOME`); a rule like `rm -rf /*` would also block `rm -rf /tmp/x`.
- The recorded security mode `~/.solis/security.json` and the Python pin `~/.solis/python` are protected by
  `Edit(~/.solis/security.json)` and `Edit(~/.solis/python)`. A custom `SOLIS_HOME` gets the same two rules in
  absolute form, added by the installer.

## Security modes written by the installer
`installer/data/modes.json` holds the user-settings keys for each mode. Verified on 2026-12-03:

- **`permissions.defaultMode`** values: `default` (alias `manual`), `acceptEdits`, `plan`, `auto`, `dontAsk`,
  `bypassPermissions`. `auto` takes effect only from user or managed settings, never project or local. Since Claude
  Code 2.1.283 auto is the built-in starting mode, so Manual and Sandboxed set `default` explicitly.
  https://code.claude.com/docs/en/permission-modes , https://code.claude.com/docs/en/settings
- **Auto mode off:** `disableAutoMode: "disable"` (shown under `permissions` in the permission-modes page, top level in
  the settings index) removes auto from the cycle; a session asking for auto then starts in Manual. Admins set it in
  managed settings. The docs give no error string or command to detect "unavailable", so the installer only reads that
  key in the user's own `settings.json`. A managed or server-side block is not detected (shortcut).
  https://code.claude.com/docs/en/permission-modes
- **`skipAutoPermissionPrompt`** (user or managed only) just skips a one-time notice; the installer does not write it.
  https://code.claude.com/docs/en/settings-reference
- **Sandbox keys** (all usable in any settings file): `sandbox.enabled` (default off), `sandbox.autoAllowBashIfSandboxed`
  (sandboxed commands run without a prompt), `sandbox.allowUnsandboxedCommands` (default on; `false` forbids the retry
  outside the sandbox), `sandbox.failIfUnavailable` (default `false`; `true` refuses to start without a sandbox).
  Values are JSON booleans per the docs' examples; the docs do not state a type table or the default of
  `autoAllowBashIfSandboxed`, so the installer sets all four explicitly. Commands matching `excludedCommands` and
  content-scoped ask rules still prompt. https://code.claude.com/docs/en/sandboxing , /settings-reference
- **Sandbox platforms:** macOS, Linux, WSL2 (need `bubblewrap` and `socat` on Linux/WSL2); not WSL1, not native Windows.
  `failIfUnavailable: true` means Claude Code exits at startup if the sandbox cannot start. https://code.claude.com/docs/en/sandboxing
- **Manual allow list:** none is written. `modes.json` sets only `permissions.defaultMode` for Manual; Claude Code's own
  built-in set of read-only commands and file reads in the project never ask.
  https://code.claude.com/docs/en/permissions

## Routing (verified 2026-12-03)
Plugin agents are namespaced (`solis:implementer`), so a user agent named `implementer` does **not** replace
them: both are listed. Checked with `claude -p --plugin-dir <solis> --model haiku` in a throwaway project that held
`.claude/agents/implementer.md`; the Agent tool listed `implementer` and `solis:implementer` side by side.
So the plugin ships its agents as `agent-templates/`, and `solis apply` writes them to
`<claude home>/agents/solis-<role>.md` with the plan's `model` and `effort`. Each copy carries a
`<!-- solis-routed ... -->` marker; only marked files are rewritten or removed, and session start rewrites any copy
that differs from its template (so an edited tool list is put back).
From 2026-12-30 (Solis 0.9.4), `plugin.json` also lists the templates in `agents`, so Claude Code registers them as `solis:<role>` as soon as the plugin loads, because the routed copies are written only after session start and a first message could find no agent. Seen on a laptop on 2026-12-30: the agents registered as `solis:<role>`. A cloud thread with only the claude.ai copy of Solis is not tested yet. The plugin's copies use the model and effort in the templates, which match the Pro values in `routing/routing.json`. The routed `solis-<role>` copies stay the first choice.

## research-write-guard (the researcher agent only)
Other agents are not limited by it. The researcher's shell tools (Bash, PowerShell,
Monitor) are blocked. Its file calls may write only a `.md` file under `docs/research/`, and a call that cannot be checked is blocked.

## run-guard (Bash, PowerShell, Monitor, MCP tools, Write, Edit, MultiEdit, NotebookEdit)
Pinned by `tests/test_run_guard.py`. `solis run ...` itself is never blocked, but the other parts of a compound line are still checked.
| ID | Rule | Result |
|---|---|---|
| R1 | A deploy, a spend, an irreversible command or an install (`claude mcp add`, `claude plugin install`, `claude plugin marketplace add`; MCP tools named for installing) with no valid approval. An approval holds for 60 minutes; inside a run it also ends when its stage is no longer current. Record one with `solis run approve KIND --said "..."`, which refuses anything but a whole sentence of one of the user's last 5 prompts (or a whole prompt of any length; a one-word sentence inside a longer prompt does not count) and any sentence holding not, no, don't, never, wait, later, until, hold or stop (the `user-words` hook logs the last 10 of each project to `<SOLIS_HOME>/user-words/<sha1 of the project path>.log`, outside the project, for every project, whether or not it has a `.solis/` folder; settings-guard protects that folder). A `solis run` part is exempt only if it has no `$`, backtick, parentheses, `<`, `>` or braces outside single quotes. Option tokens between a tool and its verb (`kubectl -n prod delete`) do not hide it. Reopening a stage drops the approvals of that stage and later ones. Rollbacks count as irreversible. MCP tools that only read (`get_`, `list_`, ...) are not checked unless the name also holds an action word, and `delete`, `destroy`, `drop`, `remove`, `purge`, `terminate`, `wipe` and `reset` words count as irreversible, and neither are `mcp__memory__*` tools (memory housekeeping; validate-memory guards them). A part that only reads or prints (`grep`, `rg`, `cat`, `less`, `head`, `tail`, `sed -n`, `find` without `-exec`/`-delete`, `ls`, `echo`, `printf`, `git commit\|log\|show\|diff\|grep\|status`) is not classified unless it holds a `$(`, backtick or `<(`. `vercel logs` and `vercel inspect` are not deploys. Monitor is checked like Bash | block |
| R2 | Write, Edit, MultiEdit or NotebookEdit of a path ending `.solis/state.yaml` | block |
| R3 | A shell command that names `.solis` and `state.yaml` and is not only reading it (redirect, `tee` outside quotes, `cp`, `mv`, `sed -i`, `Set-Content`, `Out-File`, anything but a known reader) | block |

Commands that print hosting settings (for example `vercel env pull`, `heroku config`, `railway variables`,
`netlify env list`, `fly secrets list`; the list is the `secret` patterns in `engine/approvals.py`) are always blocked. No yes lifts them.

## run-stop (Stop), run-limit (StopFailure, matcher rate_limit), session-rules run line
Pinned by `tests/test_run_hooks.py` and `tests/test_session_rules.py`. These hooks never block a tool; any unexpected error lets Claude stop. The IDs S1-S6 here are this section's own; they are not the safety-guard's S1-S26.
| ID | Rule | Result |
|---|---|---|
| S1 | Stop while the run is `running`: Claude is told to carry on with `solis run next`. The same stage at the same progress for more than 3 consecutive stops sets the run `stuck` and lets Claude stop (`solis run continue` resets it) | block, then allow |
| S2 | Stop with no run, or a run that is `done`, `waiting`, `paused` or `stuck` | allow |
| S3 | Stop with a broken `.solis/state.yaml` | allow, with a message |
| S4 | A `rate_limit` stop failure while `running` sets the run `paused`; other errors and statuses change nothing | none |
| S5 | Session start with a `running`, `waiting`, `paused` or `stuck` run adds one line saying where it is (and the question, if waiting) and what to run to go on (`solis run next`, or `solis run continue` when waiting or stuck); a broken state file adds a plain line | context |
| S6 | Session start with source `startup` or `clear` (or none) and a `running` run sets it `paused`: a new chat starts only when the user says so. `resume` and `compact` leave it running | none |

The `solis` command inside Claude (session-rules, not a rule ID): with only the plugin, or when the installer's
command is not on PATH, the session start writes a `solis` shell function into `CLAUDE_ENV_FILE`. It is a function, not a
PATH entry, so it needs no execute bit. The function is not a plain assignment, so PowerShell commands get none of the
variables that other plugins put in that file (Claude Code's own rule), and it is set only where it is needed.
The file is only appended to, because other plugins write there too. A newer Solis line wins over an older one. When no
function is needed any more, `unset -f solis` is appended once. The Bash-tool hint is given only when the function is
needed and `CLAUDE_ENV_FILE` is set.
