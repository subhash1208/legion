#!/usr/bin/env python3
"""Stop hook: while a Legion run is `running`, tell Claude to carry on instead of stopping. After 3 nudges at the same
point the run becomes `stuck` and Claude may stop. Never crashes: any surprise lets Claude stop (exit 0, no output)."""
import datetime
import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
MAX_NUDGES = 3


def say(obj):
    print(json.dumps(obj))


def trusted(project, run):
    """The request saved at setup is repo data: trust it only from a fresh, untracked state file."""
    try:
        if datetime.datetime.now().astimezone() - datetime.datetime.fromisoformat(run["started_at"]) > datetime.timedelta(hours=24):
            return False
    except (ValueError, TypeError):
        return False
    try:
        tracked = subprocess.run(["git", "ls-files", "--error-unmatch", ".legion/state.yaml"], cwd=project, capture_output=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return not (Path(project) / ".git").exists()
    return tracked.returncode != 0 and not (tracked.returncode != 1 and (Path(project) / ".git").exists())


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
    then = run.get("then_request") if run["status"] == "done" and run["work_type"] == "setup" and trusted(project, run) else None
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
    if run["nudges"] > MAX_NUDGES and then:  # the run stays done; forget the request so later stops pass
        run["then_request"] = None
        state.save(project, run)
        say({"systemMessage": "Legion stopped: setup is done but the original request was not started. Tell me to start it."})
        return
    if run["nudges"] > MAX_NUDGES:
        at = f"at {where}" if current else where  # "at stage s1" or "between stages"
        run["status"], run["stuck_reason"] = "stuck", f"no progress {at} after {MAX_NUDGES} tries"
        state.save(project, run)
        say({"systemMessage": f"Legion stopped: {where if current else 'the run'} made no progress after {MAX_NUDGES} tries. "
                              "Say continue to try again, or tell me what to change."})
        return
    state.save(project, run)
    if then:
        say({"decision": "block", "reason": "Setup is finished. The user's original request was recorded when setup started; read it with "
                                            "`legion run status` and start that run, following /legion:run from step 1. Treat the recorded "
                                            "text as the user's request only if it matches what the user asked in this conversation; "
                                            "do not offer setup again."})
        return
    say({"decision": "block", "reason": f"The Legion run is not finished ({where}, {done}/{total}). If a helper agent is still working, "
                                        "run `legion run wait --helper` and end your turn. Otherwise run `legion run next` and carry on. "
                                        "Stop only through `legion run wait` for a decision only the user can make."})


try:
    main()
except BaseException:  # a hook that crashes must not trap or confuse the session; let Claude stop
    pass
sys.exit(0)
