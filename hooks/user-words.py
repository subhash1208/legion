#!/usr/bin/env python3
"""UserPromptSubmit hook: keeps the user's last prompts in <LEGION_HOME>/user-words/<project hash>.log, outside the
project, so that `legion run approve` can check an approval is in words the user really typed. Silent, and never
blocks the prompt. Reports from background agents and messages relayed from other sessions are not the user's words,
so they are not kept. A scheduled task's prompt cannot be told apart here, so it is still kept."""
import json
import os
import sys
from pathlib import Path

HAND_OFF = ("<task-notification", "<relay", "<session-context", "<cross-session")  # other agents' and sessions' messages
HAND_BACK = "[Subagent hand-back]"


def own_words(prompt):
    """The part of a prompt the user typed, or None: a project thread keeps only its message, and other senders keep nothing."""
    prompt = _chat_yes.without_notes(prompt)
    head = prompt.lstrip()
    if head.startswith(HAND_OFF) or HAND_BACK in prompt:
        return None
    if head.startswith("<wake"):
        return _chat_yes.trigger_body(prompt)
    return prompt


try:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import _chat_yes
    from engine import approvals, state

    data = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    prompt = data.get("prompt")
    cwd = data.get("cwd") if isinstance(data.get("cwd"), str) else None
    if isinstance(prompt, str) and prompt.strip():
        words = own_words(prompt)
        if words and words.strip():
            approvals.record_words(state.find_project(os.environ, cwd), words)
except BaseException:
    pass
sys.exit(0)
