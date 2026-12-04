---
slug: market-research
phase: ideation
execution: CONDITIONAL
condition: Execute when initiative has external market positioning or build-vs-buy considerations. Skip for internal tools, bug fixes, or refactors.
lead_agent: product
support_agents: []
mode: inline
summary_confirmation: required
produces:
  - competitive-analysis
  - market-trends
  - build-vs-buy
  - market-research-questions
consumes:
  - artifact: intent-statement
    required: true
requires_stage:
  - intent-capture
scopes:
  - enterprise
  - feature
inputs: Intent statement from intent-capture stage
outputs: competitive-analysis.md, market-trends.md, build-vs-buy.md, market-research-questions.md under .legion/ideation/<slug>/
---

<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: b949aade390921aea0fcd45f90006c7fb59aabc7 -->
# Market Research & Competitive Analysis

Lead: `product`. Look at what already exists so the project builds the right thing, or buys it.

## Steps

### Step 1: Load Prior Context

- Read the intent statement from `.legion/ideation/intent-capture/`
- Note which parts of the initiative face a market or have build-vs-buy options

### Step 2: Frame the Research

Write `.legion/ideation/market-research/market-research-questions.md` listing each point below, what you found, and what you assumed where research could not settle it:
- What competing products or solutions exist?
- What are their strengths, weaknesses and pricing?
- Which industry trends or regulatory shifts matter?
- What is table-stakes and what differentiates?
- For internal initiatives: which existing tools, SaaS products or open-source alternatives exist?
- Build, buy or partner?
- How large is the audience being targeted?

The stage decides for itself and writes down what it assumed. It does not hand the user a questionnaire. Only a problem it cannot infer, a budget, a stack choice, or a security choice goes to the user, through `legion run wait "<question>"`. If you use `[Answer]:` tags, fill every one with the decided answer or a stated assumption; never leave one blank. Use web search for current facts and name the source of each one.

### Step 3: Analyze

Check for contradictions between findings and the intent. Mark anything you could not verify as an assumption.

### Step 4: Write the Artifacts

Under `.legion/ideation/market-research/` write:
- `competitive-analysis.md`
- `market-trends.md`
- `build-vs-buy.md`, with a short differentiation note

### Last Step: Finish

Show the user a one-line summary of what was decided. Then run `legion run done market-research`. Under `approvals=strict` the engine stops there for the user's approval; otherwise the run continues on its own.
