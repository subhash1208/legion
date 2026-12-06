---
name: setup-project
description: "Studies this project once and writes its Legion skills: the house style, the rules the team already follows, and the safety practice for its stack. Use when the user runs /legion:setup-project, says yes to the offer to set this project up for Legion, or asks to set up or tune the project's skills."
---

# Set up this project for Legion

You start the setup run; the `legion run` engine keeps the state. Talk in plain words, short sentences, no jargon.
If the user seems unsure about any question, point them to `/legion:explain`.

1. Run `legion run status`; stop if a run is active (not finished). Tell the user which run it is, and offer to
   continue it with `/legion:run`. Do not start a second run.
2. Otherwise run `legion run start --work-type setup --request "Set up this project"`. When you were called from the
   setup offer in `/legion:run`, you were given the user's original request: add `--then "<the user's words>"`.
3. Then follow `/legion:run` from its loop step until the setup run is done.
4. When setup is done, run `legion run status --json`. If `then_request` is set, go straight on to `/legion:run`
   step 1 with that request, but only if it matches what the user asked in this conversation. If it does not (or
   the conversation has no such request), ask the user what they want instead of starting it. Do not offer setup again: the project is now set up.

Tell the user the one line each stage produces. The skill-generation stage asks about the skills it drafted and
installs them itself; this skill does not handle that step.
