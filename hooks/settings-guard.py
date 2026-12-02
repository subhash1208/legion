#!/usr/bin/env python3
"""PreToolUse guard: blocks writes to Claude Code settings files.

Settings hold the permission rules, so any write could loosen them, however harmlessly it is worded.
"""
import re

from _hooklib import run_guard, shell_command

SETTINGS = r"(?<![\w.-])\.claude[\\/]settings(?:\.[\w-]+)?\.json(?![\w.-])"
WRITE = (r">|\b(?:tee|Set-Content|Out-File|Add-Content|cp|mv|Copy-Item|Move-Item|rm|del|Remove-Item|Rename-Item"
         r"|New-Item|ln)\b|open\(|write(?:File|_text|_bytes)|\b(?:sed|gsed|perl)\b[^;&|]*\s(?:-[a-z]*i|--in-place)")
FILE_TOOLS = ("Write", "Edit", "MultiEdit", "NotebookEdit")
MESSAGE = "Settings are changed only through 'legion security' in your own terminal."


def check(tool, args, data):
    if tool in FILE_TOOLS:
        path = args.get("notebook_path" if tool == "NotebookEdit" else "file_path")
        if not isinstance(path, str):
            raise ValueError("file tool call without a path")
        hit = re.search(SETTINGS + r"$", path, re.I)
    else:
        command = shell_command(tool, args)
        hit = re.search(SETTINGS, command, re.I) and re.search(WRITE, command, re.I)
    return MESSAGE if hit else None


run_guard("settings-guard", check)
