#!/usr/bin/env python3
"""PreToolUse guard: blocks destructive shell commands before execution.

Plain file removals are not judged here.
Patterns are applied line by line.
"""
import os
import re
import tempfile

from _hooklib import TOO_COMPLEX, Ask, AskOnce, run_guard, shell_command, too_complex

# Git's pre-subcommand global options, spelled out so a commit message cannot match.
GIT = (r"git(?:\s+(?:-[cC]\s+[^\s;&|]+"
       r"|--(?:git-dir|work-tree|namespace|exec-path|config-env|super-prefix)(?:=|\s+)[^\s;&|]+"
       r"|--no-pager|--paginate|--bare|--no-replace-objects|--glob-pathspecs|--noglob-pathspecs"
       r"|--icase-pathspecs|--literal-pathspecs|--no-optional-locks|-p|-P))*")
SQL_DROP = (r"\bDROP\s+(?:TABLE|DATABASE|SCHEMA|INDEX|VIEW|MATERIALIZED\s+VIEW|SEQUENCE|FUNCTION|TYPE"
            r"|TRIGGER|ROLE|USER|EXTENSION)\b")
SQL_CTX = r"\b(?:psql|mysql|mariadb|sqlite3|sqlcmd|snowsql|duckdb|databricks)\b|\.sql\b"
# A git commit or tag command up to the next separator; quotes are read whole, so a ";" inside a message stays in it.
GIT_SEGMENT_RE = re.compile(GIT + r"\s+(?:commit|tag)\b(?:\"[^\"]*\"|'[^']*'|[^;&|\n\"'])*", re.I)
# A -m / --message value the shell does not expand: no backslash in double quotes, no $ or backtick in either kind.
GIT_MESSAGE_RE = re.compile(r"(\s(?:-[a-z]*m|--message(?:=|\s+))\s*)(?:\"[^\"\\$`]*\"|'[^'$`]*')", re.I)
CLAUDE = r"\.claude[\\/]"
# Start of a command: line start, after a separator or an opening quote, past wrappers that run the rest.
# (no \n right after the start: the next line starts its own, and \s* across blank lines is quadratic)
CMD = r"(?:^|[;&|(`])[^\S\n]*(?:['\"]\s*)?(?:(?:sudo|exec|eval|env|command|time|nohup|xargs)\s+)*['\"]?"
# An argument naming the .claude folder or a path under it; LAST is the final argument.
ARG = r"\s['\"]?(?:[^\s;&|'\"]*[\\/])?\.claude(?![\w.-])"
LAST = ARG + r"[^\s;&|'\"]*['\"]?\s*(?:$|[;&|)])"
FETCH = r"(?:curl|wget|iwr|irm|Invoke-WebRequest|Invoke-RestMethod)"
SHELL = r"(?:sh|bash|zsh|dash|ksh|fish|pwsh|powershell|cmd|iex|Invoke-Expression)"
# A pipe into a shell, or into an interpreter reading the program from stdin, past a path and wrappers.
# shortcut: an interpreter given flags (`python3 -u`) is not caught; list its flags if that is abused.
PIPE_TO_SHELL = (r"(?<!\|)\|&?(?!\|)\s*(?:(?:sudo|env|exec)\s+)*(?:[^\s;&|'\"]*[\\/])?(?:" + SHELL
                 + r"\b|(?:python[\d.]*|node|perl|ruby)(?:\.exe)?\s*-?\s*(?:$|[;&|)]))")
# Text out of git given to a shell as its commands: eval "$(git log ..)", sh -c "$(git show ..)", bash <(git show ..). Not
# `python x.py $(git ls-files)` or `bash $(git rev-parse --show-toplevel)/x.sh`, where git only names files.
GIT_AS_CODE = (r"(?<![\w.-])(?:(?:eval|iex|Invoke-Expression)\s+['\"]?(?:\$\(|`)|(?:source|\.)\s+<\(|"
               r"(?:sh|bash|zsh|dash|ksh|pwsh|powershell|python[\d.]*|node|perl|ruby)(?:\.exe)?\s+"
               r"(?:<\(|(?:-\w+\s+){0,5}?-(?:[a-z]*c|e|command)\s+['\"]?(?:\$\(|`)))\s*" + GIT + r"\b")
