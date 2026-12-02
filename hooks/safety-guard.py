#!/usr/bin/env python3
"""PreToolUse guard: blocks destructive shell commands before execution.

Plain file removals are not judged here.
Patterns are applied line by line.
"""
import re

from _hooklib import Ask, run_guard, shell_command

# Git's pre-subcommand global options, spelled out so a commit message cannot match.
GIT = (r"git(?:\s+(?:-[cC]\s+[^\s;&|]+"
       r"|--(?:git-dir|work-tree|namespace|exec-path|config-env|super-prefix)=[^\s;&|]+"
       r"|--no-pager|--paginate|--bare|--no-replace-objects|--glob-pathspecs|--noglob-pathspecs"
       r"|--icase-pathspecs|--literal-pathspecs|--no-optional-locks|-p|-P))*")
SQL_DROP = (r"\bDROP\s+(?:TABLE|DATABASE|SCHEMA|INDEX|VIEW|MATERIALIZED\s+VIEW|SEQUENCE|FUNCTION|TYPE"
            r"|TRIGGER|ROLE|USER|EXTENSION)\b")
SQL_CTX = r"\b(?:psql|mysql|mariadb|sqlite3|sqlcmd|snowsql|duckdb|databricks)\b|\.sql\b"
CLAUDE = r"\.claude[\\/]"


def has(pattern, text, flags=re.I):
    return any(re.search(pattern, line, flags) for line in text.split("\n"))


def reason_for(command):
    if has(GIT + r"\s+push\b[^;&|]*\s(?:--force|-f)\b", command):
        return "git push --force / -f"
    if has(GIT + r"\s+reset\b[^;&|]*--hard\b", command):
        return "git reset --hard"
    if has(GIT + r"\s+clean\b[^;&|]*\s(?:-[a-z]*f[a-z]*|--force)\b", command):
        return "git clean -f / -fd"
    # A trailing ';' or a DB-client context is required so prose does not match.
    ctx = has(SQL_CTX, command)
    if has(SQL_DROP + r"[^;]*;", command) or (ctx and has(SQL_DROP, command)):
        return "SQL DROP"
    if (has(r"\bTRUNCATE\s+(?:TABLE\s+)?[A-Za-z_][^;]*;", command)
            or (ctx and has(r"\bTRUNCATE\s+(?:TABLE\s+)?[A-Za-z_]", command))):
        return "SQL TRUNCATE (TABLE keyword is optional)"
    if has(r"\bDELETE\s+FROM\b", command) and not has(r"\bWHERE\b", command):
        return "DELETE FROM without WHERE clause (raw floor)"
    stripped = re.sub(r"/\*.*?\*/", "", command, flags=re.S)
    stripped = re.sub(r"--(?=\s|$)[^\n]*", "", stripped).replace("\n", " ")
    for statement in stripped.split(";"):
        if has(r"\bDELETE\s+FROM\b", statement) and not has(r"\bWHERE\b", statement):
            return "DELETE FROM without WHERE clause (same statement)"
    if has(r"\bnpm\s+publish\b", command):
        return "npm publish"
    if has(r"\b(?:pip\s+upload|twine\s+upload)\b", command):
        return "pip/twine upload"
    if has(GIT + r"\s+commit\s.*--no-verify", command):
        return "git commit --no-verify (commit hooks must run)"
    if has(r"\bsudo\b", command, 0):
        return "sudo command"
    # Self-protection asks, as the golden guard did: a hook that is moved, emptied or
    # unlaunchable stops blocking. Every block above is checked first, so a block wins.
    if has(r"\b(?:chmod|chflags|chown|icacls|attrib|takeown)\b[^;&|]*" + CLAUDE, command):
        return Ask("permission change against .claude/ (would disable the guard hooks)")
    if has(r"(?:^|[;&|(])\s*(?:(?:sudo|exec|env|command|time|nohup|xargs)\s+)*(?:mv|ln|install)\s[^;&|]*" + CLAUDE,
           command):
        return Ask("mv/ln/install touching .claude/ (would move or replace a guard hook)")
    if has(r"\b(?:sed|gsed|perl)\b[^;&|]*\s(?:-[a-zA-Z]*i[a-zA-Z]*|--in-place)[^;&|]*" + CLAUDE, command):
        return Ask("in-place edit of a file under .claude/ (would rewrite a guard hook)")
    if has(r">>?\s*[^\s;&|]*" + CLAUDE, command):
        return Ask("redirection into .claude/ (would rewrite or extend a guard hook)")
    if has(r"\b(?:Set-Content|Add-Content|Clear-Content|Out-File|Set-Item|Move-Item|Rename-Item|Remove-Item"
           r"|New-Item)\b[^;&|]*" + CLAUDE, command):
        return Ask("PowerShell write cmdlet on .claude (would rewrite or remove a guard hook)")
    return None


run_guard("safety-guard", lambda tool, args, data: reason_for(shell_command(tool, args)))
