<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: 2d695a98dfe7e4fedcb3a440de9fe2ae59687e04 -->
# Loopback Protocol

A loopback sends the run back to an earlier stage because something found later shows that stage's output is wrong or incomplete. Typical triggers: tests exposing a design flaw, a reviewer finding that cannot be fixed in the current stage, the user changing a requirement.

## Steps

1. Name the stage that owns the problem and the reason in a sentence.
2. Run `solis run reopen <slug> --reason "<why>"`. That stage and every later one go back to pending. Earlier stages stay done.
3. Run `solis run next`. The reopened stage starts again as the active stage.
4. Revise the existing artifacts in `.solis/<phase>/<slug>/`; do not start from a blank page. Record what changed and why in the artifact so later stages see it.
5. Pass the gate again with `solis run done <slug>`, then continue stage by stage. Stages that were pending again redo their work against the revised input.

## Choosing where to loop back

Go to the earliest stage whose output is actually wrong, not the one where the symptom showed. A failing test caused by a missing requirement goes back to requirements, not code generation. If the fix is small and local to the current stage, fix it there and do not reopen anything.

Construction runs once for the whole project, so a loopback into construction reopens its stages once and redoes them for the whole project, splitting work by unit inside the stage if useful.

## Limits

The engine refuses a reopen after 3 send-backs of a stage. Then ask the user with `solis run wait "<question>"`, run `solis run continue` after the answer, and on a yes run the reopen again.
