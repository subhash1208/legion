#!/usr/bin/env python3
"""PreToolUse guard: blocks writes to Claude Code settings files, the plugin's own files and the chat records.

Settings hold the permission rules, so any write could loosen them, however harmlessly it is worded.
The plugin files hold this guard, so writing them could switch it off. The chat records (.jsonl) hold what the user typed,
which Solis trusts to approve a check, so a session cannot write them either.
"""
import fnmatch
import functools
import json
import ntpath
import posixpath
import os
import re
import shlex
import sys
import unicodedata

from _hooklib import CLI_NAME, PROGRAMS, SHORT_COMMAND, TOO_COMPLEX, Ask, AskOnce, run_guard, shell_command, too_complex

SETTINGS = r"(?<![\w.-])\.claude[\\/]settings(?:\.[\w-]+)?\.json(?![\w-]|\.+[\w-])"
SETTINGS_NAME = r"settings(?:\.[\w-]+)?\.json"
PLUGINS = r"\.claude[\\/]+plugins\b"
SOLIS_VAR = r"\$\{?(?:env:)?(?:SOLIS|LEGION)_HOME\b|%(?:SOLIS|LEGION)_HOME%"  # Solis's folder by a variable that expands to it
SOLIS_BARE = r"\b(?:SOLIS|LEGION)_HOME\b"  # the name alone: a search pattern or a prose mention, asked rather than blocked
SOLIS_NAME_ASK = ("This command names SOLIS_HOME, the setting for Solis's private folder. "
                   "Allow it only if it does not change files in that folder.")
SOLIS_NAME = r"(?<![\w.-])\.(?:legion|solis)(?![\w.-])"  # ...and by its default name, old or new (a project has such a folder too)
FOLDER_NAMES = (".solis", ".legion")
CAT = re.compile(r"(?:\S*[\\/])?cat(?:\.exe)?$", re.I)  # cat, /bin/cat, cat.exe
LITERAL = " ~[{?*}](),=;&|<>"  # inside quotes these are plain characters; mask_quoted writes them as private-use characters
GLOB_CHARS = "*?[~"  # quoted in Bash (and Monitor) they are literal; PowerShell's cmdlets still glob them and expand a quoted ~
MASK = 0xE000  # (not word or white-space characters, so a masked path is one word)
EXPANSION_STAR = chr(MASK + 0x100)  # outside the mask range: mask_quoted leaves it, scan_text turns it back into *
# An absolute path word (C:/x, /x, //unc): protected() resolves it exactly, so the bare-name check skips it. A word that starts
# with ~, $HOME or ./ is not absolute. (Bash's $'..' text is decoded in shell_scan before any of this runs.)
ABS = r"(?<![\w.~$%})\]" + chr(MASK) + "-" + chr(MASK + len(LITERAL) - 1) + r"])(?:[a-z]:[\\/]|[\\/]{1,2}[\w.$~])[^\s;&|<>(){}=,\"']*"
# A device path (\\?\, \\.\, \??\ ... GLOBALROOT, Volume{..}): where it leads cannot be told, so a write to it is refused.
# Only the prefix is matched: the device names count inside such a word, not in a sentence that mentions them.
DEVICE = r"[\\/]{2,}[?.][\\/]+|[\\/]\?\?[\\/]"
# ...and the names that give a device path away when they sit inside a word that is a path
DEVNAME = r"GLOBALROOT|HarddiskVolume|Volume\{"
GLOB = r"[*?\[]"
EXPANSION = r"\{[^{}\s]*(?:,|\.\.)[^{}\s]*\}|\$'[^']*'|\$\([^()]*\)|`[^`]*`"  # {a,b} {1..3} $'\x2e' $(..) `..`
# A real mktemp prints a fresh random name, so `d=$(mktemp ..)` drops to `d=` (the raw text is still judged). A line that mentions
# mktemp anywhere else could redefine it, so expand() keeps the `*` there. Every other substitution keeps its `*`.
# shortcut: a variable spliced into the template (${v}gion/t.XXXXXX) is not caught, the same limit touched() documents; upgrade when
# touched() tracks variables.
MKTEMP_CALL = rf"[ \t]*mktemp(?:[ \t](?:(?!{EXPANSION})[^;|&<>\n()`])*)?"
ASSIGNED_MKTEMP = rf"((?:^|[;&|(\n])[^\S\n]*(?:(?:export|local|readonly|declare|typeset)\s+)?[A-Za-z_]\w*=)(\"?)(?:\$\({MKTEMP_CALL}\)|`{MKTEMP_CALL}`)\2(?=$|[\s;&|)])"
# A cd whose target could be the home folder or above it: none, ~, a variable, an absolute path or a .. step.
BARE_CD = r"(?:^\s*|[;&|(\n][^\S\n]*)(?:cd|pushd|chdir|set-location|sl)\s*(?:$|[;&|\n])"  # no argument: certainly home
HOME_CD = r"(?:^\s*|[;&|(\n][^\S\n]*)(?:cd|pushd|chdir|set-location|sl)(?:\s+[\"']?(?:[~$%/\\]|[a-z]:|\S*\.\.)|\s*(?:$|[;&|\n]))"
# A cd that leads the command, or `cd A || cd B`, joined to the rest by && ; or a newline (the shapes that are pinned), and any cd word at all.
CD_ARG = r"""("[^"]*"|'[^']*'|[^\s;&|<>()"']+)"""
CD_LEAD = (rf"""\s*(?:cd|pushd|chdir|set-location|sl)[ \t]+{CD_ARG}[ \t]*(?:2>[ \t]*/dev/null[ \t]*)?"""
           rf"""(?:\|\|[ \t]*(?:cd|pushd|chdir|set-location|sl)[ \t]+{CD_ARG}[ \t]*(?:2>[ \t]*/dev/null[ \t]*)?)?"""
           r"""(?:&&(?!&)|;|\n)""")
CD_ANY = r"(?<![\w.-])(?:cd|pushd|popd|chdir|set-location|sl|push-location|pop-location)(?![\w-])"  # PowerShell's cd.. and cd\ count too
# a pinned rest that could compute its own location (pwd, dirname, $(..)): kept on the strict reading when its target is below home
PIN_UNSAFE = re.compile(r"(?i)\$\{?(?:old)?pwd|get-location|\bgl\b|\bpwd\b|cwd|split-path|parent|dirname|\$\(|`|%[#/~]")
# Commands that make links, junctions or hard links: a path in the project could then lead into a protected folder.
LINKS = r"\bln\b|mklink|fsutil|junction|symlink|(?:\bni\b|new-item)(?=.*(?:sym|hard|link))"
SPECIAL_PARAM = r"\$(?:[?#$!@*-]|\d)"  # $? $# $$ $! $@ $* $- $0..$9: shell variables, not wildcards
HOME_VARS = r"\$\{(?:env:)?(?:HOME|USERPROFILE)\}|\$(?:env:)?(?:HOME|USERPROFILE)\b|%USERPROFILE%"
CD_WORD = (r"(?:^|[;&|(\n{])[^\S\n]*(?:cd|pushd|push-location|chdir|set-location|sl)[ \t]+(?:-(?:path|literalpath|[lp-])[ \t]+)?"
           r"(\"[^\"]*\"|'[^']*'|[^\s;&|<>()\"']+)")
MAX_CDS = 20  # each folder is resolved for every name, so a command with more is not followed
MAX_SHIM_PLACES = 200  # folders times words to resolve; above it the command is asked about
SHIM_ASK = ("This command may change Solis's terminal command (the solis file in ~/.local/bin). "
            "Allow it only if it does not.")
GLOB_MESSAGE = ("A wildcard path in or above your home folder could reach Claude's or Solis's settings. "
                "Name the files explicitly.")
HOME_ASK_MESSAGE = ("This command changes folders and names .solis, so Solis cannot tell whether it means this project's "
                    ".solis notes or your private Solis folder. Run Solis commands from the project folder, without cd.")
# Only readers that can neither write a file nor run another program (so no git, rg --pre, less, or
# PowerShell cmdlets that take script blocks). The Read tool covers everything else.
READERS = {"cat", "type", "head", "tail", "grep", "egrep", "findstr", "ls", "dir", "wc", "diff", "jq", "echo",
           "cd", "pushd", "popd", "pwd", "stat", "file", "get-content", "gc", "select-string", "sls", "select-object", "select",
           "get-childitem", "gci", "get-item", "gi", "test-path", "set-location", "sl", "resolve-path",
           "rg", "find", "sed", "tr", "cut", "sort"}
# sort writes a file or runs a program with some options, so only these pass (not -o, -T, --output, --compress-program ...)
SORT_OPTION = re.compile(r"-[bdfghiMnrRsuVzcCm]+|-k[\d.,bdfghiMnrRV]*|-t[^\w\s]?|--(?:unique|reverse|numeric-sort|"
                         r"human-numeric-sort|version-sort|ignore-case|stable|key=[\w.,]+|field-separator=.?)")
FIND_WRITES = ("-delete", "-exec", "-execdir", "-ok", "-okdir", "-fls", "-fprint")  # find's actions that write or run
RG_PREPROCESSOR = ("--pre", "--pre-glob")  # rg runs a program with these
SED_FLAGS = r"-[nrsuzE]+"  # short flags that only change output or parsing (-i, -f and attached scripts are not here)
SED_LONG = ("--quiet", "--silent", "--regexp-extended", "--separate", "--unbuffered", "--null-data", "--posix", "--debug")
SED_PRINT = re.compile(r"\d+(,\d+)?p")  # a line or a range of digits, then p: prints, writes nothing (a $ could be a shell variable)


def sed_prints(args):
    """True when sed's arguments only print lines: no in-place edit, no script file, and every script is a print of a line range."""
    scripts, operands, i = [], [], 0
    while i < len(args):
        a = args[i]
        i += 1
        if a in ("-e", "--expression"):
            if i == len(args):
                return False
            scripts.append(args[i])
            i += 1
        elif a.startswith("--expression="):
            scripts.append(a.split("=", 1)[1])
        elif re.fullmatch(SED_FLAGS, a) or a in SED_LONG:
            continue
        elif a.startswith("-"):
            return False  # -i, -f, --in-place, --file, anything unknown
        else:
            operands.append(a)
    if not scripts:
        if not operands:
            return False
        scripts.append(operands.pop(0))
    return all(SED_PRINT.fullmatch(s) for s in scripts)


def writes_or_runs(names, words):
    """True when a reader's option writes a file or runs a program: find's actions, rg's --pre, sed's in-place edit or script
    file. `names` is casefolded, `words` keeps its case (sed's -E is not -e). Pagers (less, more) are not readers at all:
    less can write a log file (--log-file, -o)."""
    tool, args = names[0], names[1:]
    if tool == "find":
        return any(a.startswith(FIND_WRITES) for a in args)
    if tool == "rg":
        return any(a == p or a.startswith(p + "=") for a in args for p in RG_PREPROCESSOR)
    if tool == "sed":
        return not sed_prints(words[1:])
    if tool == "sort":
        # a variable or a \ may spell an option; /o and /t are Windows sort's write options (//o in Git Bash)
        return any(a.startswith("-") and a != "-" and not SORT_OPTION.fullmatch(a) or re.search(r"^\\|[$%]", a)
                   or re.match(r"//?[ot][a-z]*(?::|$)", a, re.I) for a in words[1:])
    return False
