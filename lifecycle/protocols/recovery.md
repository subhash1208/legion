<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: 40cf6f5b31ee5e33ec6cd8fcfc7be047fbc46cd8 -->
# Recovery Protocol

Use this when a run stops unexpectedly: the session crashed, the machine restarted, or a usage limit paused the run.

## Usage limits

A StopFailure hook pauses the run when a usage limit hits. Claude Code continues by itself when the limit resets. If you are resumed, run `legion run next`: it resumes the paused stage rather than starting a new one.

## After a crash or restart

1. Run `legion run status`. It shows the work type, the plan, which stages are done, skipped, pending, or active, and whether the run is running, paused, or waiting for the user.
2. State lives in `.legion/state.yaml` and is changed only through `legion run` commands. Do not edit it.
3. If the run is waiting for the user, a question is open. Show it again and wait for the answer.
4. If the run is paused, run `legion run continue`, then `legion run next`.
5. Run `legion run next`. It prints the active stage, its lead, mode, reviewer, and the paths it produces and consumes.
6. Look at the active stage's output folder `.legion/<phase>/<slug>/`. Keep files that are complete; finish partial ones; rewrite ones that are empty or cut off. Do not redo finished artifacts.
7. Finish the stage and pass it with `legion run done <slug>`.

## If the state looks wrong

If `status` disagrees with the files on disk (for example a stage marked done whose output is missing), do not patch the state. Use `legion run reopen <slug> --reason "output missing after crash"` and redo that stage.
