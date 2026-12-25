---
name: settings
description: "Shows and changes Legion's settings: the agent's name, how to address the user, Claude plan, lite mode, approval stops, first project and the security mode; also updates Legion. Use when the user runs /legion:settings, asks to change one of these, or asks to update Legion. Tightening security works from chat; loosening is only possible from the user's own terminal."
---

# Legion settings

1. Show the current state in plain words, from `legion profile`, `legion security` and (if they ask about speed)
   `legion machine`.
2. Ask what they want to change, one thing at a time, and save it:
   - names (`agent_name`, `user_name`), address, plan, approvals, lite mode, project: `legion profile set <name>=<value>`, for example
     `legion profile set plan=max` or `legion profile set lite=no`. After a plan change, run `legion apply` so the
     agents use the right models, and tell them the line it prints.
   - security, **stricter** (for example automatic to manual): run `legion security <mode>`. For one project only, add
     `--project <folder>` (stricter only).
   - security, **looser**: say plainly that this can only be done by them, in their own terminal, by typing
     `legion security <mode>` (it asks them to type yes). Explain why in one sentence: so text Claude reads can
     never talk it into loosening their security. If they are away from the computer, a remote desktop app lets them
     reach its terminal.
3. After any change, if memory tools exist, ask the `legion-memory-updater` agent to update that one fact in memory.
4. Never edit settings files or Legion's folder directly, and never ask for passwords or keys.
5. To carry these answers into Claude Code cloud sessions, you may run `legion cloud` for them and show the script it prints; they paste it into the environment themselves (see docs/cloud.md).
6. When the user asks to update Legion, run `legion update` with the longest command timeout (600000 ms), pass on
   Legion's question to them, and afterwards tell them to type /reload-plugins or start a new chat. If the command
   refuses, pass on its reason.
