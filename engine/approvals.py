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
        r'\bprisma@migrate@deploy\b', r'\bsupabase@db@push\b'],
    'install': [r'\bclaude(?:-code)?(?:\.exe|\.cmd)?@mcp@add(?:-json|-from-claude-desktop)?\b',
                r'\bclaude(?:-code)?(?:\.exe|\.cmd)?@plugins?@(?:install|i)\b',
                r'\bclaude(?:-code)?(?:\.exe|\.cmd)?@plugins?@marketplace@add\b'],
}
PATTERNS = {k: [p.replace('@', GAP) for p in v] for k, v in PATTERNS.items()}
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
    'spend': r'buy|purchase|subscription|billing|create_or_transfer_domain',
    'deploy': r'deploy|promote|publish|assign_alias|rolling_release',
    # install_status, install_info ... read a state; they need no yes even with a get prefix
    'install': r'(?:^|_)install(?:s|ing|ation)?(?:_|$)(?!(?:status|state|info|check|list|progress|version)(?:_|$))'
               r'|(?:^|_)add_(?:mcp|server|plugin)(?:_|$)',
}
# shortcut: a read never needs a yes, unless the name also holds an action word (get_and_delete_x)
READ_WORDS = {'get', 'list', 'read', 'search', 'describe', 'query', 'count', 'aggregate', 'fetch'}
ACTION_WORDS = {'delete', 'remove', 'destroy', 'drop', 'buy', 'purchase', 'subscribe', 'publish', 'promote', 'rollback',
                'deploy', 'create', 'update', 'set', 'send', 'purge', 'terminate', 'wipe', 'reset', 'install'}
LEGION_RUN = r'^\s*(?:\S*/)?(?:legion(?:\.cmd)?|legion_cli)\s+run\b'
LOG_KEEP, LOG_CHECK = 10, 5


def flat(text):
    """Quotes and backslashes stripped, as settings-guard G3 does, so `ter"raform` still reads terraform."""
    return re.sub('["\'`]', '', text).replace(chr(92), '')


def is_legion_run(raw):
    """True for a plain `legion run ...` part: no substitution, redirect or subshell outside single quotes.
    `.<backslash>legion run` and `legion.cmd run` count."""
    # only $( and backticks run inside double quotes, so a double-quoted span without them is plain text
    literal = re.sub(r"'[^']*'|\"(?:(?!\$\(|`)[^\"])*\"", '', raw)
    if re.search(r'[$`()<>{}]', literal):
        return False
    return bool(re.match(LEGION_RUN, re.sub(r'["\'`]', '', raw).replace(chr(92), '/'), re.I))


def split_command(command):
    """The command's parts (cached: the same text is split by several checks), as a new list."""
    return list(_split_command(command))


@functools.lru_cache(maxsize=256)
def _split_command(command):
    """The command's parts, split on ; & | and newlines outside quotes only (an & in 2>&1 or &> does not split)."""
    out, cur, quote, i = [], [], None, 0
    while i < len(command):
        ch = command[i]
        if ch == chr(92) and quote != "'" and command[i + 1:i + 2] in ('"', "'", chr(92)):
            cur.append(command[i:i + 2])
            i += 2
            continue
        if quote:
            quote = None if ch == quote else quote
        elif ch in (chr(34), chr(39)):
            quote = ch
        elif ch in (';', chr(10), '|') or ch == '&' and command[i - 1:i] not in ('>', '<') and command[i + 1:i + 2] != '>':
            out.append(''.join(cur))
            cur = []
            i += 1
            continue
        cur.append(ch)
        i += 1
    if quote:  # an unterminated quote: cannot tell what is quoted, so split everywhere
        return tuple(re.split('[;&|' + chr(10) + ']+', command))
    return tuple(out + [''.join(cur)])


