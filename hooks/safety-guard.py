#!/usr/bin/env python3
"""PreToolUse guard: blocks destructive shell commands before execution.

Plain file removals are not judged here.
Patterns are applied line by line.
"""
import os
import re

from _hooklib import Ask, run_guard, shell_command

# Git's pre-subcommand global options, spelled out so a commit message cannot match.
GIT = (r"git(?:\s+(?:-[cC]\s+[^\s;&|]+"
       r"|--(?:git-dir|work-tree|namespace|exec-path|config-env|super-prefix)(?:=|\s+)[^\s;&|]+"
       r"|--no-pager|--paginate|--bare|--no-replace-objects|--glob-pathspecs|--noglob-pathspecs"
       r"|--icase-pathspecs|--literal-pathspecs|--no-optional-locks|-p|-P))*")
SQL_DROP = (r"\bDROP\s+(?:TABLE|DATABASE|SCHEMA|INDEX|VIEW|MATERIALIZED\s+VIEW|SEQUENCE|FUNCTION|TYPE"
            r"|TRIGGER|ROLE|USER|EXTENSION)\b")
SQL_CTX = r"\b(?:psql|mysql|mariadb|sqlite3|sqlcmd|snowsql|duckdb|databricks)\b|\.sql\b"
CLAUDE = r"\.claude[\\/]"
# Start of a command: line start or after a separator, past wrappers that run the rest.
CMD = r"(?:^|[;&|(`])\s*(?:(?:sudo|exec|env|command|time|nohup|xargs)\s+)*"
# An argument naming the .claude folder or a path under it; LAST is the final argument.
ARG = r"\s['\"]?(?:[^\s;&|'\"]*[\\/])?\.claude(?![\w.-])"
LAST = ARG + r"[^\s;&|'\"]*['\"]?\s*(?:$|[;&|)])"
FETCH = r"(?:curl|wget|iwr|irm|Invoke-WebRequest|Invoke-RestMethod)"
SHELL = r"(?:sh|bash|zsh|dash|ksh|fish|pwsh|powershell|cmd|iex|Invoke-Expression)"
WRITE_CALL = (r"open\([^)]*,\s*(?:mode\s*=\s*)?['\"][rbt]*[wax+]|write(?:File|FileSync|_text|_bytes)|appendFile"
              r"|Set-Content|Add-Content|Out-File|>")
DELETERS = {"rm", "remove-item", "ri", "rd", "rmdir", "del", "erase"}
WRAPPERS = {"sudo", "exec", "env", "command", "time", "nohup", "xargs"}
HOME = r"^(?:~|\$HOME\b|\$\{HOME\}|\$env:(?:USERPROFILE|HOME)\b|%USERPROFILE%)"


def has(pattern, text, flags=re.I):
    return any(re.search(pattern, line, flags) for line in text.split("\n"))


def outside(target, cwd, root):
    """True if target is the project folder itself or lies outside it."""
    path = re.sub(HOME, "~", target, flags=re.I).replace("\\", "/")
    if "$" in path or "%" in path:
        return False  # shortcut: other variables are not expanded, so not judged; expand them if this is abused
    if os.name == "nt":
        path = re.sub(r"^/([a-z])(?=/|$)", r"\1:/", path, flags=re.I)  # Git Bash /c/... is C:/...
    elif re.match(r"[a-z]:", path, re.I):
        return True  # a Windows drive is never inside a POSIX project
    full = os.path.normcase(os.path.abspath(os.path.join(cwd, os.path.expanduser(path))))
    root = os.path.normcase(os.path.abspath(root))
    try:
        return full == root or os.path.commonpath([full, root]) != root
    except ValueError:  # another drive
        return True


def wipes_outside(command, cwd, root):
    """A recursive rm / Remove-Item / rd whose target is the project folder or outside it."""
    for segment in re.split(r"[;&|\n()`]", command):
        words = [w.strip("'\"") for w in re.findall(r"\"[^\"]*\"|'[^']*'|\S+", segment)]
        while words and words[0].lower() in WRAPPERS:
            words.pop(0)
        if not words:
            continue
        name = re.sub(r"\.exe$", "", re.split(r"[\\/]", words[0])[-1].lower())
        if name not in DELETERS:
            continue
        flag = r"-[a-z]*r[a-z]*|--recursive" if name == "rm" else r"-r\w*|/s"
        if not any(re.fullmatch(flag, w, re.I) for w in words[1:]):
            continue
        targets = [w for w in words[1:] if w and not w.startswith("-")
                   and not (name != "rm" and re.fullmatch(r"/[a-z]", w, re.I))]
        if any(outside(t, cwd, root) for t in targets):
            return True
    return False


