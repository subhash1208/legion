<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: df9643836424c1fda11ff479f2c6fab13d174812 -->
# Reviewer Protocol

Stages with a `reviewer` field get an independent review of their output before the gate. The conductor dispatches the reviewer; a stage lead never does, even in subagent mode.

## Steps

1. When the lead has written the stage's artifacts, the conductor dispatches the stage's reviewer (`solis-<reviewer>`) with the paths of those artifacts, the stage file, and the files the stage consumed. The reviewer works read-only and writes nothing.
2. The reviewer judges the work as someone who did not make it: is it complete, consistent with its inputs, implementable without guessing? Domain checks are in `lifecycle/knowledge/<reviewer>/reviewing.md` where one exists.
3. The reviewer returns a verdict (READY or NOT-READY; the code reviewer uses GREEN, RED or BLOCKED) and findings, each with severity, location, what is wrong, and what to change.
4. For NOT-READY, RED or BLOCKED, the conductor sends the lead only the Critical and Important findings and the bugs the tester found (Suggestions are listed in the stage summary, not fixed); if nothing is left to fix, the stage is finished with no recheck and no second round. Otherwise the lead fixes them, and the reviewer is dispatched again with the earlier findings. For a finding you disagree with, write the reason in the artifact and say so to the reviewer.
5. Before each review, run `solis run review <slug>`. It counts the round and refuses once `reviewer_max_iterations` rounds are used up: then stop reviewing, fix what is clear, list the unfixed findings in the stage summary, and move on to `solis run done <slug>`. A stage with no reviewer in this run has `reviewer: null` in `solis run next --json`, so there is nothing to count. If production code changed after a round (from review or test findings, even when that round was GREEN), the next round runs after the tester's recheck, with the earlier findings, the new diff and the tester's packet. When the tester runs beside the reviewer, the dispatch says so and the reviewer judges the code only.

## Severity

| Severity | Meaning | Blocks |
|---|---|---|
| Critical | Will cause failure at build or run time, or contradicts the requirements | Yes |
| Important | Real gap that will cause rework | Yes |
| Suggestion | Could be better | No |

READY means zero Critical and zero Important; the code reviewer's GREEN follows the same counts. Do not reorder or reword a reviewer's severity.

## Rules

- The reviewer never edits artifacts, tests, or code.
- A later review checks the earlier findings first (fixed or still open), then looks for new ones.
- Review findings are not a replacement for the engine gate: `solis run done` still must pass.
