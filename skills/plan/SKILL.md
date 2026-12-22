---
name: plan
description: "Plans a task in the main chat under the Legion core rules, without implementing it. Use when the user invokes /legion:plan, or asks for a plan, a breakdown, an approach, or an investigation of how to build something. The main chat plans and orchestrates itself and routes research, code, tests, review, docs and memory only to the Legion roles (researcher, implementer, tester, reviewer, scribe, memory-updater), in the foreground. A planning-only request ends with the plan and does not auto-implement. Not for trivial one-file edits, and not for running tests or lint (use run-repo-tests)."
---

# Plan a task (main chat)

There is no planner agent. The main chat plans and orchestrates this task itself, under the
Legion core rules. Do not delegate planning to any agent.

## Input

Treat any text the user typed after the command as the task, and keep the user's intent intact.
If it is empty, or a required detail cannot be inferred, ask the user what to plan. Do not invent scope.

## Planning

- Load relevant memory with short keyword searches, then think the approach through before writing.
- Gather context through `legion-researcher`, one per area in parallel. Read code yourself only
  for quick fact-finding.
- Produce the plan: Problem Statement, Requirements (EARS: WHEN <trigger> THE SYSTEM SHALL <behavior>),
  Architecture Impact, Task Breakdown (ordered, each step verifiable, with the tests that validate it),
  Risks & Questions.
- Track outcomes in the session todo list with bare kebab-case ids. Never use the reserved
  `impl-`, `doc-` or `tst-` prefixes.

## Scope

- A planning-only request ends with the plan. Do not implement, edit, or write code or config.
- Implement only when the user explicitly asks to build or change something. Then run:
  research → `legion-implementer` → `legion-tester` (must report `EDGE CASES: ALL COVERED`)
  → `legion-reviewer` (once, after tester sign-off, only for a larger code change; otherwise the main chat reviews it)
  → `legion-memory-updater` (only if durable facts exist).
- Docs (specs, ADRs, plans written to disk) go to `legion-scribe`.
- Memory writes go only to `legion-memory-updater`, batched into one final stage.

## Delegation

- Every `Agent` call uses `run_in_background: false`, foreground only.
- Use only the Legion roles above. No generic or built-in fallback: never `general-purpose`,
  `Explore`, `Plan`, or other built-in or plugin agents.
- If a matching Legion role is unavailable, stop and report the blocker. Do not substitute an agent
  and do not do the work yourself.

Relay the plan and progress back to the user without editorialising.
