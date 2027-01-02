---
name: deploy
description: "Puts this project on the internet, but only with the user's own yes at each step. Use when the user runs /solis:deploy, asks to go live or publish the project, asks to go live later, or to put an earlier build online."
---

# Go live

You start the deploy run; the `solis run` engine keeps the state. Talk in plain words, short sentences, no jargon.
If the user seems unsure about any question, point them to `/solis:explain`.

Tell the user plainly that nothing goes live without their yes; never ask for keys or passwords; the user runs login commands themselves. Tell the user the one line each stage produces.

1. Run `solis run status`; stop if a run is active (not finished). Tell the user which run it is, and offer to
   continue it with `/solis:run`. Do not start a second run.
2. Otherwise, run `solis setup status --json`. If `set_up` is false, ask the setup question in `/solis:run` step 1. On a yes, run `/solis:setup-project` with "Put this project on the internet" as the user's words, and stop here: the deploy run starts after setup. On a no, go on to step 3 for this run only.
3. Run `solis run start --work-type deploy --request "Put this project on the internet"`, with `--without-setup` after a no.
4. Then follow `/solis:run` from its loop step until the deploy run is done.
