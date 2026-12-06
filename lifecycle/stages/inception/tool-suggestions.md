---
slug: tool-suggestions
phase: inception
execution: CONDITIONAL
condition: Skip when no tool in lifecycle/knowledge/tools.md fits this project's stack.
lead_agent: researcher
support_agents: []
mode: inline
produces:
  - tool-suggestions
consumes:
  - artifact: generated-skills
    required: true
requires_stage:
  - skill-generation
scopes:
  - setup
inputs: The installed skills from skill-generation and the stack from the project memory
outputs: "tool-suggestions.md under .legion/inception/tool-suggestions/"
---

# Tool Suggestions

Lead: `researcher`. Suggest the tools that fit this project's stack, and install only those the user says yes to. This stage runs inline: the conductor reads the tool catalogue and asks the user about each tool.

## Steps

### Step 1: Check Conditions

Read `lifecycle/knowledge/tools.md`. If no tool in it fits the project's stack, run `legion run skip tool-suggestions --reason "<plain reason>"`.

### Step 2: Choose the Tools

List only the tools that fit this stack. For each one, write one plain line on what it does for this project, and say where it comes from (its catalogue row and the tool's official docs). Find the install command in the tool's official docs and show it before running anything.

### Step 3: Ask Yes or No

Ask about each tool, one at a time, with `legion run wait`. The question message holds only that question, in plain words: one line on what the tool does for the user, one line on what yes installs, and that no is safe and changes nothing. Keep the source in `tool-suggestions.md`, not in the question. Show the exact install command in a separate line after the plain question ("This is what I would run: ..."), so the user sees it before approving. That one line is the only command allowed in the message; nothing else in it is a command. Any report of finished work is one plain sentence before the question, with no file names, commands or library names. When the user answers, run `legion run continue`. Keep their answer in their words.

### Step 4: Install the Approved Tools

For each tool the user said yes to, first run `legion run approve install --said "<their words>" --target <name>`, with the tool's name exactly as it is in the install command (the MCP server, the plugin, `plugin@marketplace` when the command names a marketplace, or the marketplace source). A bare name does not cover its `@marketplace` form. One approve for each tool: a yes to one tool does not cover another. Put the tool's name right after `mcp add` or `plugin install`, before any flags and without quotes. If the tool is added by editing `.mcp.json`, or needs flags before its name, record `--target config` instead. Then install the tool with the command from its official docs. A tool the user says no to is not installed and not mentioned again.

### Step 5: Write the Result

Write `tool-suggestions.md` with two sections:

- `## Suggestions`: each tool you listed, with the user's answer.
- `## Installed`: each tool you installed, with the command you ran. Write "None." when nothing was installed.

### Last Step: Finish

Show the user a one-line summary of what was installed. Then run `legion run done tool-suggestions`.