READERS = {'grep', 'rg', 'cat', 'less', 'more', 'head', 'tail', 'ls', 'echo', 'printf', 'type', 'get-content', 'gc',
           'findstr', 'select-string', 'jq', 'wc', 'diff'}
GIT_QUIET = {'commit', 'log', 'show', 'diff', 'grep', 'status'}


def is_reader(raw):
    """True for a part that only reads or prints (grep, cat, `git commit -m ...`): what it names is text, not a command.
    A substitution inside it, or find -exec / -delete, still runs something, so those stay classified."""
    if re.search(r'\$\(|`|<\(|>\(', raw):
        return False
    words = re.sub(r'["\']', '', raw).split()
    if not words:
        return False
    first = re.split(r'[\\/]', words[0])[-1].casefold().removesuffix('.exe')
    second = words[1] if len(words) > 1 else ''
    if first == 'find':
        return not re.search(r'\s-(?:exec|execdir|ok|okdir|delete)\b', raw)
    return first in READERS or first == 'sed' and second == '-n' or first == 'git' and second in GIT_QUIET


WIN_PATH = re.compile(r"""^[("'`{$]*(?:[A-Za-z]:\\|\.{1,2}\\|\\\\)|[\w.-]+(?:\\[\w .-]+)*\\[\w.-]+\.(?:exe|cmd|bat|ps1|com)\b""", re.I)


def _is_win_path(word):
    """WIN_PATH needs a backslash, and is quadratic on a very long word, so only a word of up to 1000 characters is tried."""
    return chr(92) in word and len(word) <= 1000 and bool(WIN_PATH.search(word))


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
            span = ''.join(w if chr(92) not in w or w.isspace() or _is_win_path(w) else re.sub(r'\\(?=[A-Za-z0-9-])', '', w)
                           for w in re.split(r'(\s+)', span))
        out.append(span)
    return ''.join(out)


def slashed(text):
    """Quotes stripped and backslashes turned into slashes, so a Windows path to claude.exe keeps its folder boundaries."""
    return re.sub(r'''["'`]''', '', text).replace(chr(92), '/')


def win_name(segment):
    """One path segment as Windows opens it: NTFS stream suffix and trailing dots and spaces dropped, case folded."""
    return re.sub(r'^(.*?):.*$', r'\1', segment).rstrip('. ').casefold()


def parts(command, norm=flat):
    """The command's parts (flat), `legion run ...` itself and plain readers left out."""
    return [norm(p) for p in split_command(command) if p.strip() and not is_legion_run(p) and not is_reader(p) and not _inert_code(p)]


# host CLIs that deploy: the words or flags that deploy, and the help flags that quiet a run. A tool's name is its basename
# without .cmd/.ps1/.exe/.bat or @version (see _tool). surge and gh-pages are in STRICT below, and fail closed.
_HELP = {'--help', '-h'}
HOSTS = {
    'vercel': ('deploy --prod promote redeploy', _HELP), 'netlify': ('deploy', _HELP), 'fly': ('deploy --deploy launch', _HELP),
    'flyctl': ('deploy --deploy launch', _HELP), 'railway': ('up redeploy', _HELP), 'wrangler': ('deploy publish', _HELP),
    'firebase': ('deploy', _HELP), 'heroku': ('deploy container:release container:push', _HELP),
}
# surge and gh-pages fail closed: any whole word naming them in a part deploys, unless the tool's own quiet word is the only
# thing after it, or it is only an argument (cd surge, npm i surge, --title surge)
STRICT = {'surge': _HELP | {'--version', '-v', 'login', 'logout', 'whoami', 'token', 'plan', 'account', 'list', 'ls'},
          'gh-pages': _HELP | {'--version', '-V'}}
