"""Shared stdin/exit handling. Guards fail closed (exit 2); everything else exits 0."""
import json
import os
import re
import sys

# A hook past its time limit lets the call through, so a guard asks about a command it cannot read in time (with AskOnce:
# no saved rule may answer for text that was not read)
TOO_COMPLEX = ("Legion could not read the whole command (it is too long or too deeply nested), so it is asking you. "
               "Check all of it before you allow it")
SHORT_COMMAND = 5000  # a command this short is always read in full, so brackets inside quotes cannot skip the reading
# The terminal command, under its name now and the one a later version gives it. For block and ask checks only: never allow by it.
CLI_NAMES = ("legion", "solis")
CLI_NAME = rf"(?:{'|'.join(CLI_NAMES)})"
PROGRAMS = tuple(n + suffix for n in CLI_NAMES for suffix in ("", ".cmd"))


def too_complex(command, length, nesting=100, separators=None):
    """True when a shell command is over a guard's limits: characters, open ( and { one inside another, / and \\."""
    if len(command) <= SHORT_COMMAND:
        return False
    if len(command) > length or separators is not None and command.count("/") + command.count("\\") > separators:
        return True
    depth = 0
    for c in re.findall(r"[(){}]", command):
        depth = depth + 1 if c in "({" else max(depth - 1, 0)
        if depth > nesting:
            return True
    return False


def read_input():
    """The hook payload as a dict. Raises ValueError on empty or invalid stdin."""
    data = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("payload is not a JSON object")
    return data


class Ask(str):
    """A check result that asks the user to confirm instead of blocking."""


class AskOnce(Ask):
    """An ask whose answer is never saved, and that no saved rule can answer."""


def ask_user(reason, tool, args, data):
    """Turn an Ask into the ask box: None if the call is already approved, else the block message that makes Claude ask.
    A failure here blocks, so an ask is never let through by accident."""
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import _askbox
        return _askbox.hold(reason, tool, args, data)
    except BaseException as exc:
        return f"could not record this question ({type(exc).__name__}: {exc})"


def run_guard(name, check):
    """check(tool_name, tool_input, payload) returns a block reason, an Ask(reason), or None.

    None makes no decision, except a call the user approved in an ask, which says "allow". Errors block, even where the original asked.
    """
    try:
        data = read_input()
        tool, args = data.get("tool_name"), data.get("tool_input")
        if not isinstance(tool, str) or not isinstance(args, dict):
            raise ValueError("tool_name or tool_input missing")
        reason = check(tool, args, data)
    except BaseException as exc:  # a crash would exit 1, which ALLOWS the call
        reason = f"could not check this call ({type(exc).__name__}: {exc})"
    if isinstance(reason, Ask):
        reason = ask_user(reason, tool, args, data)  # None when approved or a once-token was used
        if reason is None:  # say allow, so Claude Code does not show a second prompt
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "allow",
                                                     "permissionDecisionReason": f"[{name}] approved by the user"}}))
            sys.exit(0)
    if reason:
        sys.stderr.buffer.write(f"[{name}] BLOCKED: {reason}\n".encode("utf-8", "replace"))
        sys.exit(2)
    sys.exit(0)


def shell_command(tool, args):
    """The command of a shell tool call, "" for other tools."""
    if tool not in ("Bash", "PowerShell", "Monitor"):
        return ""
    command = args.get("command")
    if tool != "Monitor" and not isinstance(command, str):
        raise ValueError("shell call without a command string")
    return command or ""


def add_context(event, text):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}}))


def append_log(filename, record, max_bytes):
    """Append one JSON line to the plugin's data folder, else the project's .claude/logs/; drop the older half past max_bytes."""
    data = os.environ.get("CLAUDE_PLUGIN_DATA")
    root = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
    folder = os.path.join(data, "logs") if data else os.path.join(root, ".claude", "logs")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, filename)
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(record) + "\n")
    if os.path.getsize(path) > max_bytes:
        with open(path, encoding="utf-8", errors="replace") as fh:
            lines = fh.readlines()
        with open(path + ".tmp", "w", encoding="utf-8") as fh:
            fh.writelines(lines[len(lines) // 2:])
        os.replace(path + ".tmp", path)
