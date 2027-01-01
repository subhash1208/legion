"""What needs the user's yes (deploying, spending, undoing nothing) and whether a recorded yes still holds."""
import base64
import datetime
import fnmatch
import functools
import hashlib
import json
import os
import re
from pathlib import Path

from engine import powershell_plain, shell_words
from installer import paths
from installer.floor import write_atomic

KINDS = ('deploy', 'spend', 'irreversible', 'install')
VALID_MINUTES = 60

# Patterns run on one command part with quotes and backslashes stripped, case-insensitive.
# "@" stands for the gap between a tool and its verb: any option tokens, each with an optional value
# (kubectl -n prod delete, terraform -chdir=x apply, aws --profile p s3 rb, git -C x push).
GAP = r'(?:\s+-\S+(?:\s+[^-\s]\S*)?)*\s+'
PATTERNS = {
    'irreversible': [
        r'\bterraform@destroy', r'\bpulumi@destroy', r'\bkubectl@delete', r'\baws@s3@rb\b',
        r'\bgcloud\b.*\bdelete\b', r'\bdrop\s+(table|database|schema)\b', r'\bvercel@(remove|rm)\b',
        r'\bheroku@apps:destroy', r'\bkubectl@rollout@undo\b', r'\bvercel\b.*\brollback\b',
        r'\bheroku\b.*\brollback\b', r'\bdropdb\b', r'\bgit@push\b.*\s(?:--force(?![\w-])|-f\b)'],
    'spend': [
        r'\bvercel@domains@buy\b', r'\baws@ec2@run-instances\b', r'\bgcloud@compute@instances@create\b',
        r'\baz@vm@create\b'],
    'deploy': [
        r'\brender@deploys@create\b',  # host CLIs, git push to a host: see host_deploys, push_deploys
        r'\bdokku\b.*\b(deploy|apps:create|git:sync|git:from-image|ps:rebuild)\b', r'\bgcloud\b.*\bdeploy\b',
        r'\b(cdk|sam|serverless|sls)@deploy\b', r'\baws@cloudformation@(deploy|create-stack|update-stack)\b',
        r'\bterraform@apply\b', r'\bpulumi@up\b', r'\bkubectl@(apply|create|rollout@(?!undo\b)|set@image)',
        r'\bhelm@(install|upgrade)\b',
        r'\baz\b.*\b(deploy|up)\b', r'\bdocker@push\b', r'\b(npm|pnpm|yarn)@publish\b', r'\btwine@upload\b',
        r'\bcargo@publish\b', r'\bgh@release@create\b', r'\b(npm|pnpm|yarn|bun)@run@deploy\S*', r'\bmake@deploy\S*',
        r'\b(yarn|bun)@deploy\S*', r'\bprisma@migrate@deploy\b', r'\bsupabase@db@push\b'],
    # commands that print setting values into the chat: always blocked (no yes of the user's can allow them to Claude)
    'secret': [r'\bvercel@env@pull\b', r'\bvercel@env@(?:ls|list)\b.*\s--(?:decrypt|show-values|values)\b',
               r'\bheroku@config(?!:(?:set|unset)\b)(?::\w+)?(?=\s|$)', r'\brailway@(?:variables?|vars?)\b',
               r'\bnetlify@env(?::|@)(?:list|get)\b', r'\b(?:fly|flyctl)@secrets@(?:list|ls)\b'],
    'install': [r'\bclaude(?:-code)?(?:\.exe|\.cmd)?@mcp@add(?:-json|-from-claude-desktop)?\b',
                r'\bclaude(?:-code)?(?:\.exe|\.cmd)?@plugins?@(?:install|i)\b',
                r'\bclaude(?:-code)?(?:\.exe|\.cmd)?@plugins?@marketplace@add\b'],
}
PATTERNS = {k: [re.compile(p.replace('@', GAP), re.I) for p in v] for k, v in PATTERNS.items()}
# a redirect that writes no file (2>&1, > /dev/null)
SAFE_REDIRECT = r'\d*>>?\s*(?:&(?:\d+|-)|/dev/null|\$null|nul)(?![\w./-])'
# the MCP config files as one path segment: not part of a longer name, optional NTFS stream, trailing dots
MCP_FILE = r'(?<![\w.-])\.(?:mcp|claude)\.json(?![\w-])(?!\.\w)'
CONFIG = 'config'  # the install target that approves an install whose tool cannot be named
CLAUDE_NAMES = {'claude', 'claude-code'}
VALUE_FLAGS = {'-s', '--scope', '-t', '--transport', '-e', '--env', '-H', '--header'}
MCP = {
    # present tense and nouns count (bulk_deletes, schedule_deletion); past tense (list_removed_items) usually names a read
    'irreversible': r'(?:^|_)(?:delet|destroy|drop|remov|purg|terminat|wip|reset)(?:e|es|s|ing|ion|ping|ting)?(?:_|$)|rollback',
    'spend': r'buy|purchase|subscription|billing|create_or_transfer_domain|create_sandbox|generate_ai_gateway',
    'deploy': r'deploy|promote|publish|assign_alias|rolling_release|create_git_project|connect\w*repo',
    # install_status, install_info ... read a state; they need no yes even with a get prefix
    'install': r'(?:^|_)install(?:s|ing|ation)?(?:_|$)(?!(?:status|state|info|check|list|progress|version)(?:_|$))'
               r'|(?:^|_)add_(?:mcp|server|plugin)(?:_|$)',
}
# shortcut: a read never needs a yes, unless the name also holds an action word (get_and_delete_x)
READ_WORDS = {'get', 'list', 'read', 'search', 'describe', 'query', 'count', 'aggregate', 'fetch'}
ACTION_WORDS = {'delete', 'remove', 'destroy', 'drop', 'buy', 'purchase', 'subscribe', 'publish', 'promote', 'rollback',
                'deploy', 'create', 'update', 'set', 'send', 'purge', 'terminate', 'wipe', 'reset', 'install'}
SOLIS_RUN = r'^\s*(?:\S*/)?(?:solis|legion)(?:\.cmd|_cli)?\s+run\b'  # the old legion name too: both write the same state file
LOG_KEEP, LOG_CHECK = 10, 5
BUDGET = 60_000  # base work units per kinds() / install_targets() call; every part, word, recursion and substitution is charged
PER_CHAR = 1  # plus this per character, so long but ordinary commands (a 400-line heredoc) fit while blow-ups stay bounded
MAX_PART = 10_000  # a longer part is not matched against the patterns (a regex may backtrack on it)
MAX_VALUE = 1_000  # a variable longer than this is unknown: fail closed if it is used as more than text (it also bounds `$x$x$x`)

MAX_COMMAND = 100_000  # a longer command is not parsed (the hook runs on every call, and nothing real is this long): fail closed
PER_PART = 270  # plus this per command part (a line, or one side of ; & |), for up to MAX_PARTS parts: a 2,000-line heredoc fits
SUB_COST = 4  # parts' worth of budget per substitution, for up to MAX_SUBS of them
MAX_SUBS = 200
MAX_PARTS = 900  # bounds the time one call may take (about 1 s per million units)