PLAIN_ARG_OF = {'cd', 'mkdir', 'rmdir', 'ls', 'cat', 'rm', 'cp', 'mv', 'touch', 'code', 'test', '['}
GIT_PLAIN = {'checkout', 'switch', 'branch', 'clone', 'add', 'rm', 'mv'}
PKG_PLAIN = {'install', 'i', 'add', 'remove', 'uninstall', 'rm'}
TEXT_OPTIONS = {'--title', '-t', '-m', '--message', '--body', '-b', '-k', '--grep'}
SHELLISH = {'bash', 'sh', 'zsh', 'dash', 'ksh', 'fish', 'busybox', 'cmd', 'powershell', 'pwsh', 'script'}
DEPLOY_REMOTES = {'heroku', 'dokku', 'render', 'deploy', 'production', 'prod', 'live'}


ALIASES = {'netlify-cli': 'netlify', '@netlify/cli': 'netlify', 'firebase-tools': 'firebase', '@railway/cli': 'railway',
           '@vercel/cli': 'vercel'}


@functools.lru_cache(maxsize=4096)
def _tool(word):
    """The tool a word names: basename without .cmd/.ps1/.exe/.bat and @version, an npm package name mapped to its CLI."""
    full = re.sub(r'(?<=.)@[^@/]*$', '', word.casefold())
    name = re.sub(r'\.(?:cmd|ps1|exe|bat)$', '', full.split('/')[-1])
    return ALIASES.get(full) or ALIASES.get(name, name)


PREFIXES = {'env', 'sudo', 'time', 'nohup', 'exec', 'command', 'nice', 'xargs'}


def _command_index(words):
    """Where the command is: after VAR=x words; env / sudo / time / nohup / exec / command / nice / xargs and their options;
    npx / bunx / yarn / pnpm (dlx, exec) / npm exec|x and their flags, including a bare `--`."""
    i = 0
    while i < len(words):
        tool = _tool(words[i])
        if re.match(r'\w+=', words[i]):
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
    """The bodies of the outermost $( ), <( ) and >( ) in the text, parentheses matched (a nested one stays inside its body)."""
    out, pos = [], 0
    while (m := re.compile(r'[$<>]\(').search(text, pos)):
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
    if _is_plain_use(words) or _inert_code(raw):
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
    for k, w in enumerate(words):
        name = w.split('=')[-1]
        quiet = STRICT.get(_tool(name))
        if quiet is None:
            continue
        option = next((x.split('=')[0] for x in reversed(words[:k + 1]) if x.startswith('-')), None)
        in_text = option in TEXT_OPTIONS
        quiet_word = k + 1 < len(words) and words[k + 1] in quiet
        deploy_later = bool({'deploy', '--prod'} & set(words[k + 2:]))
        if not (in_text or quiet_word and not deploy_later):
            return True
    return False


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
            or tool == 'vercel' and {'logs', 'inspect'} & set(args):
        return False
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
    return bool(re.search(r'[$%]', word)) and word.rstrip('.: ').casefold().endswith('.json')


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
    unreadable = not target or '$' in target or '`' in target  # a variable or substitution names it: unknown
    return installs, target if installs and len(at) == 1 and plain and not unreadable else None


def install_targets(command, depth=0):
    """One entry per install part of the command: the tool it installs, or None when it cannot be read from the part
    (flags before the name, quotes, a substitution, several claude words, an edit of the MCP config). Every reading of a
    continuation counts: the targets are combined, so an unknown (None) in either is kept."""
    if depth >= 5:
        return [None]  # nested too deep to read: unknown
    if len(command) > MAX_COMMAND:
        return [None]
    found, unfolded, inner = _views(command)
    per_reading = [_targets(r) for r in found]
    base = per_reading[0] if len(per_reading) == 1 else list(dict.fromkeys(t for f in per_reading for t in f))
    more = [t for u in unfolded for t in _targets(u)] + [t for e in inner for t in install_targets(e, depth + 1)]
    return base + [t for t in dict.fromkeys(more) if t not in base]


