<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: ce31dcba5bcc596cd840ef9cf22c54f3790b6a34 -->
# Checkpoint Protocol

A checkpoint is the moment a stage ends: the summary and, when the profile says approvals=strict, a stop for the user. The engine owns the gate; you follow these steps.

1. Write every file the stage `produces` to `.legion/<phase>/<slug>/<artifact>.md`. Fill every `[Answer]:`, keep the template's `##` headings, and leave no TODO/TBD/FIXME/XXX outside code.
2. Run `legion run done <slug>`. It checks the files above. If it reports a problem, fix that and run it again. Do not tell the user the stage is done before it passes.
3. Show a one-line summary: what the stage produced and the one decision the user is most likely to care about. Nothing longer.
4. Under approvals=strict, `legion run done` then waits for the user. Present the summary, wait for their answer, and act on it: approval lets the run continue; a change request means fixing the artifact and running `legion run done <slug>` again; a request to go back means `legion run reopen` (see the loopback protocol).
5. Under any other profile, do not stop. Run `legion run next` and carry on.

Under approvals=strict the run stops after every stage, whatever the stage's `summary_confirmation` value (the engine does not read that key). Spending money, deploying, and anything irreversible are separate: they always need `legion run approve <deploy|spend|irreversible> --said "<user's words>"`, whatever the profile.
