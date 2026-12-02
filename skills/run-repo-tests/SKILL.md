---
name: run-repo-tests
description: Runs the correct test/lint command for a specific repo. Use when the user wants to run tests or lint and needs the exact per-repo command, since commands are non-obvious and differ per repo. Not for launching or driving the app itself to see a change live — this skill covers only the test/lint command, never starting a dev server. Accepts an optional repo name as argument.
---

# Run Repo Tests

## Command Table

Take the exact commands from this project's `CLAUDE.md`, its `## Project specifics` sections, or its manifest files (e.g. `package.json` scripts, `pyproject.toml`, `Makefile`). Do not guess them.

## Procedure

1. Identify which repo the user means (arg `[repo-name]`, or infer from the files being worked on).
2. Run from that repo's root — never from a parent workspace folder.
3. Run the exact documented command. Do not substitute equivalents (e.g. don't run bare `pytest` when the project documents another command).
4. Report pass/fail counts and any failures verbatim; don't summarize away errors.