# Readers: commands that only print or search, so the text they name is not a command. A reader with one of its options below
# runs a program or writes a file, and is classified like any other command. Anything not listed is not a reader.
READERS = {'grep', 'rg', 'cat', 'less', 'more', 'head', 'tail', 'ls', 'echo', 'printf', 'type', 'get-content', 'gc',
           'findstr', 'select-string', 'jq', 'wc', 'diff', 'stat'}
GIT_QUIET = {'commit', 'log', 'show', 'diff', 'grep', 'status'}
FIND_RUNS_OR_WRITES = {'-exec', '-execdir', '-ok', '-okdir', '-delete', '-fprint', '-fprint0', '-fprintf', '-fls'}
READER_OPTIONS = {'grep': {'--pre'}, 'rg': {'--pre', '--hostname-bin'}, 'git': {'--open-files-in-pager', '--output', '--ext-diff'},
                  'less': {'--log-file', '--LOG-FILE'}, 'find': FIND_RUNS_OR_WRITES, 'sort': {'--compress-program'},
                  'base64': {'--decode'}}
READER_SHORT_OPTIONS = {'git': ('-O',), 'less': ('-o', '-O')}  # may carry their value without a space (-Osurge)
BARE_NAME = re.compile(r'[a-z0-9][a-z0-9_-]*')  # a reader must be named plainly: ./grep or grep.cmd may be anything


def _dangerous(word, names):
    """True when an option word is one of `names`, or an abbreviation of a long one (GNU tools and git accept
    `--compress-prog` for `--compress-program`)."""
    name = word.split('=')[0]
    return name in names or name.startswith('--') and len(name) > 2 and any(n.startswith(name) for n in names)

# Pipes: the left side is classified as commands unless every stage to its right is one of these plain readers of stdin
HARMLESS_STDIN = {'grep', 'egrep', 'fgrep', 'rg', 'head', 'tail', 'sort', 'uniq', 'wc', 'cut', 'tr', 'tee', 'jq', 'yq', 'less', 'more',
                  'cat', 'column', 'fmt', 'fold', 'nl', 'od', 'xxd', 'base64', 'md5sum', 'sha1sum', 'sha256sum', 'sha512sum',
                  'diff', 'findstr', 'select-string', 'out-string', 'out-host', 'measure-object', 'sort-object', 'select-object',
                  'convertfrom-json'}  # and format-*
# shells, for a -c script inside a part (see part_deploys)
SHELLISH = {'bash', 'sh', 'zsh', 'dash', 'ash', 'ksh', 'ksh93', 'mksh', 'csh', 'tcsh', 'fish', 'busybox', 'cmd', 'powershell',
            'pwsh', 'script'}
LANGUAGES = {'python', 'python3', 'py', 'node', 'deno', 'bun', 'ruby', 'perl', 'php'}
LANGUAGE_FLAGS = {'-c', '-e', '-r', '-p', '--eval'}
LEFT_TEXT = re.compile(r'\s*(?:(?:echo|printf|write-output|write-host)\s+)?', re.I)

# Host CLIs that deploy: the words or flags that deploy, and the help flags that quiet a run. A tool's name is its basename
# without .cmd/.ps1/.exe/.bat or @version (see _tool). surge and gh-pages are in STRICT below, and fail closed.
_HELP = {'--help', '-h'}
HOSTS = {
    'vercel': ('deploy --prod promote redeploy', _HELP | {'--version', '-v', '-V'}), 'netlify': ('deploy', _HELP),
    'fly': ('deploy --deploy launch', _HELP), 'flyctl': ('deploy --deploy launch', _HELP), 'railway': ('up redeploy', _HELP),
    'wrangler': ('deploy publish', _HELP), 'firebase': ('deploy', _HELP),
    'heroku': ('deploy container:release container:push', _HELP),
}
# a bare `vercel` deploys; these first words (after the options) are its other commands and name no deploy of their own
VERCEL_OTHER = {'login', 'logout', 'whoami', 'link', 'env', 'logs', 'inspect', 'ls', 'list', 'build', 'dev', 'pull', 'domains',
                'dns', 'certs', 'teams', 'switch', 'project', 'projects', 'alias', 'help', 'init', 'bisect', 'git', 'integration',
                'secrets', 'telemetry', 'open', 'remove', 'rm', 'rollback'}
VERCEL_VALUE_OPTIONS = {'--token', '-t', '--scope', '-S', '--cwd', '--global-config', '-Q', '--local-config', '-A', '--team', '-e',
                        '--env', '-b', '--build-env', '-m', '--meta'}
# surge and gh-pages fail closed: any whole word naming them in a part deploys, unless the tool's own quiet word is the only
# thing after it, or it is only an argument (cd surge, npm i surge, --title surge)
STRICT = {'surge': _HELP | {'--version', '-v', 'login', 'logout', 'whoami', 'token', 'plan', 'account', 'list', 'ls'},
          'gh-pages': _HELP | {'--version', '-V'}}
PLAIN_ARG_OF = {'cd', 'mkdir', 'rmdir', 'ls', 'cat', 'rm', 'cp', 'mv', 'touch', 'code', 'test', '['}
GIT_PLAIN = {'checkout', 'switch', 'branch', 'clone', 'add', 'rm', 'mv'}
PKG_PLAIN = {'install', 'i', 'add', 'remove', 'uninstall', 'rm'}
TEXT_OPTIONS = {'--title', '-t', '-m', '--message', '--body', '-b'}
DEPLOY_REMOTES = {'heroku', 'dokku', 'render', 'deploy', 'production', 'prod', 'live'}
ALIASES = {'netlify-cli': 'netlify', '@netlify/cli': 'netlify', 'firebase-tools': 'firebase', '@railway/cli': 'railway',
           '@vercel/cli': 'vercel'}
PREFIXES = {'env', 'sudo', 'time', 'nohup', 'exec', 'command', 'nice', 'xargs'}

# Patterns for reading the text of a command
WIN_PATH = re.compile(r"""^[("'`{$]*(?:[A-Za-z]:\\|\.{1,2}\\|\\\\)|(?<=[\w.-])\\[\w.-]+\.(?:exe|cmd|bat|ps1|com)\b""", re.I)  # linear at any length
SUBSTITUTION = re.compile(r'[$<>]\(|`')
SUBSTITUTION_PS = re.compile(r'[$<>]\(')
SUBSTITUTIONS = re.compile(r'\$\(|`|<\(|>\(')
QUOTE_MARKS = re.compile('[' + chr(34) + chr(39) + ']')
ANSI_C = re.compile(r"\$'((?:[^'\\]|\\.)*)'")
ESCAPES = {'n': '\n', 't': '\t', 'r': '\r', 'a': '\a', 'b': '\b', 'e': '\x1b', 'f': '\f', 'v': '\v'}
SHELL_KEYWORDS = {'if', 'then', 'elif', 'else', 'while', 'until', 'do', '!', '{', '(', 'builtin'}
HIDDEN_WORD = re.compile(r'''["']*\$\{?\w''')  # a command word that is still a $NAME or ${NAME} expansion
UNKNOWN_VALUE = re.compile(r'\bprintf\s+-v\s+(\w+)|\b(?:read|mapfile|readarray)\b(.*)|\b(?:declare|typeset|local)\s+-\w*n\w*\s+(\w+)')
ASSIGNMENT = re.compile(r"(?:(?:export|set|declare|local|typeset)\s+(?:-\w+\s+)?)?\$?(\w+)\s*=\s*('[^']*'|\"[^\"]*\"|\S*)")
QUOTED = re.compile(r"'([^']*)'|" + chr(34) + '([^' + chr(34) + ']*)' + chr(34))


