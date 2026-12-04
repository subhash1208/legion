#!/usr/bin/env python3
"""UserPromptSubmit hook: keeps the user's last prompts in <LEGION_HOME>/user-words/<project hash>.log, outside the
project, so that `legion run approve` can check an approval is in words the user really typed. Silent, and never
blocks the prompt."""
import json
import os
import sys
from pathlib import Path

try:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from engine import approvals, state

    data = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    prompt = data.get("prompt")
    cwd = data.get("cwd") if isinstance(data.get("cwd"), str) else None
    if isinstance(prompt, str) and prompt.strip():
        approvals.record_words(state.find_project(os.environ, cwd), prompt)
except BaseException:
    pass
sys.exit(0)