# Redirects that write no file: N>&M, >&N, and anything sent to the null device.
SAFE_REDIRECT = r"\d*>>?\s*(?:&(?:\d+|-)|/dev/null|\$null|nul)(?![\w./-])"
PLAIN_VAR = r"\$\{\w+\}|\$env:\w+|\$\w+|%\w+%"  # $NAME, ${NAME}, $env:NAME, %NAME%: values, not commands
QUOTE_TOKEN = r"\"[^\"]*\"|'[^']*'|[^;&|\n\"']+|[;&|\n]"  # a quoted run, plain text, or one separator
QUOTED_RUN = r"\"[^\"]*\"|'[^']*'"
# Text whose quoting the scanner may read differently from the shell: an escaped quote, a # comment that can hide a quote,
# a lone CR (a PowerShell separator), and PowerShell's curly quotes (paired with ASCII ones by PowerShell)
RISKY = r"\\['\"]|(?:^|(?<=[\s;&|(]))#|\r|[\u2018-\u201e]"  # a # starts a comment only at a word start
# Read-only listings of tools, matched by their leading words (any words may follow).
LISTINGS = {tuple(s.split()) for s in ("claude plugin list", "claude plugin marketplace list", "claude mcp list", "claude --version",
                                       "mise ls", "mise which", "mise --version", "which", "where", "command -v")}
FILE_TOOLS = ("Write", "Edit", "MultiEdit", "NotebookEdit")
MESSAGE = ("Settings are changed only through 'solis security' in your own terminal. To read these files, use the Read tool, "
           "or a shell line made only of plain readers (cat, ls, grep, find).")
PLUGIN_MESSAGE = ("The Solis plugin's own files (its guards) cannot be changed from a session. "
                  "To read them, use the Read tool.")
TRANSCRIPT_MESSAGE = ("These files are Claude Code's own record of the chat. Solis uses them to check what you typed, "
                      "so a session cannot write them. To read them, use the Read tool.")
TRANSCRIPT_ASK = ("This command may change Claude Code's record of the chat (a .jsonl file in projects). Solis uses that "
                  "record to check what you typed, so allow it only if it does not change those files.")
TRANSCRIPT_SHELL = re.compile(r"(?:\.claude|CLAUDE_CONFIG_DIR[}%]?)[\\/]+projects\b", re.I)  # the record's folder, by name or variable
CLAUDE_NAME = re.compile(r"(?:^|[\\/])\.claude(?:$|[\\/])|CLAUDE_CONFIG_DIR", re.I)  # a cd target that names Claude's folder, unexpanded
CD_TARGET = re.compile(r"""(?:^|[;&|(\n])[^\S\n]*(?:cd|pushd|chdir|set-location|sl)\s+("[^"]*"|'[^']*'|[^\s;&|<>()"']+)""", re.I)  # the folder a cd goes to


def windows_name(path):
    """Copied from secret-path-guard.py: NTFS stream suffixes and trailing dots/spaces dropped per segment."""
    drive, rest = (path[:2], path[2:]) if re.match(r"[A-Za-z]:", path) else ("", path)
    parts = re.split(r"([\\/])", rest)
    for i, part in enumerate(parts):
        if part not in ("\\", "/"):
            part = part.split(":", 1)[0]
            parts[i] = part if part in (".", "..") else part.rstrip(". ")
    return drive + "".join(parts)


def real(path):
    """realpath of an ntpath-normalised path (backslashes) on the platform it runs on, so links are seen through on Unix too."""
    if re.match(r"[\\/]{2}[^\\/?.]", path):
        return path  # a \\host\share path (a device path is refused earlier, in protected()) is judged as written: resolving it could wait on the network
    return os.path.realpath(path if os.name == "nt" else path.replace(chr(92), "/"))


def folder_spellings(cwd, name):
    """A folder as written and resolved, in protected()'s spelling: ~ and variables expanded, relative to cwd."""
    home = ntpath.normpath(ntpath.join(cwd, os.path.expanduser(windows_name(name))))
    return {h.replace("/", "\\").casefold().rstrip("\\") for h in (home, real(home))}


@functools.lru_cache(maxsize=8)  # protected() asks for every word; a hook is one process per call
def solis_homes(cwd):
    """Solis's folders as written and resolved: SOLIS_HOME and LEGION_HOME when set, and always ~/.solis and ~/.legion (an update keeps both)."""
    names = [os.environ[v] for v in ("SOLIS_HOME", "LEGION_HOME") if os.environ.get(v)] + ["~/.solis", "~/.legion"]
    return frozenset(h for name in names for h in folder_spellings(cwd, name))


@functools.lru_cache(maxsize=8)  # resolving is slow and protected() asks for every word; a hook is one process per call
def bin_folders(cwd):
    """The folders of the terminal command as written and resolved: SOLIS_BIN and LEGION_BIN when set, and ~/.local/bin."""
    names = [os.environ[v] for v in ("SOLIS_BIN", "LEGION_BIN") if os.environ.get(v)] + ["~/.local/bin"]
    return frozenset(h for name in names for h in folder_spellings(cwd, name))


def glob_reaches_solis(token, cwd):
    """True when a glob such as ~/.le*/python could expand into Solis's folder without naming it."""
    segs = token.replace("[^", "[!").replace("/", "\\").casefold().split("\\")  # bash [^x] is fnmatch's [!x]
    # a segment that matches a folder name (.le*, .s?lis, [.]solis); a bare * skips dot names in sh
    if any(re.search(GLOB, s) and s != "*" and any(fnmatch.fnmatchcase(name, s) for name in FOLDER_NAMES) for s in segs):
        return True
    # leading segments that match the folder's path (~/*/python; PowerShell's * does match dot names)
    # PowerShell on Unix writes ~\x too, which only a / spelling expands there
    pattern = ntpath.normpath(ntpath.join(cwd, os.path.expanduser(token.replace("\\", "/")))).replace("/", "\\").casefold().split("\\")
    return any(len(pattern) >= len(h.split("\\")) and all(map(fnmatch.fnmatchcase, h.split("\\"), pattern))
               for h in solis_homes(cwd))


DOTDOT = r'\.\.|'


def home_ref(strong=False):
    """Any way a command can name the home folder: ~, $HOME, %USERPROFILE%, or the path (.../Users/name); `strong` leaves out .."""
    home = os.path.expanduser("~").replace("\\", "/").rstrip("/").split("/")
    names = r"(?:home|userprofile|homedrive|homepath)"
    # a ~ between a name and a digit is a Windows short name (RUNNER~1), not the home folder
    return (rf"(?<![\w-])~|~(?!\d)|{'' if strong else DOTDOT}\$\{{?{names}\b|%{names}%|\$env:{names}\b|"  # .. climbs toward home
            + r"[\\/]+".join(map(re.escape, home[-2:])))


@functools.lru_cache(maxsize=8)  # several checks strip the same text, and the pattern is slow on long ones
def without_heredocs(command):
    """command with the body of each heredoc that `cat` receives removed: cat writes it to a file, so it is text, not a command.
    Any other receiver (bash, python...) runs the body, and a cat piped on (cat <<EOF | bash) runs it too, so those stay."""
    def strip(m):
        receiver = re.split(r"[;|&()\n]", m.string[:m.start()])[-1].split()  # the command segment that holds this <<
        return m.group(1) if receiver and CAT.match(receiver[0]) and "|" not in m.group(1) else m.group(0)
    # the text may be empty, so the first end word counts even right below the first line
    return re.sub(r"(<<-?\s*(['\"]?)(\w+)\2[^\n]*\n)(?:.*?\n)??[ \t]*\3[ \t]*(?=\n|$)", strip, command, flags=re.S)


def at_or_above_home(cwd):
    """True when cwd is the home folder or one of its parents, so a relative path can reach ~/.solis."""
    def spellings(path):  # as written and resolved: either side may use an 8.3 short name or a link
        path = ntpath.normpath(path)
        return {p.replace("/", "\\").casefold().rstrip("\\") for p in (path, real(path))}
    return any(home == here or home.startswith(here + "\\")
               for home in spellings(os.path.expanduser("~")) for here in spellings(cwd))


def glob_words(text):
    """Words that could expand to other paths (shell_reason has already turned every expansion into *)."""
    text = re.sub(SPECIAL_PARAM, "", text.replace('"', "").replace("'", ""))
    return [t for t in re.split(r"[\s;&|<>(){}=,]+", text) if re.search(GLOB, t)]


def home_glob(token):
    """True for a wildcard path anchored at home, a variable or an absolute path that lies in or above home."""
    if not re.search(GLOB, token): return False
    if re.match(r"[~$%]", token) or "$" in token or "%" in token: return True
    if not re.match(r"[\\/]|[a-z]:", token, re.I): return False  # relative: glob_reaches_solis covers it
    home = ntpath.normpath(os.path.expanduser("~")).replace("/", "\\").casefold().split("\\")
    pattern = ntpath.normpath(windows_name(token)).replace("/", "\\").casefold().split("\\")
    return all(map(fnmatch.fnmatchcase, home[:len(pattern)], pattern))  # in home, or a parent glob that could be


def plain_path(path):
    """path with device, UNC and double-slash spellings (//?/C:/x, //localhost/C$/x, //x on Unix) folded to the usual one."""
    if not re.match(r"[\\/]{2}|[\\/]\?\?[\\/]", path):
        return path
    if os.name != "nt":
        return "/" + path.lstrip("/") if path.startswith("//") else path
    path = re.sub(r"^[\\/]\?\?[\\/]", r"\\\\?\\", path.replace("/", "\\"))  # \??\C:\x is \\?\C:\x
    path = re.sub(r"^\\\\[?.]\\UNC\\", r"\\\\", path, flags=re.I)  # \\?\UNC\host -> \\host
    path = re.sub(r"^\\\\[?.]\\(?=[a-z]:)", "", path, flags=re.I)  # \\?\C:\x and \\.\C:\x -> C:\x
    # \\any-host\C$\x -> C:\x: any host name may be this machine (an address, an FQDN, localhost.), so the check is conservative
    return re.sub(r"^\\\\[^\\]+\\([a-z])\$\\", r"\1:\\", path, flags=re.I)


def protected(path, cwd):
    """The block reason if path, as Windows would open it from cwd, is a settings file or a plugin file."""
    path = plain_path(path)
    if re.match(r"[\\/]{2}[?.][\\/]|[\\/]\?\?[\\/]", path):
        return MESSAGE  # a device path (GLOBALROOT, Volume{..}) that is not a drive path: it could be any folder, so fail closed
    lexical = ntpath.normpath(ntpath.join(cwd, os.path.expanduser(windows_name(path).replace("\\", "/"))))
    root = os.environ.get("CLAUDE_PLUGIN_ROOT")
    root = root and ntpath.normpath(ntpath.join(cwd, os.path.expanduser(root))).casefold().rstrip("\\") + "\\"
    homes = solis_homes(cwd)
    # the user's terminal `solis` command: the one that may loosen security
    shims = {f"{b}\\{n}".casefold() for b in bin_folders(cwd) for n in PROGRAMS}
    # realpath also sees through links, junctions and 8.3 short names of parts that exist.
    for full in dict.fromkeys((lexical, real(lexical))):
        full = full.replace("/", "\\").casefold()
        parts = full.split("\\")
        if parts[-2:-1] == [".claude"] and re.fullmatch(SETTINGS_NAME, parts[-1]) or full in shims or any(
                full == h or full.startswith(h + "\\") for h in homes):
            return MESSAGE
        if any(pair == (".claude", "plugins") for pair in zip(parts, parts[1:])) or root and (
                full + "\\").startswith(root):
            return PLUGIN_MESSAGE
    return None


