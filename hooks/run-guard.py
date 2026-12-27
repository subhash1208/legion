#!/usr/bin/env python3
"""PreToolUse guard: deploying, spending money and irreversible commands need a recorded user approval (R1),
and .solis/state.yaml changes only through `solis run` (R2, R3). `solis run ...` itself is never blocked."""
import datetime
import os
import re
import sys
from pathlib import Path

from _hooklib import Ask, run_guard, shell_command

FILE_TOOLS = ("Write", "Edit", "MultiEdit", "NotebookEdit")
STATE_MESSAGE = ("The run state (.solis/state.yaml) is written only by `solis run`, never by editing it. "
                 "Use `solis run done <stage>`, `next`, `wait` or `continue` instead.")
WHAT = {"deploy": "deploy", "spend": "spend money", "irreversible": "do something that can't be undone",
        "install": "install a plugin or MCP server"}
UNKNOWN_INSTALL = ("I can't tell which tool this installs, so Solis is asking you. (Naming the tool right after `mcp add` or "
                   "`plugin install`, before any flags and without quotes, lets Solis check it.)")
TOO_LONG = ("Solis cannot check this command: it is too long, its command is hidden in a variable, or it has an open quote, "
            "substitution or brace, or an unmatched quote such as an apostrophe. So it is asking you.")
OVER_BUDGET = "This command is too long for Solis to check, so it is asking you."
SECRET = ("This command would print secret values into the chat, so it is blocked. If you really want to see them, ask the "
          "user to run it themselves by typing `! <the command>` in the prompt, or in their own terminal.")
PROTECTED = r"state\.yaml"
# The commands that can neither write nor run another program.
READERS = {"cat", "type", "head", "tail", "grep", "egrep", "findstr", "ls", "dir", "wc", "diff", "jq", "echo", "cd", "pwd",
           "stat", "file", "get-content", "gc", "select-string", "sls", "get-childitem", "gci", "test-path"}


def state_file(path, approvals):
    """True when the path's last two parts are .solis/state.yaml or .legion/state.yaml, as Windows would open it (case, streams, trailing dots)."""
    names = [approvals.win_name(p) for p in re.split(r"[\\/]+", path)]
    return names[-2:] in ([".solis", "state.yaml"], [".legion", "state.yaml"])


def writes_state(command, approvals):
    """True when the command writes the state file under any spelling: as typed, with continuations joined by a space or
    by nothing, with escaped letters dropped (`st\\ate.yaml`), and with `.solis\\` kept as the Windows separator it is."""
    variants = {command}
    for glue in (" ", ""):
        joined = re.sub(r"(?:\\|`)\r?\n", glue, command)
        variants |= {approvals.normalise(joined), approvals.normalise(re.sub(r"(\.(?:solis|legion))\\", r"\1/", joined))}
    return any(_writes_state_in(v, approvals) for v in variants)


def _writes_state_in(command, approvals):
    """True when the command names the state file and is not only reading it."""
    # shortcut: a glob such as .solis/state.* or a name built from a variable gets through; the sandbox is the wall there.
    text = re.sub(r"[\"'`]", "", command).replace("\\", "/")
    if not re.search(r"\.(?:solis|legion)\b", text, re.I) or not re.search(PROTECTED, text, re.I):
        return False
    for raw in approvals.split_command(command):
        part = re.sub(approvals.SAFE_REDIRECT, " ", re.sub(r"[\"'`]", "", raw).replace("\\", "/"), flags=re.I)
        if approvals.is_solis_run(raw):
            # `solis run start > .solis/state.yaml`; a tee inside quotes is only text (--request "a tee shirt shop")
            if re.search(r">\s*\S*(?:" + PROTECTED + r")", part, re.I) or re.search(
                    r"\btee\b", re.sub(r"'[^']*'|\"[^\"]*\"", "", raw), re.I):
                return True
            continue
        words = part.split()
        if re.search(PROTECTED + r"|\.(?:solis|legion)", part, re.I) and (
                re.search(r"[>$`(){}]", part) or words and words[0].split("/")[-1].casefold().removesuffix(".exe") not in READERS):
            return True
    return False


def check(tool, args, data):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from engine import approvals, shell_words, state

    if tool in FILE_TOOLS:
        path = args.get("notebook_path" if tool == "NotebookEdit" else "file_path")
        if not isinstance(path, str):
            raise ValueError("file tool call without a path")
        if state_file(path, approvals):
            return STATE_MESSAGE
    if tool in ("Bash", "PowerShell", "Monitor"):
        command = shell_command(tool, args)
        if tool == "Bash" and "<<" in command:  # a command that only writes text to a file runs nothing of that text
            command = shell_words.without_written_text(command)
            args = {**args, "command": command}
        def reading():
            return writes_state(command, approvals)  # an open quote raises Unclear: under_each_dialect says so
        found = approvals.under_each_dialect(reading, tool)
        if True in found:
            return STATE_MESSAGE
        if None in found:  # no recorded yes can make an unchecked command safe: ask the user
            return Ask(TOO_LONG)
    needed = approvals.kinds(tool, args)
    if not needed:
        return None
    if isinstance(needed, approvals.Unchecked):  # no recorded yes can make an unchecked command safe: ask the user
        return Ask(TOO_LONG)
    if "secret" in needed:  # no yes of the user's can allow Claude to print secret values
        return SECRET
    project = os.environ.get("CLAUDE_PROJECT_DIR") or (data.get("cwd") if isinstance(data.get("cwd"), str) else os.getcwd())
    try:
        run = state.load(project)
    except state.StateError:
        run = None  # a missing or broken state file means no approval
    now = datetime.datetime.now().astimezone()
    for kind in approvals.KINDS:
        if kind not in needed:
            continue
        # an install is approved per tool; one whose tool cannot be named needs an approval for `config`
        shell = tool in ("Bash", "PowerShell", "Monitor")
        targets = (approvals.install_targets(shell_command(tool, args), tool=tool) if kind == "install" and shell else []) or [None]
        if isinstance(targets, approvals.UncheckedTargets):  # out of checking budget, not an unknown tool
            return Ask(OVER_BUDGET)
        for target in targets:
            if approvals.allowed(run, kind, now, target):
                continue
            if kind == "install" and not target:
                return Ask(UNKNOWN_INSTALL)
            extra = f" --target {target}" if kind == "install" else ""
            return (f"This would {WHAT[kind]}. Ask the user first, in plain words with the cost if any; when they say yes, "
                    f'record it with `solis run approve {kind} --said "<their words>"{extra}`.')
    return None


run_guard("run-guard", check)
