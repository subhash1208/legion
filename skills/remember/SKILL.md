---
name: remember
description: "Consolidates the current session's durable facts into the persistent memory knowledge graph via the Legion memory-updater agent. Use when the user invokes /remember, says 'remember this', or asks to persist decisions, findings, root causes or conventions so they survive a context reset. memory-updater is the sole writer of the graph and owns the ontology, dedup and search-before-write rules. Not for writing documentation files (use scribe) and not for reading memory back."
argument-hint: "[specific facts to persist]"
disable-model-invocation: true
---

# Persist session facts via memory-updater

Delegate to the `legion:memory-updater` agent using the `Agent` tool with `run_in_background: false`.

Pass it a concise summary of this session: repo(s) touched, files changed, decisions made,
bugs found and their root causes, findings, and any plan produced. If the user typed specific
facts after the command, include those explicitly as the priority items to persist.

**Do not write to the knowledge graph yourself.** `memory-updater` owns the fixed
10-entity / 8-relation ontology, dedup, and the search-before-write rule. Surface candidate
facts; let it decide what to keep.

Filter before you surface: only pass along facts that would change a future decision or
action — when in doubt, leave it out.

Long-form content does **not** go on the graph. Investigation transcripts, audit reports,
config dumps and research notes exceed the 200-char observation cap — save those under
`docs/research/<topic>/` (research notes by whoever researched, other documents through
`legion:scribe`), and let the graph store only a ≤200-char fact plus the absolute path to that file.
