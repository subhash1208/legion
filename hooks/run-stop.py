#!/usr/bin/env python3
"""Stop hook: while a Legion run is `running`, tell Claude to carry on instead of stopping. After 3 nudges at the same
point the run becomes `stuck` and Claude may stop. Never crashes: any surprise lets Claude stop (exit 0, no output)."""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
MAX_NUDGES = 3


def say(obj):
    print(json.dumps(obj))


def main():
    from _hooklib import read_input
    from engine import state

    data = read_input()
    project = os.environ.get("CLAUDE_PROJECT_DIR") or (data["cwd"] if isinstance(data.get("cwd"), str) else os.getcwd())
    try:
        run = state.load(project)
    except state.StateError:
        say({"systemMessage": "Legion's run file could not be read; run legion run status."})
        return
    if not run:
        return
    then = run.get("then_request") if run["status"] == "done" and run["work_type"] == "setup" else None
    if run["status"] != "running" and not then:
        return
    done = sum(s["status"] in ("done", "skipped") for s in run["stages"])
    total = len(run["stages"])
    current = run["current"]
    mark = f"{current or 'none'}:{done}"
    if data.get("stop_hook_active") is True and mark == run["progress_mark"]:
        run["nudges"] += 1
    else:
        run["nudges"], run["progress_mark"] = 1, mark
    where = f"stage {current}" if current else "between stages"
    if run["nudges"] > MAX_NUDGES and then:  # the run stays done; just let Claude stop
        say({"systemMessage": f"Legion stopped: setup is done but the original request was not started. Tell me to start it: {then}"})
        return
    if run["nudges"] > MAX_NUDGES:
        run["status"] = "stuck"
        state.save(project, run)
        say({"systemMessage": f"Legion stopped: {where if current else 'the run'} made no progress after {MAX_NUDGES} tries. "
                              "Say continue to try again, or tell me what to change."})
        return
    state.save(project, run)
    if then:
        say({"decision": "block", "reason": f"Setup is finished. Now start the run for the user's original request: {then}. "
                                            "Follow /legion:run from step 1 and do not offer setup again."})
        return
    say({"decision": "block", "reason": f"The Legion run is not finished ({where}, {done}/{total}). Run `legion run next` and carry on. "
                                        "Stop only through `legion run wait` for a decision only the user can make."})


try:
    main()
except BaseException:  # a hook that crashes must not trap or confuse the session; let Claude stop
    pass
sys.exit(0)
