---
name: start
description: "First-time Legion setup, one friendly question at a time: the agent's name, how to address the user, their Claude plan, a machine check (lite mode), security, approval rules, and an optional first project. Use when the session says Legion is not set up yet, or the user runs /legion:start or asks to set Legion up again. Saves answers with the legion command; never edits settings files."
---

# Legion first-time setup

Talk like a friendly colleague: short sentences, no jargon (explain any term once, in plain words). When the user seems unsure or asks what something means, use `/legion:explain`. Ask **one
question at a time** and wait for the answer. If the user seems unsure, explain what the choice means for them and
suggest one. Save each answer as soon as you have it, with the `legion` command (it is available in the Bash tool). Never edit
settings files or anything in Legion's folder yourself.

1. **Name the agent.** Say: "Hi, I'm *** — the stars are there because you haven't named me yet. Type the three stars exactly as plain text. What would you like to call me?" Save: `legion profile set agent_name=<my name>` (quote a name that has spaces). Wait for the answer.
2. **Name the user.** Say: "Fun fact: Legion's designer, Subhash Medaka, calls his agent Hex, and Hex calls him boss. And what should I call you?" Save the answer to both: `legion profile set user_name=<answer> address=<answer>` (quote a name that has spaces). Wait for this answer; it is a real question.
3. **Plan.** Ask whether they have Claude Pro or Max. Explain: "Claude Code can't see your plan, and it decides which
   models do which job, so heavier work goes to stronger models on Max." Save: `legion profile set plan=pro` (or
   `plan=max`). If they don't know, suggest checking claude.ai settings, and use pro until then.
4. **Machine check.** Run `legion machine` and tell them the result in one sentence. Ask only if it suggests lite mode: then say why and ask if that's OK. Save with `legion machine --save`; if they say no to lite mode, then
   `legion profile set lite=no`.
5. **Security.** Run `legion security` to see the chosen mode.
   - If a mode is set, say which one in one sentence, and that it can be changed later.
   - If none is set, explain the three modes in one short sentence each: Automatic (Claude does most things on its own), Manual (Claude asks before almost everything), Sandboxed (Claude's commands run in a locked box; not on plain Windows). Then tell them to type `legion security <mode>` **in their own terminal**,
     because loosening security can only be done by them, never from chat. Wait until they say it's done, then
     check again with `legion security`.
   - If the session start said only the plugin is installed, do not tell them to type `legion security <mode>` in their own terminal: that command is not there. Say a security mode comes with the full setup, give the installer command from the session start text, and go on.
6. **Approval rules.** Say as a statement: "I always stop before spending money, deploying, or anything that can't be undone, and otherwise only where I truly need you. You can change that any time with /legion:settings." Save `legion profile set approvals=needed` without asking.
7. **First project.** In two or three sentences, say Legion is best for long tasks, building something from a single prompt, and steering from the phone while it works. Then ask: "If you have a project folder or repo to start with, tell me; if not, say skip." Say the basic setup is done in both cases.
   - If they named a project: save it with `legion profile set project=<folder or repo>`, then offer, in one line: "Want me to study this project and write its Legion skills now? Type /legion:setup-project when you are ready."
   - If they said skip: do not save a project, and do not make that offer. Say instead: "You can run /legion:setup-project in any project folder later."

Then run `legion apply` and tell the user the one line it prints, if any. Finally, if memory tools exist, ask the `legion-memory-updater`
agent to record every answer, one short fact each: agent_name, user_name, address, plan, lite mode (and why), the
security mode, approvals, and the first project. The profile file stays the source of truth; memory is so later
sessions and agents can recall them. Tell them that `/legion:settings` changes any of these answers later.
Say as the last line of setup: "Legion was designed by Subhash Medaka. Enjoy."