def _targets(command):
    out = []
    for raw in split_command(command):
        if not raw.strip() or is_legion_run(raw):
            continue
        is_install, target = (False, None) if is_reader(raw) or _inert_code(raw) else _install_part_target(raw)
        if is_install or _names_mcp_config(raw):
            out.append(target)
    # backstop: more install commands in the text than names read from it (one hidden in `${...}` or a odd quoting)
    texts = slashed(command)
    seen = sum(len(re.findall(p, texts, re.I)) for p in PATTERNS['install'])
    if out and seen > len(out):
        out.append(None)
    return out


def install_target(command):
    """The first install target in a command (the server after `mcp add`, the plugin after `plugin install`, the source
    after `plugin marketplace add`), or None."""
    return next((t for t in install_targets(command) if t), None)


ANSI_C = re.compile(r"\$'((?:[^'\\]|\\.)*)'")
ESCAPES = {'n': '\n', 't': '\t', 'r': '\r', 'a': '\a', 'b': '\b', 'e': '\x1b', 'f': '\f', 'v': '\v'}
ASSIGNMENT = re.compile(r"(?:(?:export|set|declare|local|typeset)\s+(?:-\w+\s+)?)?\$?(\w+)\s*=\s*('[^']*'|\"[^\"]*\"|\S*)")


LANGUAGES = {'python', 'python3', 'py', 'node', 'deno', 'bun', 'ruby', 'perl', 'php'}
LANGUAGE_FLAGS = {'-c', '-e', '-r', '-p', '--eval'}
# a call that runs a command; code without one is only text (`python -c "print('surge')"`)
RUNS_COMMAND = re.compile(r'\b(?:system|popen|subprocess|exec\w*|spawn\w*|shell_exec|passthru|proc_open|Command|Deno\.run)\b|`|%x', re.I)
QUOTED = re.compile(r"'([^']*)'|" + chr(34) + '([^' + chr(34) + ']*)' + chr(34))
SHELL_RUNNER = (r'(?:xargs(?:\s+-\S+)*\s+)?(?:sh|bash|zsh|dash|ksh|fish|pwsh|powershell|cmd|iex|invoke-expression)(?:\.exe)?'
                r'(?:\s+-\S+|\s+\S*\{\}\S*)*')
LEFT_TEXT = re.compile(r'\s*(?:(?:echo|printf|write-output|write-host)\s+)?', re.I)
TEXT_VALUE = re.compile(r"""(?:^|(?<=\s))(?:-k|-t|-m|-b|--grep|--message|--title|--body)(?:=|\s+)(?:"[^"]*"|'[^']*')""")
SHELL_NAMES = {'sh', 'bash', 'zsh', 'dash', 'ksh', 'fish', 'pwsh', 'powershell', 'cmd'}
HEREDOC = re.compile(r"""<<-?\s*(['"]?)(\w+)\1""")
MAX_COMMAND = 100_000  # a longer command is not parsed (the hook runs on every call, and nothing real is this long): fail closed


def _literals(text):
    """Every quoted string in the text, and the strings inside those."""
    out = []
    for m in QUOTED.finditer(text):
        body = m.group(1) if m.group(1) is not None else m.group(2)
        out += [body] + _literals(body)
    return out


def _inert_code(raw):
    """True for `python -c`, `node -e` and the like whose code calls nothing that runs a command: its strings are text."""
    words = slashed(raw).split()
    return any(_tool(w) in LANGUAGES for w in words[:3]) and bool(LANGUAGE_FLAGS & set(words)) and not RUNS_COMMAND.search(raw)


def _piped_to_shell(text):
    """The texts that are piped into a shell (`echo surge . | sh`, `... | xargs sh -c`): what is left of the pipe. Split on
    separators and pipes first, so a long line cannot make a regex backtrack."""
    out = []
    for segment in re.split(r'[;&\n(]', text):
        pieces = segment.split('|')
        for n in range(1, len(pieces)):
            if len(pieces[n]) < 200 and re.fullmatch(r'\s*' + SHELL_RUNNER + r'\s*', pieces[n], re.I):
                left = '|'.join(pieces[:n])
                out.append(re.sub('["\']', '', left[LEFT_TEXT.match(left).end():]))
    return out


