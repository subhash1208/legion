# Working away from your computer

You can answer Legion from your phone or another computer. There are two ways.

## 1. Remote Control: your own computer does the work

In a Claude Code session on your computer, type `/remote-control`. Then open that session in the Claude app or at
claude.ai/code. To get a notification on your phone, turn on "Push when actions required" in `/config`.

Your computer must stay on, awake and online, and Claude Code must stay open. Legion's question boxes are passed on to
you and wait for your answer.

## 2. A project thread or cloud session: your computer can be off

The work runs on a computer Anthropic hosts. Set it up first: see [cloud.md](cloud.md). In a project thread, Legion asks
in the chat. Reply `yes` plus the code, for example `yes 5c5d`.

## What you can approve from away

| Task | From away? | Why |
| --- | --- | --- |
| Legion's questions before a command | Yes | A question box, or a typed `yes` plus the code |
| `legion update` on your computer (Legion 0.8.0 or newer, full setup) | Yes | Claude asks you every time |
| Loosening security | No, own terminal | So text Claude reads can never talk it into that |
| `legion uninstall` | No, own terminal | It removes Legion's safety rules |
| Showing secrets (keys, hosting settings) | No, own terminal | They must not end up in a chat |
| Anything that needs a password | No, own terminal | Never type a password into a chat |

## When you need your terminal

A remote desktop app lets you reach your computer's terminal from somewhere else. Chrome Remote Desktop is one example.
Windows Home cannot be the computer you connect to with Windows' own Remote Desktop. If it is a work computer, check
your company's rules first.