# A shell run with an inner command string: -c / -lc, -Command, cmd /c. Groups: "inner", 'inner', rest of line.
NESTED = (r"(?:^|[\s;&|(`'\"])(?:[^\s;&|'\"]*[\\/])?(?:bash|sh|zsh|dash|cmd|pwsh|powershell)(?:\.exe)?"
          r"(?:\s+[^\s;&|'\"]+)*?\s+(?:-[a-z]*c|-command|/c)\s+(?:\"((?:[^\"\\]|\\.)*)\"|'([^']*)'|([^\n]*))")
EVAL = r"(?:^|[;&|(`])[^\S\n]*(?:eval|Invoke-Expression|iex)\s+(?:\"((?:[^\"\\]|\\.)*)\"|'([^']*)'|([^\n;&|]*))"
NESTED_DEPTH = 3
TEMP = [os.path.normcase(os.path.abspath(p)) for p in (tempfile.gettempdir(), "/tmp")]
WRITE_CALL = (r"open\([^)]*,\s*(?:mode\s*=\s*)?['\"][rbt]*[wax+]|write(?:File|FileSync|_text|_bytes)|appendFile"
              r"|Set-Content|Add-Content|Out-File|>")
DELETERS = {"rm", "remove-item", "ri", "rd", "rmdir", "del", "erase"}
WRAPPERS = {"sudo", "exec", "eval", "env", "command", "time", "nohup", "xargs"}
HOME = r"^(?:~|\$\{?(?:HOME|USERPROFILE)\b\}?|\$env:(?:USERPROFILE|HOME)\b|%USERPROFILE%)"


def has(pattern, text, flags=re.I):
    return any(re.search(pattern, line, flags) for line in text.split("\n"))


def sql_view(command):
    """The command with the -m message blanked inside each git commit or tag segment, so prose is not SQL.
    Only that segment changes: a message the shell would expand, and everything outside git commit or tag, stays."""
    out, last = [], 0
    for m in GIT_SEGMENT_RE.finditer(command):
        prefix = command[:m.start()]
        out.append(command[last:m.start()])
        seg = m.group(0)
        if prefix.count('"') % 2 == 0 and prefix.count("'") % 2 == 0:  # an open quote before git: the text is a string, not a command
            seg = GIT_MESSAGE_RE.sub(r"\1''", seg)
        out.append(seg)
        last = m.end()
    out.append(command[last:])
    return "".join(out)


def within(path, folder):
    try:
        return os.path.commonpath([path, folder]) == folder
    except ValueError:  # another drive
        return False


def outside(target, cwd, root):
    """True if target is the project folder itself or lies outside it (temp folders excepted); None if unknown."""
    path = re.sub(HOME, "~", target, flags=re.I).replace("\\", "/")
    if "$" in path or "%" in path:
        return None  # shortcut: other variables are not expanded, so the user is asked; expand known ones if asks get noisy
    if os.name == "nt":
        path = re.sub(r"^/([a-z])(?=/|$)", r"\1:/", path, flags=re.I)  # Git Bash /c/... is C:/...
    elif re.match(r"[a-z]:", path, re.I):
        return True  # a Windows drive is never inside a POSIX project
    full = os.path.normcase(os.path.abspath(os.path.join(cwd, os.path.expanduser(path))))
    root = os.path.normcase(os.path.abspath(root))
    if any(full != tmp and within(full, tmp) for tmp in TEMP):
        return False
    return full == root or not within(full, root)