def git_bash_drive(path):
    """A Git Bash path (/c/x) as the Windows path (c:/x), read the way touched() reads it; any other path is returned as it is."""
    m = re.fullmatch(r"/([a-z])(/.*)", path, re.I) if os.name == "nt" else None
    return m.group(1) + ":" + m.group(2) if m else path


def claude_folders(cwd):
    """The Claude config folder (CLAUDE_CONFIG_DIR, else ~/.claude) as written and resolved, in protected()'s spelling."""
    return folder_spellings(cwd, os.environ.get("CLAUDE_CONFIG_DIR") or "~/.claude")


def inside_claude(folder, cwd):
    """True when a folder, as written or resolved, is the Claude config folder or below it."""
    lexical = ntpath.normpath(ntpath.join(cwd, os.path.expanduser(windows_name(git_bash_drive(folder)))))
    claude = claude_folders(cwd)
    for full in dict.fromkeys((lexical, real(lexical))):
        full = full.replace("/", "\\").casefold().rstrip("\\")
        if any(full == c or full.startswith(c + "\\") for c in claude):
            return True
    return False


def transcript_write(path, cwd):
    """The block reason if a file tool would write a chat record: a .jsonl under a Claude config folder's projects folder."""
    lexical = ntpath.normpath(ntpath.join(cwd, os.path.expanduser(windows_name(plain_path(git_bash_drive(path))).replace("\\", "/"))))
    projects = tuple(c + "\\projects\\" for c in claude_folders(cwd))
    for full in dict.fromkeys((lexical, real(lexical))):
        full = full.replace("/", "\\").casefold()
        if full.endswith(".jsonl") and (full.startswith(projects) or "\\.claude\\projects\\" in full):
            return TRANSCRIPT_MESSAGE
    return None


def names_claude_projects(command, cwd):
    """True when a command names the Claude projects folder by its resolved path, in any slash style and case, also as a Git Bash path."""
    spoken = command
    if os.name == "nt":  # Git Bash spells d:/x as /d/x, also after > or = or a quote
        spoken += "\n" + re.sub(r"(?<![A-Za-z0-9./\\:])/([a-z])/", lambda m: m.group(1) + ":/", command, flags=re.I)
    return any(re.search(r"[\\/]+".join(map(re.escape, (c + "\\projects").split("\\"))), spoken, re.I) for c in claude_folders(cwd))


def transcript_shell(command, cwd):
    """An Ask when a command that is not only plain readers names a chat record (a .jsonl) in Claude's folders, or runs from them."""
    if not re.search(r"\.jsonl\b", command, re.I) or read_only(command):
        return None
    targets = [t.strip("\"'") for t in CD_TARGET.findall(command)]
    if TRANSCRIPT_SHELL.search(command) or names_claude_projects(command, cwd) or any(inside_claude(f, cwd) for f in [cwd, *targets]) \
            or any(CLAUDE_NAME.search(t) for t in targets):  # a cd target that is not expanded may still name Claude's folder
        return Ask(TRANSCRIPT_ASK)
    return None


def literal_folder(raw):
    """The path a cd argument names when it is a literal absolute folder (not ~, $, .. or relative), else None."""
    target = raw.strip("\"'")
    # shortcut: only a literal absolute path counts (C:\x, C:/x, a Unix /x, or /c/x from Git Bash on Windows); ~ or $ keeps the strict reading
    # (a ~ expands only at the start of a word; inside a name it is literal, as in RUNNER~1)
    if re.search(r"^~|[$%`*?\[\]{}!^]|(?:^|[\\/])\.\.(?:[\\/]|$)", target):
        return None
    if re.match(r"[a-z]:[\\/]", target, re.I) and os.name == "nt":
        return ntpath.normpath(windows_name(target))
    if target.startswith("/") and os.name == "nt":
        drive = re.fullmatch(r"/([a-z])(/.*)?", target, re.I)  # /c/rest is C:\rest; any other /path is not pinned on Windows
        return ntpath.normpath(windows_name(drive.group(1) + ":" + (drive.group(2) or "/"))) if drive else None
    return posixpath.normpath(target) if target.startswith("/") else None


def below_home(path):
    """True when a folder lies strictly below the home folder (its parent may then be home)."""
    home = os.path.normpath(os.path.expanduser("~")).replace("\\", "/").casefold().rstrip("/") + "/"
    return any(p.replace("\\", "/").casefold().startswith(home) for p in (os.path.normpath(path), real(path)))


def pin_cd(command, cwd, bash=True):
    """([folders], command) to judge: a command that leads with one cd, or `cd A || cd B`, to literal absolute folders and then
    &&, ; or a newline is judged against those folders and the payload cwd, and the cd is dropped from the scan only when every
    folder is ordinary (not home or above, a Solis home, .claude, the plugin or the solis shim). Anything else keeps today's
    strict reading: a cd that does not lead, a third cd, a command that makes links, a path that is not a plain drive path."""
    m = re.match(CD_LEAD, command, re.I)
    targets = [t for t in m.groups() if t] if m else []
    # every cd counts, also one split by quotes or escapes (c""d, c\d); an unquoted target with a backslash is Bash escaping
    # (C:/d\ir is C:/dir), so only a quoted target may carry backslashes (PowerShell has no such escape)
    if not m or len(re.findall(CD_ANY, re.sub(r"[\"'\\]", "", without_heredocs(command)), re.I)) != len(targets) or re.search(
            LINKS, command, re.I) or any(bash and "\\" in t and t[0] not in "\"'" for t in targets):
        return [cwd], command
    folders = [literal_folder(t) for t in targets]
    if None in folders:
        return [cwd], command
    root = os.environ.get("CLAUDE_PLUGIN_ROOT")
    lexical = {ntpath.normpath(ntpath.join(cwd, os.path.expanduser(root)))} if root else set()
    others = {o.replace("/", "\\").casefold().rstrip("\\") for o in lexical | set(map(real, lexical))} | bin_folders(cwd) | solis_homes(cwd)

    def ordinary(path):
        for full in dict.fromkeys((path, real(path))):
            full = full.replace("/", "\\").casefold().rstrip("\\")
            if at_or_above_home(full) or ".claude" in full.split("\\") or any(
                    full == o or full.startswith(o + "\\") or o.startswith(full + "\\") for o in others):
                return False
        return True
    rest = command[m.end():].lstrip()
    # a form HEAD did not pin (; newline, a redirect, ||, an unquoted backslash) below home keeps the strict reading when the rest
    # could compute its own location (dirname $(pwd)): the parent of such a folder can be home
    lead = m.group(0).rstrip(" \t")
    new_form = not lead.endswith("&&") or "2>" in lead or "||" in lead or any("\\" in t and t[0] not in "\"'" for t in targets)
    # OLDPWD is the folder the shell was in before this cd, which can be home whatever the target is
    # a failed cd runs the rest in cwd, so cwd counts too; PowerShell has no way to write a rest without $ or ( that computes a path
    if new_form and ((PIN_UNSAFE.search(rest) and (any(below_home(f) for f in folders + [cwd]) or re.search(r"oldpwd", rest, re.I)))
                     or not bash and re.search(r"[($]", rest)):
        return [cwd], command
    folders = list(dict.fromkeys(folders + [cwd]))
    return folders, (rest if all(map(ordinary, folders)) else command)




def mask_quoted(text, bash=True):
    """text with the spaces (and ~ [ { ? ...) inside quotes turned to control characters: a quoted path with spaces stays one word.
    Single quotes are fully literal. Double quotes still expand $ ` and %, so a double-quoted string that holds one masks the
    spaces only (its braces and parentheses may belong to an expansion). PowerShell keeps GLOB_CHARS unmasked for the same reason."""
    def mask(m):
        word = m.group(0)
        keep = " " if word[0] == '"' and re.search(r"[$`%]", word) else LITERAL
        if not bash:
            keep = "".join(c for c in keep if c not in GLOB_CHARS)
        return word.translate({ord(c): MASK + LITERAL.index(c) for c in keep})
    return re.sub(r"\"[^\"]*\"|'[^']*'", mask, text)


def unmask(text):
    return text.translate({MASK + i: c for i, c in enumerate(LITERAL)})


# file names piped into something that deletes, moves or overwrites them, or runs a command for each
PIPED_CHANGE = r"\|\s*(?:remove-item|ri|rmdir|rm|rd|del|erase|move-item|mi|move|mv|rename-item|rni|set-content|clear-content|xargs|foreach-object|foreach|%)(?![\w.-])"
FIND_TESTS = {"-name": "name", "-iname": "name", "-path": "path", "-ipath": "path", "-wholename": "path", "-iwholename": "path",
              "-regex": "regex", "-iregex": "regex"}  # find's tests that pick files by name, by path or by regex


def could_match(kind, value, prefixes):
    """True when a find test of this kind could select one of the command's files (a variable or a bad regex: could)."""
    if re.search(r"[$%`]", value):
        return True
    v = value.casefold()
    if kind == "name":
        return any(fnmatch.fnmatchcase(p, v) for p in PROGRAMS)
    names = [f"{pre}/{p}" for pre in prefixes for p in PROGRAMS]
    if kind == "path":
        return any(fnmatch.fnmatchcase(n, v.replace("\\", "/")) for n in names)
    try:
        return any(re.search(v, n) for n in names)
    except re.error:
        return True


def find_args(segment):
    """The arguments of the find a segment runs (behind keywords, sudo, env, command, a path or bash -c), else None."""
    words = segment.split()
    while words and _word(words[0]).lower() in BEFORE_PROGRAM:
        words = words[1:]
    words = _skip_wrappers(words)
    if not words:
        return None
    if _base(words[0]) in SHELLS:  # bash -c "find ..."
        k = next((k for k, w in enumerate(words) if re.fullmatch(r"-[a-z]*c", _word(w))), None)
        return None if k is None else find_args(" ".join(words[k + 1:]))
    return [_word(w) for w in words[1:]] if _base(words[0]) == "find" else None


