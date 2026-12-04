#!/usr/bin/env python3
"""StopFailure hook (matcher rate_limit): a usage limit pauses a running Legion run. Output is ignored by Claude Code;
never crashes."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))


def main():
    from _hooklib import read_input
    from engine import state

    data = read_input()
    if data.get("error") != "rate_limit":
        return
    project = os.environ.get("CLAUDE_PROJECT_DIR") or (data["cwd"] if isinstance(data.get("cwd"), str) else os.getcwd())
    run = state.load(project)
    if run and run["status"] == "running":
        run.update(status="paused", paused={"reason": "usage_limit", "at": state.now()})
        state.save(project, run)


try:
    main()
except BaseException:  # the output is ignored anyway, and a traceback helps nobody
    pass
sys.exit(0)
