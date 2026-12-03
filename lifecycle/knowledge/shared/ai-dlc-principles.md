<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: a2caffca2f84d07d8749cbb7e2121c85cf43cbd6 -->
# AI-DLC Methodology Principles

## Design Principle: Small Mob, Broad Agents

AI-DLC is built on the mob model — a small cross-functional group moving fast together. The agents mirror that. Rather than dozens of narrow specialists (which recreates waterfall handoff chains), we define broadly capable agents that each participate across multiple stages and phases, just as a real architect or developer would in a mob session.

Each agent carries context across stages because they are present throughout. This eliminates handoffs, reduces coordination overhead, and keeps the process agile.

## Core Principles

1. **User decides, AI executes** — The user can review, revise, or override any decision. Under strict approvals every stage stops for them; spending, deploying and anything irreversible always need their approval.
2. **Adaptive depth** — Simple projects skip heavyweight stages. Complex projects get full coverage. The workflow adapts to project needs.
3. **Traceable artifacts** — Every stage produces versioned markdown documents in `.legion/<phase>/<slug>/`, creating a complete decision record.
4. **Multi-role expertise** — Each stage is guided by domain-expert agent personas to ensure appropriate depth.
5. **No emergent behavior** — Agents follow prescribed protocols. Stage order, gates, and state transitions are fixed by `legion run`.
6. **Decide and record** — Stages choose sensibly and write their assumptions into the artifact; only the problem, budget, stack approval and security choices go to the user.
7. **Contradiction detection** — Cross-check all answers for scope mismatches, risk mismatches, and technology conflicts.

## Five-Phase Structure

| Phase | Purpose | Key Outcome |
|-------|---------|-------------|
| **INITIALIZATION** | Bootstrap — workspace scan and scaffold | Configured workspace ready for workflow |
| **IDEATION** | Validate the initiative — intent, market, feasibility, scope, team | Approved initiative brief |
| **INCEPTION** | Elaborate — requirements, stories, design, architecture, units, delivery plan | Detailed execution plan |
| **CONSTRUCTION** | Build — functional design, NFRs, infrastructure, code, tests, CI | Working tested code |
| **OPERATION** | Deploy & operate — pipelines, environments, observability, incidents, feedback | Production system with monitoring |

## Scope System

Not every task requires every stage. The work type (feature, bugfix, poc and so on) decides which stages run, and `legion run status` shows the plan.
