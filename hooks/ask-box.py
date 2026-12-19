#!/usr/bin/env python3
"""PreToolUse and PostToolUse on AskUserQuestion: keeps Legion's own ask box unchanged, and records the user's answer.

Only a question whose header is "Legion <id>" with a pending ask on file is handled; every other question passes untouched.
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _hooklib  # noqa: E402
from _hooklib import read_input  # noqa: E402
import _askbox  # noqa: E402
from engine import asks  # noqa: E402

HEADER = re.compile(r"Legion ([0-9a-f]{4})")
CHANGED = "Legion check: call AskUserQuestion with the exact input Legion gave, unchanged, and no answers."


def main():
    try:
        data = read_input()
    except ValueError:
        return 0
    args = data.get("tool_input")
    if data.get("tool_name") != "AskUserQuestion" or not isinstance(args, dict):
        return 0
    questions = args.get("questions")
    first = questions[0] if isinstance(questions, list) and questions and isinstance(questions[0], dict) else {}
    found = HEADER.fullmatch(first.get("header") or "")
    if not found:
        return 0
    home = asks.legion_home()
    record = asks.read_pending(home, found.group(1))
    if record is None:
        return 0
    canonical = _askbox.ask_box(record)
    if "tool_response" not in data:  # PreToolUse: the question must be Legion's own, with no answers filled in
        if any(k in args for k in ("answers", "annotations", "metadata")) or questions != canonical["questions"]:
            sys.stderr.write(CHANGED + "\n")
            return 2
        return 0
    response = data.get("tool_response")
    if not isinstance(response, dict):
        return 0
    if args.get("questions") != canonical["questions"]:
        return 0  # not the box Legion is at: leave it alone
    # timed out, answered in another way, or not answered with the options: nothing is saved and the question is dropped
    if "afkTimeoutMs" in response or response.get("response") is not None or not isinstance(response.get("answers"), dict):
        asks.drop_pending(home, record["id"])
        return 0
    following = _askbox.answer(home, record, response["answers"])
    if following is None:
        asks.drop_pending(home, record["id"])
        return 0
    # a chain of more than two parts: the next box is handed to Claude to ask (the record keeps the progress)
    _hooklib.add_context("PostToolUse", "Legion check: more parts to choose. Call AskUserQuestion with exactly this input, "
                                        "unchanged: " + json.dumps(following, separators=(",", ":"), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