def delete_targets(command):
    """The targets of each recursive delete: rm -r, Remove-Item -Recurse, rd /s, find -delete / -exec rm,
    rmtree / rmSync / rimraf. An empty list means the targets come from a pipe or xargs."""
    for segment in re.split(r"[;&|\n()`]", command):
        words = [w.strip("'\"") for w in re.findall(r"\"[^\"]*\"|'[^']*'|\S+", segment)]
        while words and words[0].lower() in WRAPPERS:
            words.pop(0)
        if not words:
            continue
        name = re.sub(r"\.exe$", "", re.split(r"[\\/]", words[0])[-1].lower())
        if name == "find":
            if "-delete" in words or re.search(r"\s-(?:exec|ok)(?:dir)?\s+(?:\S*[\\/])?rm\s", segment):
                rest = words[1:]
                while rest and re.fullmatch(r"-[HLP]|-O\d*|-D", rest[0]):  # find's global options come first
                    rest = rest[2:] if rest[0] == "-D" else rest[1:]
                starts = []
                for w in rest:
                    if re.match(r"[-(!]", w):
                        break
                    starts.append(w)
                # find removes what lies under its start path, so `find . -delete` in the project is fine.
                # No start path written: ask rather than guess.
                yield [s.rstrip("/\\") + "/x" for s in starts]
            continue
        if name not in DELETERS:
            continue
        flag = r"-[a-z]*r[a-z]*|--recursive" if name == "rm" else r"-r\w*|/s"
        if not any(re.fullmatch(flag, w, re.I) for w in words[1:]):
            continue
        yield [w for w in words[1:] if w and not w.startswith("-")
               and not (name != "rm" and re.fullmatch(r"/[a-z]", w, re.I))]
    # shortcut: only a literal first argument is judged (rmtree(path_var) is read as a relative name);
    # resolve simple assignments if that is abused.
    for path in re.findall(r"\b(?:rmtree|rmSync|rimraf(?:\.sync)?)(?:\s*\(\s*|\s+)['\"]?([^'\"\s;&|),]+)", command):
        yield [path]


def wipe_reason(command, cwd, root):
    """Block a recursive delete of the project folder or outside it; ask when a target is unknown."""
    reason = None
    for targets in delete_targets(command):
        judged = [outside(t, cwd, root) for t in targets]
        if True in judged:
            return "recursive delete of the project folder or a path outside it"
        if not targets or None in judged:
            reason = Ask("recursive delete of a target fed by a pipe, xargs or a variable (check what it expands to)")
    return reason


def nested(command):
    """The inner command strings of `bash -c "..."`, `pwsh -Command "..."`, `cmd /c ...`."""
    for pattern in (NESTED, EVAL):
        for m in re.finditer(pattern, command, re.I | re.M):
            if m.group(1) is not None:
                yield re.sub(r"\\([$`\"\\])", r"\1", m.group(1))
            else:
                yield m.group(2) if m.group(2) is not None else m.group(3)


def reason_for(command, cwd=None, depth=0):
    """The first block reason, else the first Ask, across the command and the shells nested in it."""
    command = re.sub(r"\\\r?\n", " ", command)  # line continuations: `git push \<newline> --force`
    reasons = [check(command, cwd or os.getcwd())]
    inner = list(nested(command))
    if inner and depth >= NESTED_DEPTH:
        reasons.append(Ask("shells nested too deep to check"))
    elif inner:
        reasons += [reason_for(c, cwd, depth + 1) for c in inner]
    reasons = [r for r in reasons if r]
    return next((r for r in reasons if not isinstance(r, Ask)), reasons[0] if reasons else None)