def without_text_values(part):
    """The part with the quoted value of -k, -t, -m, -b, --grep, --message, --title and --body taken out: it is text."""
    return TEXT_VALUE.sub(' ', part)


def without_text_heredocs(command):
    """The command with the body of every heredoc that does not feed a shell taken out (`cat <<EOF`, `git commit -F - <<EOF`):
    that body is text. A heredoc into sh, bash, pwsh ... or one piped on to a shell stays."""
    lines, out, i = command.split(chr(10)), [], 0
    while i < len(lines):
        line = lines[i]
        out.append(line)
        i += 1
        m = HEREDOC.search(line)
        if m and '<<<' not in line and not any(_tool(w) in SHELL_NAMES or _tool(w) in ('iex', 'invoke-expression') for w in line.split()):
            while i < len(lines) and lines[i].strip() != m.group(2):
                i += 1
            i += 1 if i < len(lines) else 0  # the closing line goes too
    return chr(10).join(out)


def _ansi_c(body):
    """The text of a $'...' string with \\xHH, \\NNN, \\uHHHH, \\n, \\t and the other escapes decoded."""
    def one(m):
        e = m.group(1)
        if e[0] in 'xuU':
            return chr(int(e[1:], 16)) if len(e) > 1 else chr(92) + e  # no digits: left as text
        return chr(int(e, 8) & 255) if e[0] in '01234567' else ESCAPES.get(e, e)
    return re.sub(r'\\(x[0-9a-fA-F]{1,2}|u[0-9a-fA-F]{1,4}|U[0-9a-fA-F]{1,8}|[0-7]{1,3}|.)', one, body)


def unfold(command):
    """(the command with $'...' decoded, $IFS read as a space and earlier NAME=value assignments filled in; the inner texts:
    what is piped into a shell, and the strings of `python -c` style code that runs a command). Each is classified as a
    command too, so `X=surge; $X .`, `surge$IFS.`, `$'\\x73urge' .` and `echo surge . | sh` do not hide a deploy."""
    text = ANSI_C.sub(lambda m: _ansi_c(m.group(1)), command)
    text = re.sub(r'\$\{IFS[^}]*\}|\$IFS(?!\w)', ' ', text)
    env, out = {}, []
    for part in split_command(text):
        part = re.sub(r'\$\{(\w+)\}|\$(\w+)', lambda m: env.get(m.group(1) or m.group(2), m.group(0)), part)
        out.append(part)
        assigned = ASSIGNMENT.fullmatch(part.strip())
        if assigned:
            env[assigned.group(1)] = assigned.group(2).strip('\'"')
    inner_texts = _piped_to_shell(text)
    for part in out:  # python -c "..." and the like: every string in code that runs a command is a command too
        words = slashed(part).split()
        if any(_tool(w) in LANGUAGES for w in words[:3]) and LANGUAGE_FLAGS & set(words) and not _inert_code(part):
            inner_texts += _literals(part)
    return chr(10).join(out), inner_texts


def _views(command):
    """(readings, unfolded texts, inner texts) of one command, found once for both _command_kinds and install_targets."""
    command = without_text_heredocs(command)
    found = readings(command)
    unfolded = [unfold(r) for r in found]
    return found, [u[0] for u in unfolded], list(dict.fromkeys(t for u in unfolded for t in u[1]))


