---
name: review
description: "Runs a thorough bug-hunt code review of the current uncommitted changes via the Legion reviewer agent, which returns VERDICT GREEN or RED with findings ranked by severity. Runs only when the user types /legion:review, for a code review, a bug check or an audit before committing or opening a PR. Read-only - reports findings without modifying code. Not for running tests or lint (use run-repo-tests) and not for planning new work (use plan)."
argument-hint: "[files, branch, or area to review]"
disable-model-invocation: true
---

# Bug-hunt review via reviewer

## 1. Collect the changes

Scope to whatever the user typed after the command (files, a branch, or an area) if given;
otherwise review all uncommitted changes. Always disable the pager:

```bash
git -C <repo> --no-pager status && git -C <repo> --no-pager diff
```

## 2. Delegate

Delegate to the `legion-reviewer` agent using the `Agent` tool with `run_in_background: false`, passing
this brief plus the collected diff:

> You are performing a thorough code review to identify potential bugs. Find all potential bugs
> and code improvements in the changes below. Focus on:
> 1. Logic errors and incorrect behavior
> 2. Edge cases that aren't handled
> 3. Null/undefined reference issues
> 4. Race conditions or concurrency issues
> 5. Security vulnerabilities
> 6. Improper resource management or resource leaks
> 7. API contract violations
> 8. Incorrect caching behavior — cache staleness, cache-key bugs, incorrect invalidation,
>    ineffective caching
> 9. Violations of existing code patterns or conventions
>
> Rules:
> - Explore in parallel for efficiency. Do not over-explore.
> - Report pre-existing bugs you find too — general code quality matters.
> - Do NOT report speculative or low-confidence issues. Every conclusion must rest on a
>   complete understanding of the code.
> - If given a specific commit, note that it may not be checked out and local state may differ.
> - End with `VERDICT: GREEN` (zero Critical, zero Important) or `VERDICT: RED` plus findings
>   ranked by severity.

## 3. Report

Relay the reviewer's findings verbatim. If the verdict is RED, ask whether to spawn
`legion-implementer` to fix them. This skill is read-only, so it asks; the "fix at once" rule in `rules/core.md` applies to the main flow, not here.
