---
name: settings
description: "Shows and changes Solis's settings: the agent's name, how to address the user, Claude plan, lite mode, approval stops, first project and the security mode; also updates Solis. Use when the user runs /solis:settings, asks to change one of these, or asks to update Solis. Tightening security works from chat; loosening is only possible from the user's own terminal."
---

# Solis settings

1. Show the current state in plain words, from `solis profile`, `solis security` and (if they ask about speed)
   `solis machine`.
2. Ask what they want to change, one thing at a time, and save it:
   - names (`agent_name`, `user_name`), address, plan, approvals, lite mode, project, and watch (`yes` opens a browser window
     you can watch when Solis tests an app, `no` keeps it hidden): `solis profile set <name>=<value>`, for example
     `solis profile set plan=max` or `solis profile set watch=yes`. After a plan change, run `solis apply` so the
     agents use the right models, and tell them the line it prints.
   - security, **stricter** (for example automatic to manual): run `solis security <mode>`. For one project only, add
     `--project <folder>` (stricter only).
   - security, **looser**: say plainly that this can only be done by them, in their own terminal, by typing
     `solis security <mode>` (it asks them to type yes). Explain why in one sentence: so text Claude reads can
     never talk it into loosening their security. If they are away from the computer, a remote desktop app lets them
     reach its terminal.
3. After any change, if memory tools exist, ask the `solis-memory-updater` agent to update that one fact in memory.
4. Never edit settings files or Solis's folder directly, and never ask for passwords or keys.
5. To carry these answers into Claude Code cloud sessions, you may run `solis cloud` for them and show the script it prints; they paste it into the environment themselves (see docs/cloud.md).
6. When the user asks to update Solis, run `solis update` with the longest command timeout (600000 ms), pass on
   Solis's question to them, and afterwards tell them to type /reload-plugins or start a new chat. If the command
   refuses, pass on its reason.
