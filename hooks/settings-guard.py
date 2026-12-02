#!/usr/bin/env python3
"""PreToolUse guard: blocks writes to Claude Code settings files and to the plugin's own files.

Settings hold the permission rules, so any write could loosen them, however harmlessly it is worded.
The plugin files hold this guard, so writing them could switch it off.
"""
import ntpath
import os
import re

from _hooklib import run_guard, shell_command

SETTINGS = r"(?<![\w.-])\.claude[\\/]settings(?:\.[\w-]+)?\.json(?![\w-]|\.+[\w-])"
SETTINGS_NAME = r"settings(?:\.[\w-]+)?\.json"
PLUGINS = r"\.claude[\\/]+plugins\b"
WRITE = (r">|\b(?:tee|Set-Content|Out-File|Add-Content|cp|mv|Copy-Item|Move-Item|rm|del|Remove-Item|Rename-Item"
         r"|New-Item|ln)\b|\bopen\([^)]*,|\.open\(\s*[^)\s]|write(?:File|_text|_bytes)|appendFile|createWriteStream"
         r"|\b(?:copy\w*|move|rename\w*|replace|unlink|remove)\(|\b(?:sed|gsed|perl)\b[^;&|]*\s(?:-[a-z]*i|--in-place)")
# Redirects that write no file: N>&M, >&N, and anything sent to the null device.
SAFE_REDIRECT = r"\d*>>?\s*(?:&(?:\d+|-)|/dev/null|\$null|nul)(?![\w./-])"
FILE_TOOLS = ("Write", "Edit", "MultiEdit", "NotebookEdit")
MESSAGE = "Settings are changed only through 'legion security' in your own terminal."
PLUGIN_MESSAGE = "The Legion plugin's own files (its guards) cannot be changed from a session."


def windows_name(path):
    """Copied from secret-path-guard.py: NTFS stream suffixes and trailing dots/spaces dropped per segment."""
    drive, rest = (path[:2], path[2:]) if re.match(r"[A-Za-z]:", path) else ("", path)
    parts = re.split(r"([\\/])", rest)
    for i, part in enumerate(parts):
        if part not in ("\\", "/"):
            part = part.split(":", 1)[0]
            parts[i] = part if part in (".", "..") else part.rstrip(". ")
    return drive + "".join(parts)


def protected(path, cwd):
    """The block reason if path, as Windows would open it from cwd, is a settings file or a plugin file."""
    lexical = ntpath.normpath(ntpath.join(cwd, os.path.expanduser(windows_name(path))))
    root = os.environ.get("CLAUDE_PLUGIN_ROOT")
    root = root and ntpath.normpath(ntpath.join(cwd, os.path.expanduser(root))).casefold().rstrip("\\") + "\\"
    # realpath also sees through links, junctions and 8.3 short names of parts that exist.
    for full in dict.fromkeys((lexical, os.path.realpath(lexical))):
        full = full.replace("/", "\\").casefold()
        parts = full.split("\\")
        if parts[-2:-1] == [".claude"] and re.fullmatch(SETTINGS_NAME, parts[-1]):
            return MESSAGE
        if any(pair == (".claude", "plugins") for pair in zip(parts, parts[1:])) or root and (
                full + "\\").startswith(root):
            return PLUGIN_MESSAGE
    return None


def shell_reason(command, cwd):
    text = re.sub(r"[\"'`]", "", command)  # quotes may split a name: .claude/"settings".json
    if not re.search(WRITE, re.sub(SAFE_REDIRECT, " ", text, flags=re.I), re.I):
        return None
    if re.search(SETTINGS, text, re.I):
        return MESSAGE
    if re.search(PLUGINS, text, re.I):
        return PLUGIN_MESSAGE
    for token in filter(None, re.split(r"[\s;&|<>(){}=,]+", text)):
        reason = protected(token, cwd)
        bare = not re.search(r"[\\/]", token)
        if reason and not (bare and reason == PLUGIN_MESSAGE):  # bare words resolve into cwd: too broad for plugins
            return reason
        # shortcut: a bare settings name only counts when the command names .claude (cd ~/.claude && ...);
        # cd via a variable ($CLAUDE_CONFIG_DIR) gets through, upgrade to real cd tracking if that shows up.
        if bare and ".claude" in text.casefold() and re.fullmatch(SETTINGS_NAME, windows_name(token).casefold()):
            return MESSAGE
    return None


def check(tool, args, data):
    cwd = data.get("cwd") if isinstance(data.get("cwd"), str) else os.getcwd()
    if tool in FILE_TOOLS:
        path = args.get("notebook_path" if tool == "NotebookEdit" else "file_path")
        if not isinstance(path, str):
            raise ValueError("file tool call without a path")
        return protected(path, cwd)
    return shell_reason(shell_command(tool, args), cwd)


run_guard("settings-guard", check)
