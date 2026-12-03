<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: 6bffa2c4ec5da322e691dfb75b13c47d6ca4e483 -->
# Summary Protocol

Every stage ends with a short summary, shown when `legion run done <slug>` passes.

## Shape

One line, plain English: `<Stage name>: <what now exists>. <One decision or risk worth knowing.>`

Example: `Requirements analysis: 14 requirements, 3 non-functional targets written to .legion/inception/requirements-analysis/requirements.md. Assumed email-only login; say so if that is wrong.`

## Rules

- Name the files, not the process. The user does not need to hear which agents ran.
- State assumptions the stage made, since stages decide rather than ask.
- Flag anything the user must act on: a pending approval, a failed check, a reviewer finding left unfixed after the iteration limit.
- Under approvals=strict, add the question the user is being asked to confirm. Under other profiles, do not ask anything; continue with `legion run next`.
- At the end of the whole run, give one overall summary: what was built, where it lives, what was skipped and why (`legion run status` lists skipped stages), and what is left for the user.