def find_reaches_bin(text, base, bins, place):
    """True when a find that can write starts at a bin folder, or above one, and one of its tests could select the command."""
    for segment in re.split(r"[;&|\n()`]", unmask(text)):  # the quoted text is masked: its spaces are not separators
        args = find_args(segment)
        if args is None or not writes_or_runs(["find", *(a.casefold() for a in args)], ["find", *args]):
            continue
        i = 0  # find's global options come first
        while i < len(args) and re.fullmatch(r"-[HLP]|-O\d*|-D", args[i]):
            i += 2 if args[i] == "-D" else 1
        j = i
        while j < len(args) and not re.match(r"[-(!,]", args[j]):
            j += 1
        starts = args[i:j] or ["."]
        tests = [(FIND_TESTS[a.casefold()], unmask(args[k + 1])) for k, a in enumerate(args[i:-1], i) if a.casefold() in FIND_TESTS]
        prefixes = [b.replace("\\", "/") for b in bins] + [".", "/x"] + [s.replace("\\", "/").rstrip("/").casefold() for s in starts]
        for start in starts:
            here = place(base, start)
            spelled = {p.replace("/", "\\").casefold().rstrip("\\") for p in (here, real(here))}
            exact = bool(spelled & bins) or bool(re.search(r"[$%`*?\[]", start))  # an unreadable start could be the bin folder
            above = any(b.startswith(s + "\\") for b in bins for s in spelled)
            if exact and not tests or (exact or above) and any(could_match(kind, value, prefixes) for kind, value in tests):
                return True
    return False


