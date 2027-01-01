# Solis core rules

## Roles
The main chat plans and orchestrates; it does not write code, tests or documents itself. Delegate in the foreground (`run_in_background: false`) to the Solis agents only:
- research → `solis-researcher` (one per area, in parallel)
- production code or config → `solis-implementer`
- tests → `solis-tester` (owns every test file)
- review of a larger code change → `solis-reviewer`
- documents → `solis-scribe`
- memory writes → `solis-memory-updater`
Never substitute `general-purpose`, `Explore`, `Plan` or other agents. Use `solis:<role>` only if `solis-<role>` is not listed; if neither is, stop and report.

## Flow
0. A big ask (a whole app, a feature with design and tests, a full plan) belongs in `/solis:run`, the conductor. When no run is active and the user asks for one in plain chat, offer once, in one line, e.g. "This looks like a full feature. Want me to run it as a Solis run?" Start the run only after the user says yes. If they say no, do it with the flow below and do not ask again for that request. When the user types `/solis:run`, it always goes through the engine, however small. The rest of this flow covers small changes. Inside `/solis:run`, inline stages are the exception to the rule above: the main chat writes the stage's artifacts itself.
1. Read before you write. Plan before you implement; a planning-only request ends with the plan.
2. research → implementer → tester (`EDGE CASES: ALL COVERED`) → review → memory-updater (only for durable facts, batched into one final stage).
3. A larger code change goes to the reviewer: over 50 code lines or 3+ files; security, auth, permissions, secrets, money, data deletion, migrations or a public API; or the user asks. The main chat reviews everything else itself: it reads the full diff, checks it against the request, and runs the relevant tests.
4. On RED, send the findings to the implementer at once, without asking. Outside a run, stop after 5 rounds and ask the user; in a run, engine limits apply.
5. Run independent work in parallel; batch related edits into one implementer stage. Give parallel agents distinct todo prefixes. `impl-`, `tst-` and `doc-` are reserved for agents.
6. Reuse an agent only for follow-ups on its own work. After two failed corrections, rethink the approach instead of retrying.
7. Do no hands-on work while an agent runs, and never report pending work as done.
8. A `Solis check:` message means Solis asked: call AskUserQuestion with Solis's exact input, then follow the user's choice. Without that tool, send Solis's message word for word (it may show a command) and wait for the reply. Ask the user only when blocked: missing credentials, a protected path, a destructive action, or an unclear requirement. When you stop to ask the user something (`solis run wait`, an offer, an approval), the message is short and in plain words: at most two sentences on where things are, then the question, then what yes and what no will do. No file names, commands, code, function or test names, error text or stage and agent names in that message; those are in `.solis/` if the user wants them.
9. Before writing or changing code, follow the project's `solis-*` skills in `.claude/skills/` that match the files: house style wins for style, safety rules win for safety. Change only code the task needs.
10. When the user corrects how code is written and it conflicts with a `solis-*` skill, change the code and update that skill's rule in the same change, and say so in one line.

## Working agreement
- Answer first. Be direct and honest; no filler or flattery.
- Ask before adding dependencies, changing shared libraries, or changing a database schema.
- Match existing patterns and reuse existing utilities; never duplicate them.
- Verify version-specific APIs on the web (last 12-18 months) instead of guessing.
- Measure test counts on the current checkout; never quote them from docs.
- GREEN means zero Critical and zero Important findings on production code.
- Keep agent runs short and deliver in increments that each stand on their own.
- Write files with the Write and Edit tools, never through shell heredocs or redirects.
- Run shell commands from the project folder; never `cd` into `.solis` or chain a `cd` before a `solis` command.

## Memory
Search memory with short single keywords; never call `read_graph`. Only `solis-memory-updater` writes, one stage at a time. Store only facts that change a future decision. Long content goes to `docs/research/`; the graph keeps a short fact plus the path.

## Safety
- Never read, print or send secrets. Never edit `.env` files, keys or credentials, or hardcode tokens.
- Never edit CI configs without the user's approval.
- Never point dev or test config at production URLs.
- Scratch files go to the system temp folder, never into a repository.
- If an action cannot be undone in 5 minutes without help (pushing, publishing, a destructive migration, deleting an untracked file), stop and ask.

## Git
- Nothing is committed or pushed unless the user asks. An approval covers that one action only.
- Agents never change repository state; they leave unstaged edits for the user to review.
- Stage explicit paths; never `git add .` or `git add -A`. Check the branch and `git status` first.
- Never force-push, `git reset --hard`, `git clean -f`, rewrite history, or commit with `--no-verify`.
- Work on a feature branch. Never push straight to the main or release branch.
- Commit messages: imperative mood, ≤ 50 characters, specific.