class Unchecked(set):
    """What kinds() returns for a command too long or too costly to check: every kind (fail closed), marked so the hook
    can say why instead of asking for four yeses."""


class UncheckedTargets(list):
    """What install_targets() returns when the budget ran out: [None], marked so the hook can say the command is too long
    instead of that the tool's name is unknown."""


class _Spent(Exception):
    """The budget ran out: the caller fails closed (kinds: every kind, install_targets: unknown)."""


_left = [None]  # the units left in the running kinds() / install_targets() call; None outside one (the run-guard hook splits freely)


def _charge(units=1):
    if _left[0] is not None:
        _left[0] -= units
        if _left[0] < 0:
            raise _Spent


def _part_count(command):
    """The parts of the command as Bash reads it; MAX_PARTS when Bash cannot split it, so that the readings decide."""
    try:
        return len(_split_command(command))
    except shell_words.Unclear:
        return MAX_PARTS


def _within_budget(command, work, spent):
    """work() with the budget for this command: its value, or `spent` when the budget runs out."""
    try:
        # one budget for the Bash and the PowerShell reading (so twice the per-reading terms); lines count too (PowerShell reads
        # a backtick-newline as one part); each substitution body is classified on its own
        _left[0] = BUDGET + 2 * (PER_CHAR * len(command) + PER_PART * min(_part_count(command) + command.count(chr(10)), MAX_PARTS))             + SUB_COST * PER_PART * min(len(SUBSTITUTION.findall(command)), MAX_SUBS)
        return work()
    except (_Spent, shell_words.Unclear):  # out of budget, or an unclosed quote: fail closed
        return spent
    finally:
        _left[0] = None


def flat(text):
    """Quotes and backslashes stripped, as settings-guard G3 does, so `ter"raform` still reads terraform."""
    return re.sub('["\'`]', '', text).replace(chr(92), '')


def is_solis_run(raw):
    """True for a plain `solis run ...` part: no substitution, redirect or subshell outside single quotes.
    `.<backslash>solis run` and `solis.cmd run` count."""
    # only $( and backticks run inside double quotes, so a double-quoted span without them is plain text
    literal = re.sub(r"'[^']*'|\"(?:(?!\$\(|`)[^\"])*\"", '', raw)
    if re.search(r'[$`()<>{}]', literal):
        return False
    return bool(re.match(SOLIS_RUN, re.sub(r'["\'`]', '', raw).replace(chr(92), '/'), re.I))


