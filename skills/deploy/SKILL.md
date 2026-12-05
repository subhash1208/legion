---
name: deploy
description: "Puts this project on the internet, but only with the user's own yes at each step. Use when the user runs /legion:deploy, asks to go live or publish the project, or says yes to the offer to go live after a run."
---

# Go live

You start the deploy run; the `legion run` engine keeps the state. Talk in plain words, short sentences, no jargon.
If the user seems unsure about any question, point them to `/legion:explain`.

1. Run `legion run status`; stop if a run is active (not finished). Tell the user which run it is, and offer to
   continue it with `/legion:run`. Do not start a second run.
2. Otherwise run `legion run start --work-type deploy --request "Put this project on the internet"`.
3. Then follow `/legion:run` from its loop step until the deploy run is done.

Tell the user plainly that nothing goes live without their yes. The user types their own logins and keys; you never
ask for them, and you never type them. Tell the user the one line each stage produces.
