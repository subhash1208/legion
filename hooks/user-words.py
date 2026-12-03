#!/usr/bin/env python3
"""UserPromptSubmit hook: keeps the user's last prompts in <project>/.legion/user-words.log, so that
`legion run approve` can check an approval is in words the user really typed. Silent, and never blocks the prompt."""
import json
import os
import sys
from pathlib import Path

try:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from engine import approvals

    data = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    prompt = data.get("prompt")
    project = os.environ.get("CLAUDE_PROJECT_DIR") or data.get("cwd") or os.getcwd()
    if isinstance(prompt, str) and prompt.strip():
        approvals.record_words(project, prompt)  # does nothing without a .legion folder
except BaseException:
    pass
sys.exit(0)