def reason_for(command, cwd=None):
    cwd = cwd or os.getcwd()
    if has(GIT + r"\s+push\b[^;&|]*\s(?:--force\b|--mirror\b|-[a-z]*f[a-z]*\b|['\"]?\+[^\s;&|])", command):
        return "force push (--force, --mirror, a short flag cluster with f, or a +refspec)"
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
    if (has(CMD + FETCH + r"\b[^;]*(?<!\|)\|(?!\|)\s*(?:sudo\s+)?" + SHELL + r"\b", command)
            or has(CMD + r"(?:iex|Invoke-Expression)\b[^;]*\b(?:" + FETCH + r"|DownloadString|WebClient)\b", command)
            or has(CMD + r"(?:sh|bash|zsh|dash|ksh)\b[^;&|]*(?:<\(|\$\()\s*(?:curl|wget)\b", command)):
        return "download piped into a shell (download the file, read it, then run it)"
    if has(r"dangerously-skip-permissions|bypassPermissions|disableBypassPermissionsMode", command):
        return "permission bypass switch (permissions change only in your own terminal)"
    root = os.environ.get("CLAUDE_PROJECT_DIR") or cwd
    if wipes_outside(command, cwd, root):
        return "recursive delete of the project folder or a path outside it"
    # Self-protection asks, as the golden guard did: a hook that is moved, emptied or
    # unlaunchable stops blocking. Every block above is checked first, so a block wins.
    if has(r"\b(?:chmod|chflags|chown|icacls|attrib|takeown)\b[^;&|]*" + CLAUDE, command):
        return Ask("permission change against .claude/ (would disable the guard hooks)")
    if has(CMD + r"(?:mv|ln|install)\s[^;&|]*" + CLAUDE, command):
        return Ask("mv/ln/install touching .claude/ (would move or replace a guard hook)")
    if (has(CMD + r"(?:rm|rmdir|unlink|shred|tee|truncate|touch)(?=\s)[^;&|]*" + ARG, command)
            or has(CMD + r"(?:cp|copy|cpi|Copy-Item|rsync|scp)(?=\s)[^;&|]*(?:" + LAST
                   + r"|\s(?:-t|--target-directory|-Dest\w*)(?:=|\s*)['\"]?(?:[^\s;&|'\"]*[\\/])?\.claude(?![\w.-]))",
                   command)
            or has(CMD + r"dd\s[^;&|]*\bof=['\"]?(?:[^\s;&|'\"]*[\\/])?\.claude(?![\w.-])", command)
            or (re.search(CMD + r"(?:python[\d.]*|py|node|perl|ruby|pwsh|powershell)(?:\.exe)?\s(?:[^\n]*\s)?"
                          r"-(?:c|e|Command|-eval)\b", command, re.I | re.M)
                and re.search(r"(?<![\w.-])\.claude(?![\w.-])", command) and re.search(WRITE_CALL, command, re.I))):
        return Ask("write into .claude/ (would replace or remove a guard hook)")
    if has(r"\b(?:sed|gsed|perl)\b[^;&|]*\s(?:-[a-zA-Z]*i[a-zA-Z]*|--in-place)[^;&|]*" + CLAUDE, command):
        return Ask("in-place edit of a file under .claude/ (would rewrite a guard hook)")
    if has(r">>?\s*[^\s;&|]*" + CLAUDE, command):
        return Ask("redirection into .claude/ (would rewrite or extend a guard hook)")
    if has(r"\b(?:Set-Content|Add-Content|Clear-Content|Out-File|Set-Item|Move-Item|Rename-Item|Remove-Item"
           r"|New-Item)\b[^;&|]*" + CLAUDE, command):
        return Ask("PowerShell write cmdlet on .claude (would rewrite or remove a guard hook)")
    return None


run_guard("safety-guard", lambda tool, args, data: reason_for(shell_command(tool, args), data.get("cwd")))