def split_command(command):
    """The command's parts (cached: the same text is split by several checks), as a new list."""
    out = list(_split_command(command))
    _charge(1 + len(command) // 10 + len(out))
    return out


def _split_command(command):
    return _scan(command)[0]


_dialect = [shell_words.BASH]  # how split_command reads the command now; under_each_dialect() runs a check under both


IGNORED_READING = {'Bash': shell_words.POWERSHELL, 'PowerShell': shell_words.BASH}  # the shell the tool does not run
OWN_READING = {'Bash': shell_words.BASH, 'PowerShell': shell_words.POWERSHELL}  # the shell a tool runs; others read as Bash


def _unclear_in(command, dialect):
    """True when `dialect` cannot split the command (an open quote, substitution or brace)."""
    try:
        _scan_in(command, dialect)
    except shell_words.Unclear:
        return True
    return False


def _unclear_in_own_shell(command, tool):
    """True when the shell the tool runs cannot split the raw command."""
    return _unclear_in(command, OWN_READING.get(tool, shell_words.BASH))


def _text_kinds(command):
    """The kinds found in the command's text cut at every ; | & and line end, quotes or not, plain readers (grep "vercel deploy")
    left out. A plain search, for the shell reading that is Unclear and so cannot tell which words are commands."""
    pieces = {p for t in readings(command) for p in re.split(r'[;|&\n]+', t) if p.strip() and not is_reader(p)}
    found = {k for k, ps in PATTERNS.items() if any(p.search(piece) for piece in map(flat, pieces) for p in ps)}
    return found | ({'deploy'} if any(map(part_deploys, map(slashed, pieces))) else set())


def under_each_dialect(check, tool=None):
    """[check() read as Bash, check() read as PowerShell], None for a reading that is Unclear. Bash and PowerShell split the
    same text differently, so every check runs under both and the caller combines the results (kinds: the union). The
    reading of the shell the tool does not run is left out when it is Unclear: the command runs in the tool's own shell."""
    ignored = IGNORED_READING.get(tool)
    out = []
    try:
        for d in shell_words.DIALECTS:
            _dialect[0] = d
            try:
                out.append(check())
            except shell_words.Unclear:
                if d != ignored:
                    out.append(None)
    finally:
        _dialect[0] = shell_words.BASH
    return out


def _scan(command):
    return _scan_in(command, _dialect[0])


@functools.lru_cache(maxsize=256)
def _scan_in(command, dialect):
    """(the command's parts, the separator before each part after the first); see shell_words.split. Raises Unclear."""
    return shell_words.split(command, dialect)


def is_reader(raw):
    """True for a part that only reads or prints (grep, cat, `git commit -m ...`): what it names is text, not a command.
    A substitution inside it, or find -exec / -delete, still runs something, so those stay classified."""
    if SUBSTITUTIONS.search(raw):
        return False
    words = QUOTE_MARKS.sub('', raw).split()
    if not words:
        return False
    first = words[0].casefold()
    if not BARE_NAME.fullmatch(first):
        return False  # a path or a suffix may name any program
    second = words[1] if len(words) > 1 else ''
    if not (first in READERS or first == 'find' or first == 'git' and second in GIT_QUIET):
        return False  # anything unknown is not a reader
    options = [w.replace(chr(92), '') for w in words[1:]]
    dangerous = READER_OPTIONS.get(first, set())
    shorts = READER_SHORT_OPTIONS.get(first, ())
    return not any(_dangerous(w, dangerous) or w.startswith(shorts) or first in ('less', 'more') and w.startswith('+')
                   for w in options)




def readings(command):
    """The command normalised both ways a continuation can be read: as a space and as nothing (bash joins `cl\\<LF>aude`
    into claude). Callers look for actions in every reading."""
    return list(dict.fromkeys(normalise(command, glue) for glue in (' ', '')))


def normalise(command, glue=' '):
    r"""The command as the shell reads it, so no spelling hides an action: a `\`+newline (bash) or backtick+newline
    (PowerShell) continuation becomes `glue` (a space; see `readings`), and outside single quotes a backslash before a letter, digit or hyphen is
    dropped (`c\laude` is claude). A word that is a Windows path (`C:\x\claude.exe`, `.\claude`, `\\srv\x`, `npm\claude.cmd`)
    keeps its backslashes as separators. Idempotent."""
    text = re.sub(r'(?:\\|`)\r?\n', glue, command)
    out = []
    for i, span in enumerate(re.split(r"('[^']*')", text)):  # odd items are single-quoted: left as they are
        if i % 2 == 0:
            span = ''.join(w if chr(92) not in w or w.isspace() or WIN_PATH.search(w) else re.sub(r'\\(?=[A-Za-z0-9-])', '', w)
                           for w in re.split(r'(\s+)', span))
        out.append(span)
    return ''.join(out)


def slashed(text):
    """Quotes stripped and backslashes turned into slashes, so a Windows path to claude.exe keeps its folder boundaries."""
    return re.sub(r'''["'`]''', '', text).replace(chr(92), '/')


def win_name(segment):
    """One path segment as Windows opens it: NTFS stream suffix and trailing dots and spaces dropped, case folded."""
    return re.sub(r'^(.*?):.*$', r'\1', segment).rstrip('. ').casefold()


GLUED = re.compile(r"\s*\$\w+=(?!['\"])(.*)")  # `$x=vercel --prod`: a command glued to an assignment (a quoted value is text)


def parts(command, norm=flat):
    """The command's parts (flat), `solis run ...` itself and plain readers left out."""
    ps = [p for p in split_command(command) if p.strip()]
    if any(len(p) > MAX_PART for p in ps):
        raise _Spent
    ps += [m[1] for m in map(GLUED.match, ps) if m and m[1].strip()]
    ps = [p for p in ps if not is_solis_run(p) and not is_reader(p)]
    _charge(sum(20 + len(p) // 20 for p in ps))  # the patterns run on each; a part costs about 20 word-steps of time
    return [norm(p) for p in ps]




@functools.lru_cache(maxsize=4096)
def _tool(word):
    """The tool a word names: basename without .cmd/.ps1/.exe/.bat and @version, an npm package name mapped to its CLI."""
    full = re.sub(r'(?<=.)@[^@/]*$', '', word.casefold())
    name = re.sub(r'\.(?:cmd|ps1|exe|bat)$', '', full.split('/')[-1])
    return ALIASES.get(full) or ALIASES.get(name, name)




def _command_index(words):
    """Where the command is: after VAR=x words; env / sudo / time / nohup / exec / command / nice / xargs and their options;
    npx / bunx / yarn / pnpm (dlx, exec) / npm exec|x and their flags, including a bare `--`."""
    i = 0
    while i < len(words):
        tool = _tool(words[i])
        if words[i] in SHELL_KEYWORDS:  # `if X`, `then $X`, `do X`, `! X`, `{ X; }`: the command comes after
            i += 1
        elif re.match(r'\w+=', words[i]):
            i += 1
        elif tool in PREFIXES:
            i += 1
            while i < len(words) and (words[i].startswith('-') or re.match(r'\w+=', words[i])):
                i += 2 if words[i] in ('-u', '-n', '-g') else 1
        elif tool in ('npx', 'bunx', 'pnpm', 'yarn') or tool == 'npm' and words[i + 1:i + 2] in (['exec'], ['x']):
            i += 1 + (words[i + 1:i + 2] in (['dlx'], ['exec'], ['x']))
            while i < len(words) and words[i].startswith('-'):
                i += 1
        else:
            break
    return i




def _substitutions(text):
    """The bodies of the outermost $( ), <( ), >( ) and backticks in the text, parentheses matched (a nested one stays inside its body)."""
    out, pos = [], 0
    while (m := (SUBSTITUTION if _dialect[0] == shell_words.BASH else SUBSTITUTION_PS).search(text, pos)):  # PowerShell: a backtick is an escape
        if m.group() == '`':  # up to the next backtick (an unclosed one runs to the end)
            end = next((j for j in range(m.end(), len(text)) if text[j] == '`' and text[j - 1] != chr(92)), len(text))
            out.append(text[m.end():end])
            pos = end + 1
            continue
        depth, end = 1, m.end()
        while end < len(text) and depth:
            depth += {'(': 1, ')': -1}.get(text[end], 0)
            end += 1
        out.append(text[m.end():end - (depth == 0)])
        pos = end
    return out


def part_deploys(raw, depth=0):
    """host_deploys, strict_deploys or push_deploys for one command part. Substitutions ($( ), <( ), >( ), backticks,
    ${x:-$( )}) are classified as commands of their own, and `$ ( ) < > { }` split words so `x=$(surge` shows surge.
    A shell runner's -c script is read as the parts of the script; scripts nest up to 5 deep, a deeper one counts as a deploy."""
    if depth >= 5:
        return True
    if any(part_deploys(p, depth + 1) for body in _substitutions(raw) for p in split_command(body)):
        return True
    words = re.sub(r'[$()<>{}]', ' ', raw).strip().rstrip(';').split()
    _charge(len(words))
    tools = [_tool(w) for w in words]
    shell_at = next((n for n, t in enumerate(tools) if t in SHELLISH), len(words))
    pwsh_at = next((n for n, t in enumerate(tools) if t in ('powershell', 'pwsh')), len(words))
    j = next((n for n in range(shell_at + 1, len(words)) if re.fullmatch(r'-[a-z]*c|/[a-z]*[ck]|-co\w*', words[n], re.I)
              or n > pwsh_at and re.fullmatch(r'-e|-ec|-enc\w*', words[n], re.I)), None)
    if j is not None:  # a shell runner's script (bash -lc, cmd /k, powershell -Co, -enc <base64>): read its parts
        script = ' '.join(words[j + 1:])
        if j > pwsh_at and re.fullmatch(r'-e|-ec|-enc\w*', words[j], re.I):
            try:
                script = base64.b64decode(words[j + 1], validate=True).decode('utf-16-le')
            except (IndexError, ValueError):
                return True  # cannot be read: fail closed
        return any(part_deploys(p, depth + 1) for p in split_command(script))
    if _is_plain_use(words):
        return False
    text = ' '.join(words)
    return strict_deploys(words) or host_deploys(text) or push_deploys(text)


def _is_plain_use(words):
    """True when the part only names a tool as an argument: cd, mkdir, rm, git checkout, npm install, pip install ..."""
    i = _command_index(words)
    cmd = _tool(words[i]) if i < len(words) else ''
    second = words[i + 1].casefold() if i + 1 < len(words) else ''
    runner_install = i > 0 and _tool(words[i - 1]) in ('yarn', 'pnpm', 'bun') and cmd in PKG_PLAIN
    git_plain = cmd == 'git' and second in GIT_PLAIN
    package_plain = cmd in ('npm', 'pnpm', 'yarn', 'bun') and second in PKG_PLAIN
    pip_plain = cmd in ('pip', 'pip3') and second == 'install'
    return cmd in PLAIN_ARG_OF or runner_install or git_plain or package_plain or pip_plain


# Known limit: a classifier cannot see a deploy done inside a script file (`./deploy.sh`).
def strict_deploys(words):
    """surge or gh-pages named anywhere in the part deploys, except as the value of a text option (--title, --body) or with
    its own quiet word right after it and no deploy word later. A name inside a `name=value` word counts too."""
    last_deploy = max((k for k, w in enumerate(words) if w in ('deploy', '--prod')), default=-1)
    option = None
    for k, w in enumerate(words):
        option = w.split('=')[0] if w.startswith('-') else option  # the last option up to this word
        # the word, its part after `=`, `+` or `!` (less +!cmd), and a short option's attached value (-Osurge)
        names = {w.split('=')[-1], *re.split('[=+!]', w), re.sub(r'^-[A-Za-z](?=\w)', '', w)}
        for quiet in (STRICT.get(_tool(n)) for n in names):
            if quiet is None:
                continue
            quiet_word = k + 1 < len(words) and words[k + 1] in quiet
            if not (option in TEXT_OPTIONS or quiet_word and last_deploy < k + 2):
                return True
    return False


def _vercel_word(args):
    """The first word of vercel's arguments that is not an option or an option's value, or None."""
    skip = False
    for a in args:
        if skip:
            skip = False
        elif a in VERCEL_VALUE_OPTIONS:
            skip = True
        elif not a.startswith('-'):
            return a.casefold()
    return None


def host_deploys(raw):
    """True when one command part runs a host CLI so that it deploys: a deploy word after it. A help or version flag as the
    last word means no deploy."""
    words = raw.split()
    at = next((i for i, w in enumerate(words) if _tool(w) in HOSTS), None)
    if at is None:
        return False
    tool = _tool(words[at])
    deploy, quiet = HOSTS[tool]
    args = words[at + 1:]
    # a help flag quiets the run only as the last word after plain subcommand words (fails closed: `deploy --image -h`)
    if (args and args[-1] in quiet and not any(a.startswith('-') for a in args[:-1])) \
            or tool == 'vercel' and args[:1] in (['logs'], ['inspect']):  # quiet only as the very first word
        return False
    if tool == 'vercel' and at == _command_index(words) and _vercel_word(args) not in VERCEL_OTHER:
        return True  # a bare `vercel`, `vercel --yes` or `vercel ./dist` deploys
    alias_set = tool == 'vercel' and 'alias set' in ' '.join(args)
    return alias_set or any(a in deploy.split() or a.endswith((':deploy', ':promote')) or tool == 'vercel' and a.startswith('--prod=')
                            for a in args)


def push_deploys(raw):
    """True for `git push <remote>` where the remote is named for a host (heroku-staging counts) or is a heroku or dokku URL."""
    words = raw.split()
    git = next((i for i, w in enumerate(words) if _tool(w) == 'git'), None)
    if git is None or 'push' not in words[git:]:
        return False
    args = words[words.index('push', git) + 1:]
    repo = next((a[7:] if a.startswith('--repo=') else args[n + 1] for n, a in enumerate(args)
                 if a.startswith('--repo=') or a == '--repo' and n + 1 < len(args)), None)  # --repo wins wherever it is
    remote, skip = (repo or '').casefold(), False
    for a in args if repo is None else ():  # else the first word that is not an option or an option's value
        if skip:
            skip = False
        elif a in ('-o', '--push-option', '--receive-pack', '--exec'):
            skip = True
        elif not a.startswith('-'):
            remote = a.casefold()
            break
    return not {'--dry-run', '-n'} & set(args) and (remote in DEPLOY_REMOTES or remote.startswith('heroku-')
                                                    or bool(re.search(r'git\.heroku\.com|(?:^|//)dokku@|^dokku@', remote)))


def _names_config_by_pattern(word):
    """A glob that matches the MCP config's name, or a variable that may build a .json name."""
    name = word.split('/')[-1].casefold()
    if any(c in name for c in '*?[') and any(fnmatch.fnmatchcase(n, name) for n in ('.mcp.json', '.claude.json')):
        return True
    # only the last segment can become the config's name; a variable in a parent folder cannot
    last = re.split(r'[\\/]', word)[-1]
    # shortcut: a %VAR% counts only when a dot or another variable follows it; the Bash reading of a Windows path drops its
    # backslashes (%APPDATA%/x/p.json becomes %APPDATA%xp.json), and neither Bash nor PowerShell expands %VAR% anyway
    variable = '$' in last or re.search(r'%[^%\s]+%(?=[.%$]|$)', last)
    return bool(variable) and last.rstrip('.: ').casefold().endswith('.json')


def _names_mcp_config(raw):
    """True when one command part names .mcp.json or .claude.json other than as a plain reader would (cat, grep, git diff ...):
    a redirect into it, or any other command that has it among its words, by name, glob or variable. Such a command may
    write the config."""
    text = re.sub(SAFE_REDIRECT, ' ', slashed(raw), flags=re.I)
    targets = re.findall(r'>>?([^<>|&;]*)', text)
    if any(re.search(MCP_FILE, ' ' + t, re.I) or any(map(_names_config_by_pattern, t.split())) for t in targets):
        return True  # a reader redirected into the file still writes it
    if is_reader(raw):
        return False
    return bool(re.search(MCP_FILE, text, re.I)) or any(map(_names_config_by_pattern, text.split()))


def _canonical(words):
    """plugins is plugin, and i is install, as `claude plugin --help` lists them."""
    if words[:1] == ['plugins']:
        words = ['plugin'] + words[1:]
    return words[:1] + ['install'] + words[2:] if words[:2] == ['plugin', 'i'] else words


def _scope_skipped(rest):
    """The words after an optional -s/--scope value (the only flag allowed before a name)."""
    if rest[:1] and rest[0] in ('-s', '--scope'):
        return rest[2:]
    return rest[1:] if rest[:1] and rest[0].startswith('--scope=') else rest


def _install_part_target(raw):
    """(is an install, its target or None) for one command part. The target is known only when the part has one claude word,
    no quote, backtick or substitution, and the name comes right after `mcp add`, `mcp add-json`, `plugin install` or
    `plugin marketplace add` (a -s/--scope value may sit between). Anything else is an install of an unknown tool."""
    words = slashed(raw).split()
    # `$(claude`, `(claude`, `{claude`, backtick and `x=$(claude` still start a claude command
    bare = [re.split(r'[=(`{]', w)[-1].strip(')};`') for w in words]
    plain_words = [re.split(r'[=(`{]', w.replace(chr(92), ''))[-1].strip(')};`') for w in re.sub(r'''["'`]''', '', raw).split()]  # backslashes gone
    named = lambda w: w.split('/')[-1].casefold().removesuffix('.exe').removesuffix('.cmd') in CLAUDE_NAMES
    at = [i for i, w in enumerate(bare) if named(w) or named(plain_words[i])]
    installs, target = False, None
    for i in at:
        pos, j, rest = [], 0, words[i + 1:]
        _charge(len(rest))
        while j < len(rest):  # the first words that are not flags, for telling what the command is
            t = rest[j]
            if t == '--':
                break
            if t.startswith('-'):
                j += 1 if '=' in t or t not in VALUE_FLAGS else 2
                continue
            pos.append(t)
            j += 1
        lead = _canonical([x.casefold() for x in pos[:3]])
        if lead[:2] in (['mcp', 'add'], ['mcp', 'add-json'], ['mcp', 'add-from-claude-desktop'], ['plugin', 'install']) or \
                lead == ['plugin', 'marketplace', 'add']:
            installs = True
            verbs = 3 if lead == ['plugin', 'marketplace', 'add'] else 2
            after = _scope_skipped(rest[verbs:]) if _canonical([x.casefold() for x in rest[:verbs]]) == lead[:verbs] else []
            if lead[1] != 'add-from-claude-desktop' and after and not after[0].startswith('-'):
                target = after[0]
    plain = not re.search(r'''["'`]|\$\(''', raw)
    unreadable = not target or '$' in target or '`' in target or target.casefold() == CONFIG  # a variable or substitution names it, or it is the reserved word: unknown
    return installs, target if installs and len(at) == 1 and plain and not unreadable else None


def install_targets(command, depth=0, tool=None):
    """One entry per install part of the command: the tool it installs, or None when it cannot be read from the part
    (flags before the name, quotes, a substitution, several claude words, an edit of the MCP config). Every reading of a
    continuation counts: the targets are combined, so an unknown (None) in either is kept. Over budget: UncheckedTargets([None])."""
    if _unclear_in_own_shell(command, tool):
        return UncheckedTargets([None])
    found = _within_budget(command, lambda: under_each_dialect(lambda: _install_targets(command, depth), tool), None)
    if found is None or None in found:
        return UncheckedTargets([None])
    return list(dict.fromkeys(t for targets in found for t in targets))


def _install_targets(command, depth):
    if depth >= 5:
        return [None]  # nested too deep to read: unknown
    if len(command) > MAX_COMMAND:
        return [None]
    _charge(20)
    found, unfolded, inner = _views(command)
    per_reading = [_targets(r) for r in found]
    base = per_reading[0] if len(per_reading) == 1 else list(dict.fromkeys(t for f in per_reading for t in f))
    more = [t for u in unfolded for t in _targets(u)] + [t for e in inner for t in _install_targets(e, depth + 1)]
    return base + [t for t in dict.fromkeys(more) if t not in base]


FOR_HEADER = re.compile(r'\s*for\s+\w+\s+in\b')


def _targets(command):
    out = []
    parts = split_command(command)
    # `for f in *` only lists words (a glob there is not an edit of .mcp.json) when the loop's own parts, up to `done`, are readers
    plain = set()
    for n, p in enumerate(parts):
        if FOR_HEADER.match(p):
            rest = parts[n + 1:]
            body = [re.sub(r'^\s*(?:do|then|else)\s+', '', q) for q in rest[:rest.index(' done') if ' done' in rest else len(rest)]]
            if all(not q.strip() or is_reader(q) for q in body):
                plain.add(n)
    for n, raw in enumerate(parts):
        if not raw.strip() or is_solis_run(raw) or n in plain:
            continue
        _charge(20)  # each part costs about 20 word-steps of time, as in kinds
        is_install, target = (False, None) if is_reader(raw) else _install_part_target(raw)
        if is_install or _names_mcp_config(raw):
            out.append(target)
    # backstop: more install commands in the text than names read from it (one hidden in `${...}` or a odd quoting)
    texts = slashed(command)
    seen = sum(len(p.findall(texts)) for p in PATTERNS['install'])
    if out and seen > len(out):
        out.append(None)
    return out




def _literals(text):
    """Every quoted string in the text, and the strings inside those."""
    out = []
    for m in QUOTED.finditer(text):
        _charge(1 + len(m.group()) // 10)
        body = m.group(1) if m.group(1) is not None else m.group(2)
        out += [body] + _literals(body)
    return out


def _is_plain_reader(stage):
    """True when a pipe stage is a known harmless reader of stdin (HARMLESS_STDIN), with none of its dangerous options and no
    substitution or grouping. Anything else, however it is spelled or wrapped, is not."""
    stage = stage.strip().lstrip('&').strip()  # `|&` leaves its & on the stage
    if re.search(r'\$\(|`|<\(|>\(|[{(]', stage):
        return False
    for norm_ in (flat, slashed):
        words = norm_(stage).split()
        _charge(1 + len(words))
        if not words:
            return False
        tool, args = words[0].casefold(), words[1:]
        if not BARE_NAME.fullmatch(tool) or not (tool in HARMLESS_STDIN or tool.startswith('format-')):
            return False  # a path or a suffix (./grep, grep.cmd) may name any program
        if any(_dangerous(w, READER_OPTIONS.get(tool, ())) or w.startswith(READER_SHORT_OPTIONS.get(tool, ())) for w in args) \
                or tool in ('less', 'more') and any(w.startswith('+') for w in args) \
                or tool == 'base64' and any(w == '-D' or re.fullmatch(r'-[a-z]*d[a-z]*', w) for w in args) \
                or tool == 'diff' and '-' not in args:
            return False
    return True


def _piped_to_shell(text):
    """The texts piped into something that may run them (`echo surge . | sh`, `| timeout 5 sh`, `| awk ...`): in each pipeline,
    the stages before every stage that is not a plain reader of stdin (see _is_plain_reader), since the left side may be
    run as commands. Only the stages since the previous such stage (itself included, it may be an echo) are returned."""
    parts, seps = _scan(text)
    _charge(len(parts))
    out, last = [], 0  # last: the pipeline's start, then the previous stage that is not a plain reader (it may itself be an echo)
    for n, part in enumerate(parts):
        if n == 0 or '|' not in seps[n - 1]:
            last = n
        elif not _is_plain_reader(part):
            left = '|'.join(parts[last:n])
            last = n
            if left.strip():
                out.append(re.sub(chr(34) + '|' + chr(39), '', left[LEFT_TEXT.match(left).end():]))  # echo x | prints text
    return out


def _ansi_c(body):
    """The text of a $'...' string with \\xHH, \\NNN, \\uHHHH, \\n, \\t and the other escapes decoded."""
    def one(m):
        e = m.group(1)
        if e[0] in 'xuU':
            return chr(int(e[1:], 16)) if len(e) > 1 else chr(92) + e  # no digits: left as text
        return chr(int(e, 8) & 255) if e[0] in '01234567' else ESCAPES.get(e, e)
    return re.sub(r'\\(x[0-9a-fA-F]{1,2}|u[0-9a-fA-F]{1,4}|U[0-9a-fA-F]{1,8}|[0-7]{1,3}|.)', one, body)


# node -e code that requires only local files or core modules and names no tool is plain: it runs no command, and its text is
# not read as shell (an apostrophe or escape in it would make the whole command unreadable)
NODE_CODE = re.compile(r'(\bnode\s+(?:-e|--eval)\s+)(?:"((?:[^"\\]|\\.)*)"|\'([^\']*)\')')
NODE_REQUIRE = re.compile(r"""require\(\s*(['"])([^'"\\]+)\1\s*\)""")
NODE_MODULES = {'fs', 'path', 'assert', 'util', 'os'}
NODE_BAD = ('process', 'global', 'constructor', 'prototype', 'eval', 'import', 'module', 'reflect', 'proxy', '__', 'child_',
            'spawn', 'exec', 'fork', 'shell', 'worker', 'dlopen', 'wasm', 'rmsync', 'unlink', 'rmdir', '`', '$(')
NODE_TOOLS = set(HOSTS) | set(STRICT) | {'terraform', 'pulumi', 'kubectl', 'aws', 'gcloud', 'az', 'helm', 'cdk', 'sam', 'serverless',
                                          'sls', 'drop', 'dropdb', 'dokku', 'render', 'git', 'docker', 'npm', 'pnpm', 'yarn', 'bun',
                                          'twine', 'cargo', 'gh', 'make', 'prisma', 'supabase', 'claude', 'mcp', 'env', 'config',
                                          'secrets'}
NODE_TOOL_WORD = re.compile(r'\b(?:' + '|'.join(map(re.escape, sorted(NODE_TOOLS, key=len, reverse=True))) + r')\b', re.I)


def _plain_code(code):
    """True when a node -e string runs no command: its requires are local files or core modules, and no risky word appears."""
    if any(w in code.lower() for w in NODE_BAD) or 'Function' in code or NODE_TOOL_WORD.search(code):
        return False
    mods = NODE_REQUIRE.findall(code)
    return len(mods) == code.count('require') and all(m[1].startswith(('./', '../')) or m[1] in NODE_MODULES for m in mods)


def _plain_node_code(part):
    """`part` with each plain `node -e` code string replaced by an empty one (see _plain_code)."""
    return NODE_CODE.sub(lambda m: m.group(1) + "''" if _plain_code(m.group(2) or m.group(3) or '') else m.group(0), part)


def unfold(command):
    """(the command with $'...' decoded, $IFS read as a space and earlier NAME=value assignments filled in; the inner texts:
    what is piped into a shell, and the strings of `python -c` style code that runs a command). Each is classified as a
    command too, so `X=surge; $X .`, `surge$IFS.`, `$'\\x73urge' .` and `echo surge . | sh` do not hide a deploy."""
    text = ANSI_C.sub(lambda m: _ansi_c(m.group(1)), command)
    text = re.sub(r'\$\{IFS[^}]*\}|\$IFS(?!\w)', ' ', text)
    env, big, out, inner_texts = {}, set(), [], _piped_to_shell(text)

    def value(m, printed):
        name = m.group(1) or m.group(2)
        if name in big and not printed:  # unknown, and more than printed: it may be a command
            raise _Spent
        return env.get(name, m.group(0))

    for part in split_command(text):
        _charge(20)  # each part is matched, as in kinds
        printed = is_reader(part) and not inner_texts

        def fill(m):
            return value(m, printed)
        part = re.sub(r'\$\{(\w+)\}|\$(\w+)', fill, part)
        out.append(part)
        # read, mapfile, printf -v and declare -n anywhere in the part (`if read X`, `while read X`, `! read X`) set a
        # variable to something unknown: its name stays unresolved, and an unresolved command word is blocked.
        # Whole words only (`already X` is not `read X`); a stray match only makes a name unknown, which fails closed.
        unknown = list(UNKNOWN_VALUE.finditer(part))
        for m in unknown:
            for name in [m.group(1) or m.group(3)] if m.lastindex != 2 else re.findall(r'(?<![\w-])\w+', m.group(2)):
                env.pop(name, None)  # a name already marked too long to check (big) keeps that mark: it stays fail-closed
        assigned = ASSIGNMENT.fullmatch(part.strip())
        if unknown and assigned:  # X="... read ...": the value is not trusted, and the old one must not linger
            env.pop(assigned.group(1), None)
            assigned = None
        if assigned and len(assigned.group(2)) > MAX_VALUE:
            big.add(assigned.group(1))
        elif assigned:
            env[assigned.group(1)] = assigned.group(2).strip('\'"')
    out = [_plain_node_code(part) for part in out]
    for part in out:  # python -c "..." and the like: every string in code that runs a command is a command too
        words = slashed(part).split()
        if any(_tool(w) in LANGUAGES for w in words[:3]) and LANGUAGE_FLAGS & set(words):
            inner_texts += _literals(part)
    return chr(10).join(out), inner_texts


def _views(command):
    """(readings, unfolded texts, inner texts) of one command, found once for both _command_kinds and install_targets."""
    found = readings(command)
    unfolded = [unfold(r) for r in found]
    return found, [u[0] for u in unfolded], list(dict.fromkeys(t for u in unfolded for t in u[1]))


def _command_kinds(command, depth=0, plain=False):
    """The kinds one shell command needs: its readings and unfolded text, then every inner text unfold() pulled out of it
    (piped into a shell, a string of code that runs a command), each classified the same way down to 5 levels (deeper: a
    deploy)."""
    if depth >= 5:
        return set(KINDS)
    _charge(20)
    found, (shown, unfolded, inner) = set(), _views(command)
    for text in dict.fromkeys(shown + unfolded):
        for part in parts(text):
            found |= {k for k, ps in PATTERNS.items() if any(p.search(part) for p in ps)}
        if any(map(part_deploys, parts(text, slashed))):
            found.add('deploy')
    for text in unfolded:  # a command word still `$X` after filling in is unknown: fail closed
        for part in split_command(text):
            words = part.split()
            at = _command_index(words)
            if not plain and at < len(words) and HIDDEN_WORD.match(words[at]) and '=' not in words[at]:  # `$x=1` assigns
                raise _Spent
    for text in inner:
        found |= _command_kinds(text, depth + 1, plain)
    for text in dict.fromkeys(shown + unfolded):  # what runs inside $( ), backticks, <( ), >( ) is a command of its own
        for body in dict.fromkeys(_substitutions(text)):
            found |= _command_kinds(body, depth + 1, plain)
    return found


def kinds(tool_name, tool_input):
    """Every kind of approval the call needs, as a set."""
    found = set()
    if tool_name.startswith('mcp__memory__'):  # memory housekeeping; validate-memory guards it
        return found
    if tool_name.startswith('mcp__'):
        name = re.sub(r'(?<=[a-z0-9])(?=[A-Z])', '_', tool_name.split('__')[-1]).lower()  # createDeployment
        found = {k for k, p in MCP.items() if re.search(p, name)}
        words = name.split('_')
        if words[0] in READ_WORDS and not ACTION_WORDS & set(words):
            found = set()
    elif tool_name in ('Bash', 'PowerShell', 'Monitor') and isinstance(tool_input.get('command'), str):
        command = tool_input['command']
        if len(command) > MAX_COMMAND:
            return Unchecked(KINDS)  # too long, or out of budget: every kind of yes, since the hook checks only the kinds returned
        if _unclear_in_own_shell(command, tool_name):
            return Unchecked(KINDS)

        plain = tool_name == 'PowerShell' and powershell_plain.plain_powershell(command)

        def work():
            return _command_kinds(command, 0, plain) | ({'install'} if _install_targets(command, 0) else set())
        results = _within_budget(command, lambda: under_each_dialect(work, tool_name), None)  # one budget for both readings
        found = Unchecked(KINDS) if results is None or None in results else set().union(*results)
        ignored = IGNORED_READING.get(tool_name)
        if ignored and _unclear_in(command, ignored):
            text = _within_budget(command, lambda: _text_kinds(command), None)
            found = Unchecked(KINDS) if text is None else found if isinstance(found, Unchecked) else found | text
    elif tool_name in ('Write', 'Edit', 'MultiEdit', 'NotebookEdit'):
        path = tool_input.get('notebook_path' if tool_name == 'NotebookEdit' else 'file_path')
        names = {win_name(re.split(r'[\\/]+', p)[-1]) for p in (path, os.path.realpath(path))} if isinstance(path, str) else set()
        if names & {'.mcp.json', '.claude.json'}:
            found = {'install'}  # adding an MCP server by hand needs the same yes as `claude mcp add`
    return found


def classify(tool_name, tool_input):
    """The kind of approval the call needs (the first of KINDS if it needs several), or None."""
    found = kinds(tool_name, tool_input)
    return next((k for k in ('irreversible', 'spend', 'deploy', 'install') if k in found), None)


def _same_target(approved, target):
    """An approval for `name` covers `name@marketplace`; names compare case-insensitively. A scoped npm name (@scope/pkg)
    compares whole."""
    if not isinstance(approved, str) or not approved or not target:
        return False
    want, got = target.casefold(), approved.casefold()
    return got == want


def allowed(state, kind, now, target=None):
    """True when a recorded approval of this kind still holds: under 60 minutes old, and its stage (if it has one) still current.
    An install with a known target needs an approval for that target; an unknown one needs an approval for `config`."""
    for a in (state or {}).get('approvals') or []:
        if not isinstance(a, dict) or a.get('kind') != kind:
            continue
        if kind == 'install' and not (_same_target(a.get('target'), target) if target else
                                      str(a.get('target')).casefold() == CONFIG):
            continue
        try:
            at = datetime.datetime.fromisoformat(a['at'])
            if at.tzinfo is None:
                at = at.astimezone()
        except (KeyError, TypeError, ValueError):
            continue
        fresh = datetime.timedelta(0) <= now - at < datetime.timedelta(minutes=VALID_MINUTES)
        if fresh and (not a.get('stage') or a['stage'] == state.get('current')):  # a stage yes expires after 60 minutes too
            return True
    return False


def norm(text):
    return ' '.join(text.split()).casefold()


def log_path(project, env=None):
    """<SOLIS_HOME>/user-words/<sha1 of the resolved project path>.log: outside the project, so no prompt lands in a repo."""
    key = hashlib.sha1(str(Path(project).resolve()).encode('utf-8')).hexdigest()
    return paths.solis_home(os.environ if env is None else env) / 'user-words' / f'{key}.log'


def record_words(project, text, env=None):
    """Keep the user's prompt in this project's words log (last 10 kept), written atomically."""
    path = log_path(project, env)
    try:
        lines = path.read_text(encoding='utf-8').splitlines()
    except OSError:
        lines = []
    write_atomic(path, chr(10).join((lines + [json.dumps({'text': text})])[-LOG_KEEP:]) + chr(10))


NOT_FOUND = 'I can only record an approval in words the user actually typed. Ask them, and use their exact words.'
WAIT = 'That quote also says to wait or not to. If one whole sentence of theirs is a clear yes to exactly this, quote only that sentence. Otherwise ask the user for a clear yes.'
SENTENCE_END = re.compile(r'(?<!\d)[.!?]+|[.!?]+(?!\d)|\n+')  # a dot between digits (v0.7.0) ends no sentence
HOLD_WORDS = {'not', 'no', "don't", 'dont', 'never', 'wait', 'later', 'until', 'hold', 'stop'}
FILLERS = {'but', 'and', 'oh', 'actually', 'please', 'sorry', 'ok', 'okay', 'hmm'}  # may come before a hold word


def sentence(text):
    """Whitespace collapsed, case folded, double quotes, backticks and $ dropped, trailing punctuation dropped."""
    return norm(re.sub('["`$]', '', text.replace('’', "'"))).rstrip(' .!?,;:')  # the stages tell Claude to strip these from --said


def opens_hold(text):
    """True when a sentence (see sentence()) starts with a hold word, after any FILLERS."""
    words = re.findall(r"[\w']+", text)
    while words and words[0] in FILLERS:
        words.pop(0)
    return bool(words) and words[0] in HOLD_WORDS


def said_problem(project, said, env=None):
    """None when `said` is the user's yes: equal to a whole recent prompt (any length), or to one whole sentence of
    a prompt that has 2+ words, from the last 5 prompts. The newest matching prompt decides: a match is held when its own
    words hold a hold word, or when a later sentence of its prompt opens with one (after the last place the sentence
    appears). A later prompt whose first sentence opens with a hold word holds a match too, until a newer match.
    WAIT when it is held; the plain refusal when nothing matches."""
    try:
        lines = log_path(project, env).read_text(encoding='utf-8').splitlines()[-LOG_CHECK:]
        prompts = [json.loads(line)['text'] for line in lines if line.strip()]
    except (OSError, ValueError, KeyError, TypeError):
        return NOT_FOUND
    want = sentence(said)
    own_hold = bool(HOLD_WORDS & set(re.findall(r"[\w']+", want)))
    held = None  # the newest matching prompt's verdict, overwritten oldest to newest
    for text in prompts:
        parts = [sentence(t) for t in SENTENCE_END.split(text)]
        spots = [n for n, t in enumerate(parts) if t == want and len(t.split()) >= 2]
        first = next((t for t in parts if t), '')
        if sentence(text) == want:  # a whole prompt is judged by its own words
            held = own_hold
        elif spots:
            held = own_hold or any(opens_hold(t) for t in parts[spots[-1] + 1:])
        elif held is not None and opens_hold(first):  # a later prompt that opens with a hold word takes the yes back
            held = True
    if not want or held is None:
        return NOT_FOUND
    return WAIT if held else None
