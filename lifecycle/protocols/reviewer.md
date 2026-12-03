<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: df9643836424c1fda11ff479f2c6fab13d174812 -->
# Reviewer Protocol

Stages with a `reviewer` field get an independent review of their output before the gate. The conductor dispatches the reviewer; a stage lead never does, even in subagent mode.

## Steps

1. When the lead has written the stage's artifacts, the conductor dispatches the stage's reviewer (`legion-<reviewer>`) with the paths of those artifacts, the stage file, and the files the stage consumed. The reviewer works read-only and writes nothing.
2. The reviewer judges the work as someone who did not make it: is it complete, consistent with its inputs, implementable without guessing? Domain checks are in `lifecycle/knowledge/<reviewer>/reviewing.md` where one exists.
3. The reviewer returns a verdict (READY or NOT-READY; the code reviewer uses GREEN, RED or BLOCKED) and findings, each with severity, location, what is wrong, and what to change.
4. For NOT-READY, RED or BLOCKED, the conductor has the lead fix every Critical finding and every Major one that is clearly right, then dispatches the reviewer again with the earlier findings. For a finding you disagree with, write the reason in the artifact and say so to the reviewer.
5. Repeat up to `reviewer_max_iterations` reviews in total. After the last one, stop reviewing. Fix what you can, list the unfixed findings in the stage summary, and move on to `legion run done <slug>`.

## Severity

| Severity | Meaning | Blocks |
|---|---|---|
| Critical | Will cause failure at build or run time, or contradicts the requirements | Yes |
| Major | Real gap that will cause rework | Yes if more than two |
| Minor | Could be better | No |

READY means zero Critical and at most two Major; the code reviewer's GREEN follows the same Critical and Major counts. Do not reorder or reword a reviewer's severity.

## Rules

- The reviewer never edits artifacts, tests, or code.
- A later review checks the earlier findings first (fixed or still open), then looks for new ones.
- Review findings are not a replacement for the engine gate: `legion run done` still must pass.