def check(command, cwd):
    if has(GIT + r"\s+push\b[^;&|]*\s(?:--force\b|--mirror\b|-[a-z]*f[a-z]*\b|['\"]?\+[^\s;&|])", command):
        return "force push (--force, --mirror, a short flag cluster with f, or a +refspec)"
    if has(GIT + r"\s+push\b[^;&|]*\s(?:--delete\b|-[a-z]*d[a-z]*\b|['\"]?:[^\s;&|])", command):
        return "remote branch deletion (git push --delete, -d or :branch)"
    if has(GIT + r"\s+reset\b[^;&|]*--hard\b", command):
        return "git reset --hard"
    # checkout / restore of the whole tree; `restore --staged` alone only unstages. Case matters: -s is --source.
    if has(GIT + r"\s+(?:checkout|restore(?=[^;&|]*\s(?:--worktree|-W)\b|(?![^;&|]*\s(?:--staged|-S)\b)))\b"
           r"[^;&|]*\s['\"]?(?:\.[\\/]?|:/)['\"]?(?=\s|$|[;&|)])", command, 0):
        return "git checkout / restore of the whole tree (discards every change, like git reset --hard)"
    if has(GIT + r"\s+clean\b[^;&|]*\s(?:-[a-z]*f[a-z]*|--force)\b", command):
        return "git clean -f / -fd"
    # A trailing ';' or a DB-client context is required so prose does not match.
    sql = sql_view(command)
    ctx = has(SQL_CTX, sql)
    if has(SQL_DROP + r"[^;]*;", sql) or (ctx and has(SQL_DROP, sql)):
        return "SQL DROP"
    if (has(r"\bTRUNCATE\s+(?:TABLE\s+)?[A-Za-z_][^;]*;", sql)
            or (ctx and has(r"\bTRUNCATE\s+(?:TABLE\s+)?[A-Za-z_]", sql))):
        return "SQL TRUNCATE (TABLE keyword is optional)"
    if has(r"\bDELETE\s+FROM\b", sql) and not has(r"\bWHERE\b", sql):
        return "DELETE FROM without WHERE clause (raw floor)"
    stripped = re.sub(r"/\*.*?\*/", "", sql, flags=re.S)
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
    if (has(CMD + FETCH + r"\b[^;]*" + PIPE_TO_SHELL, command)
            or has(CMD + r"(?:iex|Invoke-Expression)\b[^;]*\b(?:" + FETCH + r"|DownloadString|WebClient)\b", command)
            or has(CMD + r"(?:(?:sh|bash|zsh|dash|ksh|python[\d.]*|node|perl|ruby)\b[^;&|]*|(?:source|\.)\s+)"
                   r"(?:<\(|\$\()\s*(?:curl|wget)\b", command)):
        return "download piped into a shell (download the file, read it, then run it)"
    if has(r"dangerously-skip-permissions|bypassPermissions|disableBypassPermissionsMode", command):
        return "permission bypass switch (permissions change only in your own terminal)"
    root = os.environ.get("CLAUDE_PROJECT_DIR") or cwd
    wipe = wipe_reason(command, cwd, root)  # the last block; its ask comes first among the asks
    if wipe:
        return wipe
    # text that git prints, run as commands: nothing can show what will run (a pipe inside quotes is text; nested shells are read apart)
    # a single & is read as a redirect (2>&1, &>file) or ends the git part; && and ; end it; a pipe may go on on the next line
    unquoted = re.sub(r"(\|&?)[ \t]*\r?\n\s*", r"\1 ", re.sub(r"\"[^\"]*\"|'[^']*'", "''", command))
    if has(r"(?<![\w.-])" + GIT + r"\b(?:[^;&\n]|(?<=[<>])&|&(?=>))*" + PIPE_TO_SHELL, unquoted) or has(GIT_AS_CODE, command):
        return Ask("This runs text that comes out of git as commands, so Solis cannot see what will run. Check it before you allow it")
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


