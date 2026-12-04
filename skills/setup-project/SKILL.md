---
name: setup-project
description: "Studies this project once and writes its Legion skills: the house style, the rules the team already follows, and the safety practice for its stack. Use when the user runs /legion:setup-project, says yes to the offer to set this project up for Legion, or asks to set up or tune the project's skills."
---

# Set up this project for Legion

You start the setup run; the `legion run` engine keeps the state. Talk in plain words, short sentences, no jargon.
If the user seems unsure about any question, point them to `/legion:explain`.

1. Run `legion run status`; stop if a run is active (not finished). Tell the user which run it is, and offer to
   continue it with `/legion:run`. Do not start a second run.
2. Otherwise run `legion run start --work-type setup --request "Set up this project"`.
3. Then follow `/legion:run` from its loop step until the setup run is done.

Tell the user the one line each stage produces. When the run asks to install the skills it drafted, ask yes or no
in plain words, then run `legion setup install-skills --answer yes` or `--answer no` with the user's answer.