def shim_reason(masked, cwd):
    """A block when a command names the terminal command's file through a home variable or a cd into its folder, an Ask when
    the name or the folder cannot be read. Plain readers are let through by shell_reason."""
    text, home_vars = re.subn(HOME_VARS, "~", masked, flags=re.I)
    text = re.sub(SPECIAL_PARAM, "", text)
    piped = re.search(PIPED_CHANGE, text, re.I)
    if not piped and not re.search(rf"{CLI_NAME}|[$%*?\[`]|\bfind\b", text, re.I):
        return None
    # a bare name in command position is looked up on PATH, not a file of the current folder
    text = re.sub(rf"((?:^|[;&|\n])[^\S\n]*){CLI_NAME}(?:\.cmd)?(?=\s|$)", r"\1", text, flags=re.I)
    bins = bin_folders(cwd)

    def place(folder, path):
        path = windows_name(git_bash_drive(unmask(path))).replace("\\", "/")
        return ntpath.normpath(ntpath.join(folder, os.path.expanduser(path)))

    @functools.lru_cache(maxsize=None)
    def in_bins(path):  # the text first: resolving is the slow part
        return path.replace("/", "\\").casefold().rstrip("\\") in bins or real(path).replace("/", "\\").casefold().rstrip("\\") in bins

    def weight(paths):  # resolving costs about one step per folder of a path
        return sum(1 + (p.count("/") + p.count("\\")) // 10 for p in paths)

    folders, unreadable = [cwd], False
    for target in re.findall(CD_WORD, text, re.I):
        target = target.strip("\"'")
        if re.search(r"[$%`*?\[]", target) or len(folders) > MAX_CDS:
            unreadable = unreadable or "bin" in target.casefold() or len(folders) > MAX_CDS
        else:
            folders.append(place(folders[-1], target))
    if re.search(BARE_CD, text, re.I):
        folders.append(os.path.expanduser("~"))  # a cd with no argument goes home
    folders = list(dict.fromkeys(folders))
    if weight(folders) > MAX_SHIM_PLACES:
        return AskOnce(SHIM_ASK)
    inside = any(map(in_bins, folders))
    moved = home_vars or inside or len(folders) > 1  # otherwise protected() already judges every path word
    ask, named, wild = None, set(), set()  # named, wild: the folders of the words that need resolving
    # also with Bash escapes dropped (le\gion)
    words = list(dict.fromkeys(re.split(r"[\s;&|<>(){}=,]+", text) + re.split(r"[\s;&|<>(){}=,]+", re.sub(r"\\(.)", r"\1", text))))
    programs = False  # a word names the command (its last part is solis or legion, with or without .cmd)
    for word in words:
        head, slash, tail = word.replace("\\", "/").rpartition("/")
        head = head or slash or "."
        unsure = re.search(r"[$%`*?\[]", head)
        name = windows_name(tail).casefold()
        if re.fullmatch(rf"{CLI_NAME}(?:\.cmd)?", name):
            programs = True
            if inside and head == ".":
                return MESSAGE
            if moved and not unsure:
                named.add(head)
            if unsure and re.search(r"\.local/+bin|(?:SOLIS|LEGION)_BIN", head, re.I) or unreadable and head == ".":
                ask = Ask(SHIM_ASK)
        elif inside and re.search(r"[$%`*?\[]", name) and not word.startswith("-") and (
                re.search(r"[$%`]", name) or any(fnmatch.fnmatchcase(p, name) for p in PROGRAMS)):
            if unsure:
                ask = Ask(SHIM_ASK)
            else:
                wild.add(head)
        plain = unmask(name).strip("\"'")  # -like "solis*" or cp x/*: a wildcard that fits the command names it too
        # (a lone * without a folder is usually a $(..) that the scan turned into one)
        programs = programs or re.search(r"[*?\[]", plain) and (slash or re.search(r"[a-z]", plain)) and any(
            fnmatch.fnmatchcase(p, plain) for p in PROGRAMS)
    if weight(folders) * weight(named | wild) > MAX_SHIM_PLACES:
        return AskOnce(SHIM_ASK)  # too many to resolve within the hook's time limit
    if any(in_bins(place(f, head)) for head in named for f in folders):
        return MESSAGE
    if any(in_bins(place(f, head)) for head in wild for f in folders):
        ask = Ask(SHIM_ASK)
    # a copy into the bin folder: a word that is the folder itself, with a word that names the command (cp /tmp/solis ~/.local/bin/);
    # or its files piped into something that changes them (Get-ChildItem ~/.local/bin | Remove-Item)
    # (after a cd the folder may be a bare word, cd ~/.local && cp x bin; a word with a : inside is a list such as PATH, not a folder)
    bare = {b.rsplit("\\", 1)[-1] for b in bins} if len(folders) > 1 else set()
    if (programs or piped) and any(in_bins(place(folders[-1], w)) for w in words
                                   if (re.search(r"[\\/~]", w) or w.casefold() in bare) and ":" not in w[2:]):
        ask = Ask(SHIM_ASK)
    if re.search(r"\bfind\b", text, re.I) and find_reaches_bin(text, folders[-1], bins, place):
        ask = Ask(SHIM_ASK)
    return ask


PLAIN_SKILLS_GLOB = re.compile(r"\.claude/(?:skills|agents|commands)/[^$%`{}\\?\[\]()|]*", re.I)  # ? [..] and extglob ( ) | can match a .. name


def plain_skills_glob(token):
    """True for a glob under .claude/skills, agents or commands: no variable, brace, escape, class or .. (or a name .* that could be one)."""
    return PLAIN_SKILLS_GLOB.fullmatch(token) is not None and ".." not in token and ".*" not in token


def touched(text, cwd, masked=None, trust_quotes=True, globs=None, skills_ok=True):
    """The block reason (or an Ask) if the command names a protected file or runs inside a protected folder.
    globs: (text, masked) for the wildcard checks, with grep patterns blanked.
    skills_ok: False for an expanded text, where a {..,x} brace has already become a * that the glob check cannot see through."""
    # shortcut: $SOLIS_HOME by name, globs and expansions are caught; a variable spliced into a name
    # (v=.le; cp x ~/${v}gion/python builds .legion) or a copy of $SOLIS_HOME is not, since catching it blocks every write
    # with $VAR in a path. Guards catch accidents and common shapes; the sandbox is the wall against a hostile session.
    flat = text.replace("\\", "")  # bash escapes: .le\gion is .legion (Windows paths are checked unflattened too)
    # The bare name `.solis` counts only where it could mean ~/.solis: the command moves to or names home, or cwd is home or
    # above it. Otherwise it is the project's own folder, and a path under it is judged by where it resolves (protected() below).
    # (a heredoc body is text written to a file: a home name or a cd word in it is prose, so the home checks skip it)
    body_free = without_heredocs(text)
    could_be_home = (re.search(HOME_CD, text, re.I) or re.search(HOME_CD, flat, re.I) or re.search(home_ref(), body_free, re.I)
                     or at_or_above_home(cwd))
    hard = SETTINGS + "|" + SOLIS_VAR
    if re.search(hard, text, re.I) or re.search(hard, flat, re.I) or MESSAGE in (
            protected("settings.json", cwd), protected("x", cwd)):
        return MESSAGE
    # unsure, so ask: the bare name only matched because the command could be home; a resolved path is judged below
    # (a name spelled with escapes, .le\gion, is an evasion and stays a block)
    soft = None
    if re.search(SOLIS_BARE, text, re.I) or re.search(SOLIS_BARE, flat, re.I):
        soft = Ask(SOLIS_NAME_ASK)  # a later block still wins: block reasons are returned directly
    masked = text if masked is None else masked  # the same text with quoted spaces masked (see mask_quoted)
    shim = shim_reason(masked, cwd)
    if shim and not isinstance(shim, Ask):
        return shim
    # (git commit and gh message text is blanked earlier, in check(), so prose is not read here as a path)
    if re.search(DEVICE, text, re.I) or re.search(DEVICE, re.sub(r"\\(.)", r"\1", text), re.I):
        return MESSAGE  # a device or volume path could name any folder, however its backslashes are doubled or escaped
    for word in re.split(r"[\s;&|<>(){}=,]+", text) + [unmask(w) for w in re.split(r"\s+", masked) + re.split(
            r"\s+", re.sub(r"\\(.)", r"\1", masked))]:
        if re.search(r"[\\/]", word) and (re.search(DEVNAME, word, re.I) or os.name == "nt" and re.match(
                r"/proc/(?:sys|cygdrive)(?:/|$)", word, re.I)):
            return MESSAGE  # a device name inside a path word (not prose), or Cygwin's window onto the NT namespace
    # (an absolute path is judged by where it resolves, in the token loop below)
    # an absolute word is exempt only when it holds no expansion (a variable, an unquoted glob, a second colon): protected()
    # cannot expand it. A ~ inside a name (PROJEC~1) is literal, and so is any ~ [ { ? inside quotes.
    literal_mask = re.search("[" + chr(MASK) + "-" + chr(MASK + 0xFF) + "]", text)  # a typed private-use character could pose as a mask: nothing is exempt then
    text_rel = unmask(re.sub(ABS, lambda m: m.group(0) if literal_mask or re.search(r"[$%`{*?\[]|^[\\/]{2}", m.group(0)) or ":" in m.group(0)[2:] else " ",
                             masked, flags=re.I))  # (a commit message is blanked in check() first)
    flat_rel = text_rel.replace(chr(92), "")
    if could_be_home and (re.search(SOLIS_NAME, flat_rel, re.I) or re.search(SOLIS_NAME, text_rel, re.I)):
        # only a command with no real mention of home (a cd to a path or a .. step) is unsure; naming home keeps the block
        if not re.search(SOLIS_NAME, text_rel, re.I) or at_or_above_home(cwd) or any(
                re.search(BARE_CD, t, re.I) or re.search(home_ref(True), t, re.I)
                for t in (body_free, body_free.replace(chr(92), ""))):
            # (a cd with no argument is home for certain; an escaped letter, Us\ers, still names home)
            return MESSAGE
        soft = Ask(HOME_ASK_MESSAGE)
    # a quoted * or [ is literal (Bash does not glob inside quotes); where the quoting is not trusted, the unmasked words count too
    glob_text, glob_masked = globs or (text, masked)
    globbed = glob_words(glob_masked) + ([] if trust_quotes else
                                         glob_words(glob_text) + glob_words(glob_text.replace("\\", "")))
    if globbed and (re.search(HOME_CD, text, re.I) or any(home_glob(t) for t in globbed)):
        soft = soft or Ask(GLOB_MESSAGE)
    if any(glob_reaches_solis(t, cwd) for t in globbed + glob_words(glob_masked.replace("\\", ""))):
        return MESSAGE
    if re.search(PLUGINS, text, re.I) or protected("x", cwd) == PLUGIN_MESSAGE:
        return PLUGIN_MESSAGE
    # an escaped spelling (C:/Us\ers/me/.solis/python) is the same path once Bash drops the backslashes
    # (a quoted path with spaces is one word, so it is judged whole)
    abs_words = [unmask(t) for t in re.findall(ABS, masked, re.I)]
    flat_paths = [unmask(t) for t in re.findall(ABS, masked.replace(chr(92), ""), re.I)]
    flat_paths += [unmask(t) for t in re.findall(ABS, re.sub(r"\\(.)", r"\1", masked), re.I)]  # Bash escape pairs undone
    words = [t for t in re.split(r"[\s;&|<>(){}=,]+", text) if t] + abs_words + flat_paths
    # a whole quoted word is one path (joined to cwd when relative), as is a whole word with Bash escape pairs undone
    words += [unmask(t) for t in re.split(r"\s+", masked) + re.split(r"\s+", re.sub(r"\\(.)", r"\1", masked)) if t]
    if os.name == "nt":  # Git Bash spells C:/x as /c/x
        words += [m.group(1) + ":" + m.group(2) for m in (re.fullmatch(r"/([a-z])(/.*)", t, re.I) for t in words) if m]
    for token in dict.fromkeys(words):  # each word once: resolving a path is the slow part of a long command
        bare = not re.search(r"[\\/]", token)
        if (not bare or token.casefold() in FOLDER_NAMES) and (reason := protected(token, cwd)):  # a bare folder name can be a custom home
            return reason
        if not bare and re.search(r"\.claude[\\/]", token, re.I) and re.search(r"[*?\[$%]", token) and not (
                skills_ok and plain_skills_glob(token)):
            return MESSAGE  # a glob or variable under .claude could expand to a settings file
        # shortcut: a bare settings name only counts when the command names .claude (cd ~/.claude && ...);
        # cd via a variable ($CLAUDE_CONFIG_DIR) gets through, upgrade to real cd tracking if that shows up.
        if bare and ".claude" in text.casefold() and re.fullmatch(SETTINGS_NAME, windows_name(token).casefold()):
            return MESSAGE
    return pick([shim, soft])  # an AskOnce from shim_reason stays one


def split_commands(command):
    """The commands of a line, split at ; & | and newlines outside quotes."""
    parts = [""]
    for tok in re.findall(QUOTE_TOKEN, command):  # separators count only outside quotes
        if tok in (";", "&", "|", "\n"):
            parts.append("")
        else:
            parts[-1] += tok
    return parts


def read_only(command):
    """True only when every command in the line is a known reader and nothing is written or substituted."""
    command = re.sub(SAFE_REDIRECT, " ", command, flags=re.I)
    if re.search(RISKY, command):
        return False  # the quote-aware split below cannot be trusted here
    tokens = re.findall(QUOTE_TOKEN, command)
    if sum(map(len, tokens)) != len(command):
        return False  # an unclosed quote is the only character no token takes
    if any("\n" in tok for tok in tokens if tok[:1] in QUOTES):
        return False  # a newline inside quotes starts a new command for sed and other programs, though this split sees one
    plain = re.sub(PLAIN_VAR, "", command)  # a plain variable only reads a value; the rest is substitution or a write
    if re.search(r"[$`(){}]", plain) or ">" in plain or "<<" in plain:  # substitution, script blocks, writes, heredocs
        return False
    for part in split_commands(command):
        words = re.sub(r"[\"']", "", part).split()
        if not words: continue
        if re.search(r"[$%]", words[0]): return False  # a variable in command position can name any program
        names = tuple([re.split(r"[\\/]", words[0])[-1].casefold().removesuffix(".exe")] + [w.casefold() for w in words[1:]])
        if names[0] not in READERS and not any(names[:len(listing)] == listing for listing in LISTINGS):
            return False
        if names[0] == "sed" and any(re.search(r"\s", q) for q in re.findall(QUOTED_RUN, part)):
            return False  # a quoted sed script with a space holds more than one command, which the word split does not see
        if writes_or_runs(names, words):
            return False
    return True


def shell_reason(command, cwd, bash=True):
    folders, scanned = pin_cd(command, cwd, bash)
    reasons = [shell_scan(scanned, folder, bash) for folder in folders]
    reason = pick(reasons)
    return None if reason is None or read_only(command) else reason


def pick(found):
    """A block if any, else the first AskOnce, else the first Ask, else None."""
    return min(filter(None, found), key=lambda r: (isinstance(r, Ask), not isinstance(r, AskOnce)), default=None)


# A message that is one plain quoted literal is prose, not a path, so it is blanked before the checks read the command.
# The scanner reads quotes, parentheses and redirect &/| as the shell does: ANSI-C $'.., heredocs, here-strings, backticks, \' and (..) bail.
BAIL_TEXT = ("<<", "@'", '@"', "<#")  # $' is checked where it is unquoted, in split_words (inside quotes it is plain text)
QUOTES = ("'", '"')
GIT_FLAGS = (r"-[a-zA-Z]*m|--message", r"--message=")
GH_FLAGS = (r"-[btn]|--(?:body|title|notes|subject)", r"--(?:body|title|notes|subject)=")
RUN_FLAGS = (r"--(?:reason|request|then|said)", r"--(?:reason|request|then|said)=")  # solis run's text options
# what could make the text of a solis run a command: a variable, a redirect, another name or a name for a program
RUN_BAD = re.compile(r"\w+=|\\|[<>`$]|\b(?:export|declare|typeset|local|set|alias|function|source|eval|xargs|env|printf|read|"
                     r"shopt|trap|hash|command|builtin|sudo)\b", re.I)
GH_VERBS = ("pr", "issue", "release")
GH_ACTIONS = ("create", "edit", "comment", "review", "merge")
# A quoted end word, so nothing in the body expands. No body line may start with it: bash ends the heredoc there (also at X)).
MESSAGE_HEREDOC = re.compile(r"""\"\$\(cat[ \t]*<<[ \t]*'(\w+)'[ \t]*\n((?:(?!\1)[^\n]*\n)*)\1\n[ \t\n]*\)\"""")
MAX_MESSAGE_HEREDOCS = 20  # an unclosed one is scanned to the end, so many of them would be slow
# A word that can change what a name such as cat or git runs, so a message might still be run
RENAMER = re.compile(r"(?:function|(?:function|alias|env):.*|alias|.*\balias\..*|(?:set|new)-alias|sal|nal|hash|enable|eval|iex|"
                     r"invoke-expression|source|builtin|trap|shopt|autoload|import-module|ipmo|\$env:path.*)", re.I)
RENAMING_VARIABLE = re.compile(r"(?:(?:PATH|path|BASH_ENV|IFS|BASH_ALIASES|BASH_CMDS)(?:\+?=.*|\[.*)?|(?:aliases|functions|commands)\[.*)")
BEFORE_WORDS = ("then", "do", "else", "elif", "if", "while", "until", "!", "{", "time", "command", "exec", "nohup", "env",
                "-p", "--")


def add_part(word, kind, start, end, text):
    if kind == "plain" and word and word[-1][0] == "plain":  # adjacent plain characters are one part
        word[-1] = ("plain", word[-1][1], end, word[-1][3] + text)
    else:
        word.append((kind, start, end, text))


def quote_end(command, start):
    """Index just past the quote that closes the one at start, or None when it is unclosed or holds a bailed construct."""
    if command[start] == "'":
        close = command.find("'", start + 1)
        return None if close < 0 else close + 1
    j = start + 1
    while j < len(command) and command[j] != '"':
        if command[j] == "\\":
            if command[j + 1:j + 2] == '"':
                return None
            j += 2
        elif command[j] == "`":
            return None
        else:
            j += 1
    return None if j >= len(command) else j + 1


def split_words(command):
    """The commands of a shell line, each a list of words; a word is a list of parts (kind, start, end, text) where kind is
    'plain', "'" or '"'. None when the line holds a construct the scanner does not read as the shell does."""
    if any(bail in command for bail in BAIL_TEXT):
        return None
    commands, cmd, word, i = [], [], [], 0
    while i < len(command):
        c, end = command[i], i + 1
        if c == "\\":
            if command[i + 1:i + 2] in ("'", '"', "`"):
                return None
            end = min(i + 2, len(command))
            add_part(word, "plain", i, end, command[i:end])
        elif c in QUOTES:
            end = quote_end(command, i)
            if end is None:
                return None
            add_part(word, c, i, end, command[i + 1:end - 1])
        elif c == "`" or c == "$" and command[i + 1:i + 2] == "'":  # ANSI-C $'..' is decoded by bash, so the scanner bails
            return None
        elif c == "#" and not word:
            end = command.find("\n", i)  # a comment runs to the newline, which still ends the command
            end = len(command) if end < 0 else end
        elif c in "()" or c == "&" and (command[i - 1:i] in ("<", ">") or command[i + 1:i + 2] == ">") or c == "|" and (
                command[i - 1:i] == ">"):
            return None  # bash reads the word after these as an argument (cp $(x) git ..., cp a >& git ...), not a command
        elif c in " \t;&|\n":
            if word:
                cmd.append(word)
                word = []
            if c in ";&|\n" and cmd:
                commands.append(cmd)
                cmd = []
        else:
            add_part(word, "plain", i, end, c)
        i = end
    if word:
        cmd.append(word)
    if cmd:
        commands.append(cmd)
    return commands


def plain_word(word):
    """The text of a word that is exactly one plain part, else None."""
    return word[0][3] if len(word) == 1 and word[0][0] == "plain" else None


def literal(parts):
    """True when parts is exactly one quoted part, and a double-quoted one holds no $ (so its text is fixed)."""
    return len(parts) == 1 and parts[0][0] in QUOTES and not (parts[0][0] == '"' and "$" in parts[0][3])


def option_spans(words, flags, eq_flags):
    """(start, end) of each literal message that follows a message flag, or is the value of a `--flag=` word."""
    spans = []
    for i, word in enumerate(words):
        if len(word) == 2 and word[0][0] == "plain" and re.fullmatch(eq_flags, word[0][3]) and literal(word[1:]):
            spans.append((word[1][1], word[1][2]))
        elif i + 1 < len(words) and plain_word(word) and re.fullmatch(flags, plain_word(word)) and literal(words[i + 1]):
            spans.append((words[i + 1][0][1], words[i + 1][0][2]))
    return spans


def message_spans(words):
    """(start, end) of each message literal in one command: git commit -m, or gh pr|issue|release <verb> --body and the like."""
    name = plain_word(words[0])
    if name is None:
        return []
    name = re.split(r"[\\/]", name)[-1].casefold().removesuffix(".exe")
    texts = [plain_word(w) for w in words]
    if name == "git" and "commit" in texts:
        return option_spans(words, *GIT_FLAGS)
    if name == "gh" and len(texts) > 2 and texts[1] in GH_VERBS and texts[2] in GH_ACTIONS:
        return option_spans(words, *GH_FLAGS)
    return []


def run_text_spans(words):
    """(start, end) of the question text of a bare `solis run ...` (options, or wait's one literal); see without_messages."""
    word = plain_word(words[0])  # a bare name only: ./solis or a full path is another program
    if word is None or not re.fullmatch(rf"{CLI_NAME}(?:\.cmd)?", word.casefold()) or len(words) < 2 or plain_word(words[1]) != "run":
        return []
    texts = [plain_word(w) for w in words]
    spans = option_spans(words, *RUN_FLAGS)
    if texts[2:3] == ["wait"] and len(words) == 4 and literal(words[3]):
        spans.append((words[3][0][1], words[3][0][2]))
    return spans


def blank_spans(text, spans):
    """text with each (start, end) span replaced by empty quotes."""
    for start, end in sorted(spans, reverse=True):
        text = text[:start] + '""' + text[end:]
    return text


def bash3_safe(body):
    """False when macOS's bash 3.2, which counts quotes and parentheses in a heredoc inside $(..), might end it elsewhere:
    anything left open, $', a ) after a quote or backslash, or a quote or parenthesis after a # comment start."""
    quote, depth, odd, comment, escaped = "", 0, False, False, False
    for i, c in enumerate(body):
        if c == "\n":
            comment = False
        if comment and c in "'\"`()" or c == ")" and (odd or not depth):
            return False
        if escaped:
            escaped = False
            continue
        comment = comment or c == "#" and (i == 0 or body[i - 1] in " \t\n;&|(")
        if c == "\\" and quote != "'":
            odd = escaped = True
        elif quote:
            quote = "" if c == quote else quote
        elif c in "'\"`":
            quote, odd = c, True
        elif c in "()":
            depth += 1 if c == "(" else -1
    return not (quote or depth or escaped or "$'" in body)


def renames(commands, spans):
    """True when a word outside the message spans can change what a name runs: a function, alias, PATH, a sourced file..."""
    for words in commands:
        texts = ["".join(p[3] for p in w if (p[1], p[2]) not in spans).replace("\\\n", "").replace("\\", "") for w in words]
        if any(RENAMER.fullmatch(t) or RENAMING_VARIABLE.fullmatch(t) for t in texts) or (
                "command" in texts and "-p" in texts):
            return True
        first, rest = "", iter(texts)
        for t in rest:
            if re.fullmatch(r"\d*(?:>>?|<>?|&>>?)", t):
                next(rest, None)  # the redirect's target, not the command
            elif t not in BEFORE_WORDS and not re.match(r"\w+\+?=|\d*[<>]", t):
                first = t
                break
        if first == "." or first not in ("[", "[[") and re.search(r"[$*?\[{]", first):
            return True
    return False


def without_messages(command, platform=sys.platform, tool="PowerShell"):
    """command with each message literal replaced by '' (or unchanged, when the scanner bails or the text might still be
    run), so the checks read prose as prose."""
    if tool == "PowerShell" and re.search(r"[\u2018-\u201e]", command):
        return command  # PowerShell reads curly quotes as quotes, the scanner does not; to Bash they are plain characters
    # "$(cat <<'X' ... X)" is as fixed as a literal; it counts only when every one of them is a message
    text, heredocs = command, 0
    if "\0" not in command and "\r" not in command and command.count("<<") <= MAX_MESSAGE_HEREDOCS:
        if platform != "darwin" or all(bash3_safe(m[2]) for m in MESSAGE_HEREDOC.finditer(command)):
            text, heredocs = MESSAGE_HEREDOC.subn('"\0"', command)
    commands = split_words(text)
    if commands is None:
        return command
    spans = sorted((span for words in commands for span in message_spans(words)), reverse=True)
    runs = [span for words in commands for span in run_text_spans(words)
            if not re.search(r"[&|<>^\"\n]|%\w+%", text[span[0] + 1:span[1] - 1])]  # text that could still be read as shell is kept
    if runs and len(commands) == 1 and not RUN_BAD.search(blank_spans(text, runs)):  # one bare solis run, nothing else that could run it
        spans = sorted(spans + runs, reverse=True)
    if sum(text[start:end] == '"\0"' for start, end in spans) != heredocs or spans and renames(commands, set(spans)):
        return command
    for start, end in spans:
        text = text[:start] + "''" + text[end:]  # from the end, so the earlier offsets stay valid
    return text


# A5: a grep pattern is text, not a path. Only one quoted literal that names no folder is blanked.
GREP_FLAGS = r"-[abcEFGhHiIlLnoPqrRsvwxzZ]+"
RG_FLAGS = r"-[acFHiIlLnNoPqsSUuvwxz]+"  # rg's -r, -g, -t, -E and -M take a value
GREP_LONG = ("--extended-regexp", "--fixed-strings", "--perl-regexp", "--ignore-case", "--only-matching", "--line-number",
             "--recursive", "--count", "--text", "--invert-match", "--word-regexp", "--with-filename", "--no-filename",
             "--files-with-matches")
FOLDERISH = r"[a-z]:[\\/]|(?:^|[\s|=(:,'\"])/(?=[\w.*?\[$])|^\\\\"  # a drive, a leading / or a \\host path


def text_pattern(word, command):
    """True when a word is one quoted literal that cannot be read as a protected path."""
    if len(word) != 1 or word[0][0] not in QUOTES:
        return False
    text = command[word[0][1] + 1:word[0][2] - 1]  # the real text: the scanned copy has $(..) masked
    flat = text.replace("\\", "")
    return not (re.search(r"\$[({\w?$!@*#-]|`|HOME|USERPROFILE", text) or re.search(r"~|\.(?:solis|legion)|\.claude", flat, re.I)
                or re.search(FOLDERISH, text, re.I) or re.search(home_ref(True), text, re.I))


def pattern_words(words):
    """The words of one grep, egrep or rg command that are its pattern."""
    name = re.split(r"[\\/]", plain_word(words[0]) or "")[-1].casefold().removesuffix(".exe")
    if name not in ("grep", "egrep", "rg"):
        return []
    flags = RG_FLAGS if name == "rg" else GREP_FLAGS
    texts = [plain_word(w) for w in words]
    given = [i + 1 for i, t in enumerate(texts) if t and (t == "--regexp" or re.fullmatch(flags[:-2] + "]*e", t))]
    if given:
        return [words[i] for i in given if i < len(words)]
    if any(t and re.match(r"-[^-]*[ef]|--(?:regexp|file)", t) for t in texts):
        return []  # the pattern comes from -e or a file (or rg --files), so an operand is a path
    i = 1
    while i < len(words):
        t = texts[i]
        if t is None or not t.startswith("-"):
            return [words[i]]
        if re.fullmatch(r"-[ABCm]", t):
            i += 2
        elif re.fullmatch(flags, t) or re.fullmatch(r"-[ABCm]\d+", t) or t in GREP_LONG or re.match(r"--[\w-]+=", t):
            i += 1
        else:
            break  # an option that may take the next word as its value: blank nothing
    return []


@functools.lru_cache(maxsize=4)  # one command is scanned once per folder; a hook is one process per call
def without_patterns(command):
    """command with each grep pattern replaced by '', for the wildcard checks."""
    if not re.search(r"grep|\brg\b", command, re.I):
        return command
    # $(..) and harmless redirects (2>&1) are masked at the same length, since split_words bails on parentheses and >&
    commands = split_words(re.sub(SAFE_REDIRECT, lambda m: " " * len(m[0]),
                                  re.sub(r"\$\([^()\"'`]*\)", lambda m: "_" * len(m[0]), command), flags=re.I))
    spans = [(w[0][1], w[0][2]) for words in commands or [] for w in pattern_words(words) if text_pattern(w, command)]
    for start, end in sorted(spans, reverse=True):
        command = command[:start] + "''" + command[end:]
    return command


NUMERIC = r"x([0-9a-fA-F]{1,2})|([0-7]{1,3})|u\{([0-9a-fA-F]+)\}|u([0-9a-fA-F]{1,4})|U([0-9a-fA-F]{1,8})|N\{([^}]*)\}"
ANSI = re.compile(r"\\(?:" + NUMERIC + r"|c(.)|(.))", re.S)  # what Bash's $'..' decodes (plus \u{..} and \N{..} of other languages)
ANSI_NUM = re.compile(r"\\(?:" + NUMERIC + ")")  # codes only: the text copy keeps \c, \a and the like, which Windows paths hold
ANSI_SIMPLE = {"n": "\n", "t": "\t", "\\": "\\", "'": "'", '"': '"', "a": "\a", "b": "\b", "e": "\x1b", "E": "\x1b",
               "f": "\f", "r": "\r", "v": "\v", "?": "?"}


def ansi_char(m):
    hexa, octa, ubrace, u4, u8, name, ctrl, other = (m.groups() + (None, None))[:8]
    if hexa or ubrace or u4 or u8:
        return chr(int(hexa or ubrace or u4 or u8, 16))  # ValueError when out of range
    if octa:
        return chr(int(octa, 8) & 0xFF)
    if name is not None:
        try:
            return unicodedata.lookup(name)
        except KeyError:
            return m.group(0)  # not a name: leave it as it is
    if ctrl:
        return chr(ord(ctrl.upper()) ^ 64)
    return ANSI_SIMPLE.get(other, "\\" + other)


def decode_ansi(command):
    """(command with each unquoted Bash $'..' string decoded and put in double quotes, True when one is not well formed or
    holds a NUL, where Bash would cut the string). A $' inside single or double quotes is not ANSI-C quoting and is left alone."""
    out, i, state, bad = [], 0, None, False
    while i < len(command):
        c = command[i]
        if state == "'":
            state = None if c == "'" else state
        elif c == "\\" and i + 1 < len(command):
            out.append(command[i:i + 2])
            i += 2
            continue
        elif state == '"':
            state = None if c == '"' else state
        elif c == "$" and command[i + 1:i + 2] == "'":
            j = i + 2
            while j < len(command) and command[j] != "'":
                j += 2 if command[j] == "\\" else 1
            if j >= len(command):
                return "".join(out) + command[i:], True  # unterminated
            body = ANSI.sub(ansi_char, command[i + 2:j])
            bad = bad or "\0" in body
            out.append('"' + body.replace("\0", "").replace('"', '\\"') + '"')
            i = j + 1
            continue
        elif c in "'\"":
            state = c
        out.append(c)
        i += 1
    return "".join(out), bad


def shell_scan(command, cwd, bash=True):
    reasons = [scan_text(command, cwd, bash)]
    try:
        if "$'" in command:  # Bash decodes $'\x2e' before the command runs: judge the decoded text too
            decoded, bad = decode_ansi(command)
            reasons.append(scan_text(decoded, cwd, bash))
            if bad:
                reasons.append(Ask(GLOB_MESSAGE))  # unsure, so ask
        if "$'" in command or re.search(r"\\[xuUN0-7]", command):
            reasons.extend(decoded_copy_reasons(command, cwd, bash))
    except (ValueError, OverflowError):
        reasons.append(Ask(GLOB_MESSAGE))
    return pick(reasons)


def decoded_copy_reasons(command, cwd, bash=True):
    """Asks (never blocks) from the whole text with every numeric or named escape decoded (\\x2e, \\56, \\0056, \\u{2e}, \\N{FULL
    STOP}) and each $' turned into a plain quote. Any program may decode escapes (bash -c, python -c, printf | xargs), so this
    guess is made whatever runs: the full scan of the copy, and a path check on each of its words (a quoted path stays whole)."""
    out = []
    text = command.replace("$'", "'")
    for copy in (ANSI_NUM.sub(ansi_char, text), ANSI_NUM.sub(ansi_char, re.sub(r"\\0([0-7]{3})", lambda m: chr(int(m.group(1), 8)), text))):
        if copy == command:
            continue
        copy = re.sub(r"\x00[^\s\"']*", "", copy)  # a word ends at a NUL, as Bash cuts it; a NUL in a path breaks realpath on 3.9
        found = scan_text(copy, cwd, bash)  # (an echo -e \0NNN octal is the second copy)
        out.append(found if isinstance(found, Ask) or not found else Ask(found))
        for word in re.split(r"[\s;&|<>(){}=,]+", mask_quoted(copy, bash)):
            word = unmask(re.sub(r"\\\"|[\"']", "", word))  # \" is one quote to Bash: drop it whole, as scan_text's strip does
            if re.search(r"[\\/]", word) and (reason := protected(word, cwd)):
                out.append(Ask(reason))
    return out


def scan_text(command, cwd, bash=True):
    # An allowlist of readers, because each new write verb (mklink, fsutil, an interpreter) was a new bypass.
    # quotes may split a name (.claude/"settings".json); a shell expansion ({a,b}, $(..)) may hide one
    def expand(text, star="*"):
        dropped = re.sub(ASSIGNED_MKTEMP, r"\1", text)
        text = text if "mktemp" in dropped else dropped  # a mktemp left in the line may be a redefinition: keep its *
        while text != (text := re.sub(EXPANSION, star, text)): pass  # innermost first, until none is left
        return text, re.search(r"\$\(|<\(|`", text), re.sub(r"\$\(|<\(|`", star, text)

    def strip(text):  # \" is one quote to Bash (in or out of double quotes): drop it whole, not leave a backslash behind
        return re.sub(r"\\\"|[\"'`]", "", text)
    _, unparsed, expanded = expand(command)
    # the * that stands for an expansion is marked while masking, so a quoted "$(x)" still leaves a real glob
    _, _, marked = expand(command, EXPANSION_STAR)
    masked_expanded = mask_quoted(marked, bash).replace(EXPANSION_STAR, "*")
    trust = not re.search(RISKY, command)
    blanked = without_patterns(command) if bash and trust else command
    raw_globs = expanded_globs = None  # nothing blanked: the wildcard checks read the same text, so do not redo it
    if blanked != command:
        raw_globs = strip(blanked), strip(mask_quoted(blanked, bash))
        expanded_globs = expand(blanked)[2], mask_quoted(expand(blanked, EXPANSION_STAR)[2], bash).replace(EXPANSION_STAR, "*")
    found = [touched(strip(command), cwd, strip(mask_quoted(command, bash)), trust, raw_globs),
             touched(expanded, cwd, masked_expanded, trust, expanded_globs, skills_ok=expanded == command)]
    reason = pick(found)
    # unsure, so ask: a substitution it could not parse, in a command that names home anywhere, could build any path
    if not reason and unparsed and (re.search(HOME_CD, command, re.I) or re.search(home_ref(), command, re.I)
                                    or at_or_above_home(cwd)):
        reason = Ask(GLOB_MESSAGE)
    return reason


# G3: `solis security <mode>` from Claude only when it tightens; the CLI refuses as well (it sees no terminal).
SOLIS_SECURITY = rf"(?:\b{CLI_NAME}(?:\.cmd)?|\b{CLI_NAME}_cli)\s+security\s+(automatic|sandboxed|manual)\b"
RANK = {"automatic": 0, "sandboxed": 1, "manual": 2}
SECURITY_MESSAGE = "Loosening security is done only by you, in your own terminal: solis security <mode>."
SECURITY_ASK_MESSAGE = ("This command mentions solis security with a part Solis cannot read ($, `, {, % or brackets), "
                        "so it cannot tell whether it loosens security. Allow it only if it does not change Solis's security mode.")


def security_reason(command):
    try:
        sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        from installer.paths import solis_home
        with open(os.path.join(solis_home(os.environ), "security.json"), encoding="utf-8-sig") as f:
            current = json.load(f).get("mode")
    except (ImportError, OSError, RuntimeError, ValueError, AttributeError):
        current = None
    floor = RANK.get(current, RANK["manual"])  # unrecorded counts as strictest: Claude can only tighten
    flat = re.sub(r"[\"'`\\]", "", command)  # quotes, escapes
    flat = re.sub(r"\$\{\w+:?[-=+?/#%]", "{ ", flat)  # ${x:-solis}: the default may be the CLI name, so it reads as a word
    # `security` as a whole word only, so file names like installer/security.py do not count
    # fail closed: a security command with a shell expansion ($X, $(..), {a,b}, %X%) has a target the guard can't read
    words = list(re.finditer(r"(?<![\w./\\-])security(?![\w./\\-])", flat, re.I))
    # $? is only a number, so it is ignored when no `security` is given a mode or anything else, by the line or by xargs
    bare = not re.search(r"\b(?:xargs|parallel)\b", flat, re.I) and all(
        re.compile(r"[ \t]*(?:$|[;&|\n])").match(flat, m.end()) for m in words)
    # the CLI name as a whole word: solis-shop and my-solis are other names (a folder or .cmd around it still counts)
    named = re.search(rf"(?<![\w-]){CLI_NAME}(?:\.cmd)?(?![\w-])|\b{CLI_NAME}_cli\b", flat, re.I)
    # solis $X: the word may be `security`, and what follows may be a mode or a second unreadable word
    after = re.sub(r"^[ \t]+\S+", "", flat[named.end():]) if named else ""
    if named and (words and re.search(r"[$`{%]|\(", command.replace("$?", "") if bare else command)
                  or re.match(r"[ \t]+[$`{%(]", flat[named.end():]) and re.search(
                      r"[$`{%(]|\b(?:automatic|sandboxed|manual)\b", after, re.I)):
        return Ask(SECURITY_ASK_MESSAGE)
    for target in re.findall(SOLIS_SECURITY, flat, re.I):
        if RANK[target.lower()] < floor:
            return SECURITY_MESSAGE
    return None


# G4: running the installer with a mode that loosens security. Claude may only tighten, so this asks; a read or a mention is silent.
# The words are read as a shell would split them, so wrappers (env, sudo, timeout ...) and bash -c strings are looked through.
INSTALLERS = ("install.sh", "install.ps1")
SHELLS = ("sh", "bash", "zsh", "dash", "ksh", "powershell", "pwsh")
ARG_WRAPPER_OPTIONS = {"sudo": ("-u", "-g", "-C", "-p", "-h", "-r", "-t"), "env": ("-u", "-C", "-S"),
                       "timeout": ("-s", "-k")}  # options that take their value in the next word
WRAPPERS = tuple(ARG_WRAPPER_OPTIONS)
PLAIN_WRAPPERS = ("exec", "command", "nohup", "time", "&")
LOOSER_MODES = ("automatic", "sandboxed")
UNREADABLE_CHARS = "$`%{"
LOOSER_MESSAGE = ("This command runs Solis's installer with automatic or sandboxed mode, which loosens security. "
                  "Claude cannot loosen security: only you can, in your own terminal.")
UNREADABLE_MESSAGE = ("This command runs Solis's installer with a safety mode Solis cannot read ($, `, %, { or quotes "
                      "around it), so it cannot tell whether it loosens security. Run it in your own terminal.")


def _word(token):
    return token.strip("\"'")


def _base(token):
    return re.split(r"[\\/]", _word(token))[-1].lower().removesuffix(".exe")


def _skip_wrappers(words):
    """The words after leading assignments and wrapper programs such as env, sudo or timeout."""
    i = 0
    while i < len(words):
        base, word = _base(words[i]), _word(words[i])
        if re.match(r"\w+=", word) or base in PLAIN_WRAPPERS:
            i += 1
        elif base in WRAPPERS:
            i += 1
            while i < len(words):
                t = _word(words[i])
                if t in ARG_WRAPPER_OPTIONS[base]: i += 2
                elif t.startswith("-") or re.match(r"\w+=", t) or re.fullmatch(r"\d+[smhd]?", t): i += 1
                else: break
        else:
            break
    return words[i:]


def _installer_args(words):
    """(script name, the words after it) when these words run the installer, else None."""
    if not words: return None
    base = _base(words[0])
    if base in INSTALLERS: return base, words[1:]
    if base in SHELLS:  # sh install.sh, powershell -File install.ps1, & path\install.ps1 ...
        for k, w in enumerate(words[1:], 1):
            if _base(w) in INSTALLERS: return _base(w), words[k + 1:]
    if re.fullmatch(r"python[\d.]*|py", base):  # python -m installer, py -3 -m installer
        for k in range(1, len(words) - 1):
            if _word(words[k]) == "-m" and _word(words[k + 1]) == "installer": return "installer", words[k + 2:]
    return None


def _flag_reason(args, ps1):
    """The Ask for a --security / -Security value that loosens or cannot be read (any unambiguous prefix works).
    A single dash only counts for install.ps1: argparse (install.sh, python -m installer) rejects -s."""
    for k, token in enumerate(args):
        m = re.fullmatch(r"(-{1,2})([A-Za-z][\w-]*)(?:[=:](.*))?", _word(token))
        if not m or (m.group(1) == "-" and not ps1) or not "security".startswith(m.group(2).lower()): continue
        value = m.group(3) if m.group(3) is not None else (_word(args[k + 1]) if k + 1 < len(args) else "")
        value = _word(value)
        if any(c in value for c in UNREADABLE_CHARS): return Ask(UNREADABLE_MESSAGE)
        if value.lower() in LOOSER_MODES: return Ask(LOOSER_MESSAGE)
    return None


def installer_reason(command):
    for part in split_commands(command):
        try: words = _skip_wrappers(shlex.split(part, posix=False))  # posix=False keeps Windows backslashes
        except ValueError: continue  # an unclosed quote runs nothing
        if words and _base(words[0]) in SHELLS:
            for k in range(1, len(words) - 1):
                if _word(words[k]).lower() in ("-c", "-command"):  # the run inside a bash -c or -Command string
                    reason = installer_reason(_word(words[k + 1]))
                    if reason: return reason
                    break
        found = _installer_args(words)
        reason = _flag_reason(found[1], found[0] == "install.ps1") if found else None
        if reason: return reason
    return None


# A3: `solis update` downloads and runs code, so each run is asked and no saved rule answers it.
UPDATE_MESSAGE = ("This updates Solis on this computer. It downloads the newest released version from Solis's GitHub page "
                  "and runs its installer, which may also install newer versions of tools Solis needs, such as Python or "
                  "Node. Your security mode stays as it is")
# the fallback for what the word reading misses (eval, xargs, Start-Process, start, a script path)
UPDATE_TEXT = rf"(?<![\w-])(?:{CLI_NAME}(?:\.cmd|\.exe)?|{CLI_NAME}_cli(?:\.py)?)[\s,]+(?:-\w+[\s,@(]+)*update(?![\w.-])"
BEFORE_PROGRAM = ("then", "do", "else", "elif", "if", "while", "until", "!", "{")
SINGLE_OR_DOUBLE = r"\"(?:\\.|[^\"\\])*\"|'[^']*'"
SUBSTITUTED = r"\$\(([^()]*)\)|`([^`]*)`|\(([^()]*)\)"  # $(..), backticks, plain parentheses; each innermost
NESTING = 20  # substitutions deeper than this are not read, so they ask
# shortcut: a longer command that holds the words is asked without reading its structure, which is too slow for the hook
READ_LIMIT = 5000
# escaped quotes and #-comments (group 1); quoted strings are matched so a # inside one stays
QUOTE_OR_COMMENT = r"[\\`][\"']|\\.|\"(?:\\.|[^\"\\])*\"|'[^']*'|((?<![^\s;&|(])#[^\n]*)"
# a pipe into something that runs what it reads
PIPED_TO_SHELL = (r"\|&?\s*(?:(?:sudo|env|nohup)\s+)?(?:[^\s|;&\"']*[\\/])?"
                  r"(?:sh|bash|zsh|dash|ksh|pwsh|powershell|cmd|xargs|iex|invoke-expression)(?:\.exe)?(?![\w.-])")


def names_update(text):
    """True when the text, quotes and escapes dropped, holds `solis update`."""
    bare = re.sub(r"[\"'`]", "", text)
    return any(re.search(UPDATE_TEXT, t, re.I) for t in (bare.replace("\\", ""), bare.replace("\\", "/")))


def update_reason(command):
    """AskOnce when a command runs `solis update`; a mention of it is silent."""
    if not re.search(CLI_NAME, re.sub(r"[\"'`\\\r\n]", "", command), re.I):
        return None  # every reading below needs the name, so most commands cost nothing here
    # each nested shell string is read again in up to four readings per level, so the cost multiplies with the depth
    if len(re.findall(r"(?<!\S)(?:-[a-z]*c|-command|//?c)(?![\w-])", re.sub(r"[\"'`\\]", "", command), re.I)) > NESTING:
        return AskOnce(UPDATE_MESSAGE)
    if len(command) > READ_LIMIT:
        return AskOnce(UPDATE_MESSAGE) if names_update(command) else None
    command = without_heredocs(command)
    # a line continuation (\ in Bash, ` in PowerShell) is read both ways: a closing backtick can also end a line
    joined = re.sub(r"`\r?\n", " ", re.sub(r"\\\r?\n", "", command))
    # also without escaped quotes and comments, so an apostrophe in either cannot hide a run
    plain = [re.sub(QUOTE_OR_COMMENT, lambda m: "" if m[1] or m[0][1:] in QUOTES and m[0][0] in "\\`" else m[0], t)
             for t in (command, joined)]
    return next(filter(None, map(_update_run, dict.fromkeys([command, joined, *plain]))), None)


def _update_run(command):
    """update_reason for one reading of the command."""
    if re.search(PIPED_TO_SHELL, re.sub(SINGLE_OR_DOUBLE, "''", command), re.I) and names_update(command):
        return AskOnce(UPDATE_MESSAGE)
    # what $(..) and backticks hold runs too, except inside single quotes
    live = re.sub(SINGLE_OR_DOUBLE, lambda m: "''" if m[0][0] == "'" else m[0], command)
    for _ in range(NESTING):
        found = re.findall(SUBSTITUTED, live)
        if not found:
            break
        for dollar, tick, _plain in found:
            if (dollar or tick) and (reason := update_reason(dollar or tick)):
                return reason
        # a judged substitution drops out; plain parentheses stay readable inside the $(..) around them
        live = re.sub(SUBSTITUTED, lambda m: "_" if m[3] is None else f" ; {m[3]} ; ", live)
    else:
        if names_update(command):
            return AskOnce(UPDATE_MESSAGE)
    for part in split_commands(command):
        try: words = shlex.split(part, posix=False)
        except ValueError: continue  # an unclosed quote runs nothing
        first = 0  # an index, not repeated slicing: a long run of keywords must stay fast
        while first < len(words) and (words[first].lstrip("(") in BEFORE_PROGRAM or not words[first].lstrip("(")):
            first += 1
        words = _skip_wrappers([w.lstrip("(") for w in words[first:first + 1]] + words[first + 1:])
        if not words or words[0].startswith("#"): continue
        base = _base(words[0])
        inner = None
        if base in SHELLS or base == "cmd":
            for k in range(1, len(words) - 1):
                if re.fullmatch(r"-[a-z]*c|-command|//?c", _word(words[k]), re.I):
                    rest = words[k + 1]
                    inner = _word(rest) if rest[:1] in QUOTES else " ".join(words[k + 1:])
                    if reason := update_reason(inner): return reason
                    break
        if inner is not None:
            continue  # the string the shell runs was judged above
        args = [re.split(r"[<>]", _word(w))[0].rstrip(")") for w in words[1:]]
        if re.fullmatch(r"python[\d.]*|py", base):
            k = next((k for k in range(len(args) - 1) if args[k] == "-m" and args[k + 1] in ("installer.solis_cli", "installer.legion_cli")), None)
            args = [] if k is None else args[k + 2:]
        elif base not in PROGRAMS:
            args = []
        if args[:1] == ["update"]:
            # a -h after a comment or a redirect is not an option of this run
            end = next((k for k, w in enumerate(words[1:]) if w.startswith("#") or re.search(r"[<>]", w)), len(args))
            if not {"-h", "--help"} & set(args[:end]):
                return AskOnce(UPDATE_MESSAGE)
        # shortcut: a program name held in a variable (& $cmd update) cannot be read, so it is not caught
        elif base not in ("git", "gh") and names_update(part) and (
                base not in READERS or writes_or_runs([base, *(w.casefold() for w in words[1:])], words)):
            return AskOnce(UPDATE_MESSAGE)
    return None


# Limits for the full reading (see too_complex), far above what a person or Claude writes
MAX_COMMAND = 40000  # Windows itself stops a command line at 32767 characters
MAX_SEPARATORS = 3000  # / and \: resolving paths, and matching long runs of them, is the slowest part


def named_block(command, cwd):
    """The block for a protected path written out in the command; the cheap part of the full reading."""
    flat = re.sub(r"[\"'`]", "", command)
    flat += "\n" + re.sub(r"(?<![\w.:\\/-])/([a-z])/", r"\1:/", flat, flags=re.I)  # and with Git Bash's /c/ as c:/
    slashed = flat.replace("/", "\\").casefold()
    root = os.environ.get("CLAUDE_PLUGIN_ROOT")
    if re.search(PLUGINS, flat, re.I) or root and ntpath.normpath(root).casefold() in slashed:
        return PLUGIN_MESSAGE
    named = re.search(SOLIS_NAME, flat, re.I)
    words = re.findall(r"[^\s;&|<>()=,]+", flat)
    if any(re.search(r"[\\/]", w) and (re.search(DEVNAME, w, re.I) or os.name == "nt" and re.match(
            r"/proc/(?:sys|cygdrive)(?:/|$)", w, re.I)) for w in words) or named and re.search(BARE_CD, flat, re.I):
        return MESSAGE
    # settings files, Solis's folder, its terminal command, a wildcard under .claude, a device path
    spelled = r"\.claude\.?(?:[\\/]{1,9}\.){0,4}[\\/]{1,9}settings(?:\.[\w-]{1,30})?\.json(?![\w-])"  # .claude/./ and \"
    written = "|".join((SETTINGS, spelled, SOLIS_VAR, rf"\.local[\\/]+bin[\\/]+{CLI_NAME}(?:\.cmd)?(?![\w.-])",
                        r"\.claude[\\/][^\s;&|]{0,80}[*?\[$%]", r"[\\/]{2}[?.][\\/]|[\\/]\?\?[\\/]"))
    by_name = (named and re.search(home_ref(True), flat, re.I)
               or ".claude" in slashed and re.search(rf"(?<![\w.\\/-]){SETTINGS_NAME}(?![\w-])", flat, re.I))
    if re.search(written, flat, re.I) or by_name or any(h in slashed for h in solis_homes(cwd)):
        return MESSAGE
    # and the working folder: inside a protected folder only a plain reader passes, and .solis at or above home is Solis's
    here = pick([protected("settings.json", cwd), protected("x", cwd)])
    if here and not read_only(command):
        return here
    return MESSAGE if named and at_or_above_home(cwd) else None


SCRIPT_ASK = ("This command writes a file whose text names Claude's or Solis's settings, and may run that file, so Solis cannot tell "
              "what happens to them. Check the text before you allow it")


def file_writes():
    """engine.shell_words, which tells the text a command only writes to a file from the commands the shell runs."""
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from engine import shell_words
    return shell_words


def check(tool, args, data):
    cwd = data.get("cwd") if isinstance(data.get("cwd"), str) else os.getcwd()
    if tool in FILE_TOOLS:
        path = args.get("notebook_path" if tool == "NotebookEdit" else "file_path")
        if not isinstance(path, str):
            raise ValueError("file tool call without a path")
        return protected(path, cwd) or transcript_write(path, cwd)
    command = shell_command(tool, args)
    if tool == "Bash" and "<<" in command:  # a command that only writes text to a file: the file's name is judged, not the text
        command = file_writes().without_written_text(command)
    if too_complex(command, MAX_COMMAND, separators=MAX_SEPARATORS):
        found = pick([named_block(command, cwd), security_reason(command)])
        if found is None or isinstance(found, Ask):
            update = update_reason(command) and AskOnce(f"{UPDATE_MESSAGE}. {TOO_COMPLEX}")
            found = pick([found, update, AskOnce(TOO_COMPLEX)])
        return found
    command = without_messages(command, tool=tool)

    def judge(text):
        return pick([security_reason(text), installer_reason(text), shell_reason(text, cwd, tool != "PowerShell"),
                     transcript_shell(text, cwd)])
    found = judge(command)
    # only the text of a file it writes first is stopped, and the Write tool may write the same text: ask (a long one stays blocked,
    # since a second reading takes as long as the first)
    if found and not isinstance(found, Ask) and tool == "Bash" and "<<" in command and len(command) <= SHORT_COMMAND:
        written = file_writes().written_text(command)
        if written:  # the write lines and what follows are judged apart, or a later end word would make commands look like text
            lines = written[0][:len(written[0]) - len(written[1])]
            if isinstance(pick([judge(lines), judge(written[1])]) or Ask(""), Ask):
                found = AskOnce(SCRIPT_ASK)
    if found is None or isinstance(found, Ask):  # last, and only without a block: a slow reading here can never lose one
        found = pick([found, update_reason(command)])
    return found


run_guard("settings-guard", check)
