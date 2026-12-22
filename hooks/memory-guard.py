#!/usr/bin/env python3
"""SessionStart hook: remind the agent to load memory first and never dump the graph."""
from _hooklib import add_context, read_input

TEXT = """\
Follow this instruction: BEFORE doing anything, run these steps in order:

## STEP 1 — Load Project Memory
Call `mcp__memory__open_nodes` with exact entity names to load known entities (project architecture, past decisions, bug fixes, entity relationships).
Call `mcp__memory__search_nodes` with short single keywords relevant to the user's request.
NEVER dump the whole knowledge graph — it destroys the context window.
If it returns relevant context, use it — never re-discover what's already known.

## STEP 2 — Steering Awareness
The project's rules and the session rules are loaded automatically. Internalize all directives (architecture, coding standards, safety boundaries).

## STEP 3 — Uncertainty Check
Before writing any code or making claims, if you are uncertain about ANY of the following, use `WebSearch` or `WebFetch` to verify:
- The correct API for the library versions the project uses
- Whether a package name or import path exists and is correct
- Best practices for a pattern you are about to implement
- Any security concern
Do NOT guess or rely solely on training data for version-specific APIs. Look it up.

## STEP 4 — Sequential Thinking
Use `mcp__sequential-thinking__sequentialthinking` to plan your approach BEFORE writing any code or producing output. Consider every edge case, verify all dependencies.
For bug investigation with multiple possible root causes: use branching. Create one branch per hypothesis, trace each independently, then converge on the confirmed root cause.

## STEP 5 — Memory Save After Every Task (only when the mcp__memory tools are listed)
When those tools are listed, this step is NOT optional. You MUST run it after EVERY response that involves code changes, discoveries, or decisions.

After completing the user's request, always do ALL of the following that apply:

### 5a-PRE — Search-first write rule (reuse exact entity name)
BEFORE any write, call `search_nodes` with concept / mechanism / code-area keywords. Judge results by RELEVANCE, not exact string match — a relevant concept entity usually already exists even if its name is not what you would guess.
- Relevant entity exists -> `add_observations` using that entity's EXACT returned name. Do NOT create a near-duplicate.
- No relevant entity -> `create_entities` named by concept/mechanism/code-area (never a ticket ID), then `create_relations`.
- WHY: create_entities on an existing name is silently ignored (observations dropped); add_observations on a wrong name throws "Entity not found".

### 5a — Save new facts (ALWAYS check these)
Ask yourself: did this task produce any of the following?
- A new file, component, agent, or service created → `add_observations` to architecture entity
- A stack change, package installed, config changed → `add_observations` to dev-setup entity
- A design decision made → `add_observations` to decisions entity
- A bug found and fixed → `add_observations` with root cause and lesson learned
- A genuinely new concept (search_nodes found nothing relevant) → call `create_entities`
If YES: prefer `add_observations` on the matched entity; use `create_entities` only when search found nothing relevant.

### 5b — Wire relations
If you created a new entity, always connect it with `create_relations`.
Never leave a new entity as an isolated node.

### 5c — Correct outdated facts
If you discover an observation is wrong or outdated, call `delete_observations` to remove it, then `add_observations` with the corrected fact.

### 5d — When to skip
Only skip Step 5 if the entire interaction was purely informational with zero decisions, zero code changes, and zero new facts. If in doubt, save it.

## Memory MCP Tools Reference
- `search_nodes` — Find entities by keyword query
- `open_nodes` — Load specific known entities by name (use when you know the entity name)
- `create_entities` — Create new entity (file, service, feature, rule, decision)
- `add_observations` — Add new facts to an existing entity
- `create_relations` — Connect two entities with a relation
- `delete_observations` — Remove outdated or incorrect facts from an entity
- `delete_entities` — Remove obsolete entities entirely
- `delete_relations` — Remove incorrect connections between entities
"""

try:
    read_input()
    add_context("SessionStart", TEXT)
except Exception:
    pass
