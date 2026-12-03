#!/usr/bin/env python3
"""PreToolUse guard: deploying, spending money and irreversible commands need a recorded user approval (R1),
and .legion/state.yaml changes only through `legion run` (R2, R3). `legion run ...` itself is never blocked."""
import datetime
import os
import re
import sys
from pathlib import Path

from _hooklib import run_guard

FILE_TOOLS = ("Write", "Edit", "MultiEdit", "NotebookEdit")
STATE_MESSAGE = ("The run state (.legion/state.yaml) and the user's recorded words (.legion/user-words.log) are written "
                 "only by `legion run` and Legion's hooks, never by editing them. Use `legion run done <stage>`, `next`, `wait` or `continue` instead.")
WHAT = {"deploy": "deploy", "spend": "spend money", "irreversible": "do something that can't be undone"}
PROTECTED = r"state\.yaml|user-words\.log"
# Redirects that write no file, and the commands that can neither write nor run another program.
SAFE_REDIRECT = r"\d*>>?\s*(?:&(?:\d+|-)|/dev/null|\$null|nul)(?![\w./-])"
READERS = {"cat", "type", "head", "tail", "grep", "egrep", "findstr", "ls", "dir", "wc", "diff", "jq", "echo", "cd", "pwd",
           "stat", "file", "get-content", "gc", "select-string", "sls", "get-childitem", "gci", "test-path"}


def state_file(path):
    """True when the path's last two parts are .legion/state.yaml or .legion/user-words.log, as Windows would open it (case, streams, trailing dots)."""
    names = [re.sub(r"^(.*?):.*$", r"\1", p).rstrip(". ").casefold() for p in re.split(r"[\\/]+", path)]
    return names[-2:] in ([".legion", "state.yaml"], [".legion", "user-words.log"])


def writes_state(command, approvals):
    """True when the command names the state file and is not only reading it."""
    # shortcut: a glob such as .legion/state.* or a name built from a variable gets through; the sandbox is the wall there.
    text = re.sub(r"[\"'`]", "", command).replace("\\", "/")
    if not re.search(r"\.legion\b", text, re.I) or not re.search(PROTECTED, text, re.I):
        return False
    for raw in approvals.split_command(command):
        part = re.sub(SAFE_REDIRECT, " ", re.sub(r"[\"'`]", "", raw).replace("\\", "/"), flags=re.I)
        if approvals.is_legion_run(raw):
            if re.search(r">\s*\S*(?:" + PROTECTED + r")|\btee\b", part, re.I):  # `legion run start > .legion/state.yaml`
                return True
            continue
        words = part.split()
        if re.search(PROTECTED + r"|\.legion", part, re.I) and (
                re.search(r"[>$`(){}]", part) or words and words[0].split("/")[-1].casefold().removesuffix(".exe") not in READERS):
            return True
    return False


def check(tool, args, data):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from engine import approvals, state

    if tool in FILE_TOOLS:
        path = args.get("notebook_path" if tool == "NotebookEdit" else "file_path")
        if not isinstance(path, str):
            raise ValueError("file tool call without a path")
        return STATE_MESSAGE if state_file(path) else None
    if tool in ("Bash", "PowerShell"):
        command = args.get("command")
        if not isinstance(command, str):
            raise ValueError("shell call without a command string")
        if writes_state(command, approvals):
            return STATE_MESSAGE
    needed = approvals.kinds(tool, args)
    if not needed:
        return None
    project = os.environ.get("CLAUDE_PROJECT_DIR") or (data.get("cwd") if isinstance(data.get("cwd"), str) else os.getcwd())
    try:
        run = state.load(project)
    except state.StateError:
        run = None  # a missing or broken state file means no approval
    now = datetime.datetime.now().astimezone()
    for kind in approvals.KINDS:
        if kind in needed and not approvals.allowed(run, kind, now):
            return (f"This would {WHAT[kind]}. Ask the user first, in plain words with the cost if any; when they say yes, "
                    f'record it with `legion run approve {kind} --said "<their words>"`.')
    return None


run_guard("run-guard", check)