MAX_COMMAND = 20000  # past this the patterns are too slow to run whole
# What one linear search can tell about a longer command (every gap is bounded); the git ones count only with `git` in it
SEG = r"[^;&|\n]{0,300}?"  # the rest of one command, as far as it is looked at
WHOLE_TREE = SEG + r"\s['\"]?(?:\.[\\/]?|:/)['\"]?(?=\s|$|[;&|)])"
LONG_GIT = [(re.compile(p, f), why) for p, f, why in (
    (r"\bpush\b" + SEG + r"\s(?:--force\b|--mirror\b|-(?=[a-z]{0,9}f)[a-z]{1,10}\b|['\"]?\+[^\s;&|])", re.I, "force push"),
    (r"\bpush\b" + SEG + r"\s(?:--delete\b|-(?=[a-z]{0,9}d)[a-z]{1,10}\b|['\"]?:[^\s;&|])", re.I, "remote branch deletion"),
    (r"\breset\b" + SEG + r"--hard\b", re.I, "git reset --hard"),
    (r"(?:\bcheckout\b|\brestore\b(?!" + SEG + r"\s(?:--staged|-S)\b))" + WHOLE_TREE, re.M, "git checkout / restore of the whole tree"),
    (r"\brestore\b" + SEG + r"\s(?:--worktree|-W)\b" + WHOLE_TREE, re.M, "git restore of the whole tree"),
    (r"\bclean\b" + SEG + r"\s(?:-(?=[a-z]{0,9}f)[a-z]{1,10}\b|--force\b)", re.I, "git clean -f / -fd"),
    (r"\bcommit\b[^\n]{0,300}?\s--no-verify\b", re.I, "git commit --no-verify (commit hooks must run)"))]
LONG_ANY = [(re.compile(p, re.I), why) for p, why in (
    (r"\bsudo\b", "sudo command"), (r"\bnpm[ \t]+publish\b", "npm publish"),
    (r"\b(?:pip[ \t]+upload|twine[ \t]+upload)\b", "pip/twine upload"),
    (r"dangerously-skip-permissions|bypassPermissions|disableBypassPermissionsMode", "permission bypass switch"),
    (FETCH + r"\b[^;\n]{0,300}?" + PIPE_TO_SHELL, "download piped into a shell"),
    (r"\b(?:iex|Invoke-Expression)\b[^;\n]{0,300}?\b(?:" + FETCH + r"|DownloadString|WebClient)\b",
     "download piped into a shell"),
    (r"(?:\b(?:sh|bash|zsh|dash|ksh|python[\d.]{0,9}|node|perl|ruby|source)\b|(?<!\S)\.(?=\s))" + SEG
     + r"(?:<\(|\$\()[ \t]{0,9}(?:curl|wget)\b",
     "download piped into a shell"))]


def long_sql_reason(command):
    ctx = re.search(SQL_CTX, command, re.I)
    for verb, why in ((SQL_DROP, "SQL DROP"), (r"\bTRUNCATE[ \t]+(?:TABLE[ \t]+)?[A-Za-z_]", "SQL TRUNCATE")):
        if re.search(verb, command, re.I) and (ctx or re.search(verb + r"[^;\n]{0,300};", command, re.I)):
            return why
    if any(re.search(r"\bDELETE[ \t]+FROM\b", s, re.I) and not re.search(r"\bWHERE\b", s, re.I) for s in command.split(";")):
        return "DELETE FROM without WHERE clause"
    return None


def long_reason(command, cwd):
    """A command too long or nested to read whole: a block that is cheap to find, else an ask that no saved rule answers."""
    command = re.sub(r"\\\r?\n", " ", command)
    rules = LONG_ANY + (LONG_GIT if re.search(r"\bgit\b", command, re.I) else [])
    block = next((why for pattern, why in rules if pattern.search(command)), None) or long_sql_reason(command)
    if block:
        return block
    root = os.environ.get("CLAUDE_PROJECT_DIR") or cwd
    # also with quotes and `-c` / `/c` as line breaks, for a delete inside bash -c "..." or cmd /c
    for text in (command, re.sub(r"[\"']|(?<!\S)(?:/[ck]|-l?c|-Command)(?!\S)", "\n", command, flags=re.I)):
        wipe = wipe_reason(text, cwd, root)
        if wipe and not isinstance(wipe, Ask):
            return wipe
    return AskOnce(TOO_COMPLEX)


def check_call(tool, args, data):
    command = shell_command(tool, args)
    if too_complex(command, MAX_COMMAND):
        return long_reason(command, data.get("cwd") or os.getcwd())
    return reason_for(command, data.get("cwd"))


run_guard("safety-guard", check_call)