def _command_kinds(command, depth=0):
    """The kinds one shell command needs: its readings and unfolded text, then every inner text unfold() pulled out of it
    (piped into a shell, a string of code that runs a command), each classified the same way down to 5 levels (deeper: a
    deploy)."""
    if depth >= 5:
        return {'deploy'}
    found, (shown, unfolded, inner) = set(), _views(command)
    for text in dict.fromkeys(shown + unfolded):
        for part in parts(text):
            found |= {k for k, ps in PATTERNS.items() if any(re.search(p, part, re.I) for p in ps)}
        if any(map(part_deploys, parts(text, lambda p: slashed(without_text_values(p))))):
            found.add('deploy')
    for text in inner:
        found |= _command_kinds(text, depth + 1)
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
        if len(tool_input['command']) > MAX_COMMAND:
            return {'deploy'}
        found |= _command_kinds(tool_input['command'])
        if install_targets(tool_input['command']):  # also a full path to claude, and a shell write to the MCP config
            found.add('install')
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
    return got == want or not want.startswith('@') and got == want.split('@')[0]


def allowed(state, kind, now, target=None):
    """True when a recorded approval of this kind still holds: its stage is still current, or it is under 60 minutes old.
    An install with a known target needs an approval for that target; an unknown one needs an approval for `config`."""
    for a in (state or {}).get('approvals') or []:
        if not isinstance(a, dict) or a.get('kind') != kind:
            continue
        if kind == 'install' and not (_same_target(a.get('target'), target) if target else
                                      str(a.get('target')).casefold() == CONFIG):
            continue
        if a.get('stage'):
            if a['stage'] == state.get('current'):
                return True
            continue
        try:
            at = datetime.datetime.fromisoformat(a['at'])
            if at.tzinfo is None:
                at = at.astimezone()
            if datetime.timedelta(0) <= now - at < datetime.timedelta(minutes=VALID_MINUTES):
                return True
        except (KeyError, TypeError, ValueError):
            continue
    return False


def norm(text):
    return ' '.join(text.split()).casefold()


def log_path(project, env=None):
    """<LEGION_HOME>/user-words/<sha1 of the resolved project path>.log: outside the project, so no prompt lands in a repo."""
    key = hashlib.sha1(str(Path(project).resolve()).encode('utf-8')).hexdigest()
    return paths.legion_home(os.environ if env is None else env) / 'user-words' / f'{key}.log'


def record_words(project, text, env=None):
    """Keep the user's prompt in this project's words log (last 10 kept), written atomically."""
    path = log_path(project, env)
    try:
        lines = path.read_text(encoding='utf-8').splitlines()
    except OSError:
        lines = []
    write_atomic(path, chr(10).join((lines + [json.dumps({'text': text})])[-LOG_KEEP:]) + chr(10))


NOT_FOUND = 'I can only record an approval in words the user actually typed. Ask them, and use their exact words.'
WAIT = 'That sentence says to wait or not to; ask the user for a clear yes.'
HOLD_WORDS = {'not', 'no', "don't", 'dont', 'never', 'wait', 'later', 'until', 'hold', 'stop'}


def sentence(text):
    """Whitespace collapsed, case folded, trailing punctuation dropped."""
    return norm(text.replace('’', "'")).rstrip(' .!?,;:')


def said_problem(project, said, env=None):
    """None when `said` is the user's yes: equal to a whole recent prompt (any length), or to one whole sentence of
    a prompt that has 2+ words, from the last 5 prompts. Otherwise the plain refusal, or WAIT when that sentence holds
    a negation or delay word."""
    try:
        lines = log_path(project, env).read_text(encoding='utf-8').splitlines()[-LOG_CHECK:]
        prompts = [json.loads(line)['text'] for line in lines if line.strip()]
    except (OSError, ValueError, KeyError, TypeError):
        return NOT_FOUND
    want, matched = sentence(said), []
    for text in prompts:
        whole = sentence(text)
        matched += [whole] if whole == want else []
        matched += [t for t in map(sentence, re.split('[.!?' + chr(10) + ']+', text)) if t == want and len(t.split()) >= 2]
    if not want or not matched:
        return NOT_FOUND
    if all(HOLD_WORDS & set(re.findall(r"[\w']+", m)) for m in matched):
        return WAIT
    return None
