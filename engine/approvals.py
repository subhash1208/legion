"""What needs the user's yes (deploying, spending, undoing nothing) and whether a recorded yes still holds."""
import datetime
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
        r'\bvercel\b(?!\s+(?:logs|inspect)\b).*(\bdeploy\b|--prod\b)', r'\bnetlify\b.*\bdeploy\b', r'\bfly(ctl)?@deploy\b', r'\brailway@up\b',
        r'\bheroku\b(?!.*rollback).*\b(deploy|releases)\b', r'\bgit@push@heroku\b', r'\bgcloud\b.*\bdeploy\b',
        r'\b(cdk|sam|serverless|sls)@deploy\b', r'\baws@cloudformation@(deploy|create-stack|update-stack)\b',
        r'\bterraform@apply\b', r'\bpulumi@up\b', r'\bkubectl@(apply|create|rollout@(?!undo\b)|set@image)',
        r'\bhelm@(install|upgrade)\b', r'\bwrangler@(deploy|publish)\b', r'\bfirebase@deploy\b',
        r'\baz\b.*\b(deploy|up)\b', r'\bdocker@push\b', r'\b(npm|pnpm|yarn)@publish\b', r'\btwine@upload\b',
        r'\bcargo@publish\b', r'\bgh@release@create\b', r'\b(npm|pnpm|yarn|bun)@run@deploy\S*', r'\bmake@deploy\S*',
        r'\bprisma@migrate@deploy\b', r'\bsupabase@db@push\b'],
    'install': [r'\bclaude(?:-code)?(?:\.exe|\.cmd)?@mcp@add(?:-json|-from-claude-desktop)?\b',
                r'\bclaude(?:-code)?(?:\.exe|\.cmd)?@plugin@install\b',
                r'\bclaude(?:-code)?(?:\.exe|\.cmd)?@plugin@marketplace@add\b'],
}
PATTERNS = {k: [p.replace('@', GAP) for p in v] for k, v in PATTERNS.items()}
MCP = {
    # present tense and nouns count (bulk_deletes, schedule_deletion); past tense (list_removed_items) usually names a read
    'irreversible': r'(?:^|_)(?:delet|destroy|drop|remov|purg|terminat|wip|reset)(?:e|es|s|ing|ion|ping|ting)?(?:_|$)|rollback',
    'spend': r'buy|purchase|subscription|billing|create_or_transfer_domain',
    'deploy': r'deploy|promote|publish|assign_alias|rolling_release',
    'install': r'(?:^|_)install(?:s|ing|ation)?(?:_|$)|(?:^|_)add_(?:mcp|server|plugin)(?:_|$)',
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
        return re.split('[;&|' + chr(10) + ']+', command)
    return out + [''.join(cur)]


READERS = {'grep', 'rg', 'cat', 'less', 'head', 'tail', 'ls', 'echo', 'printf'}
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


def parts(command):
    """The command's parts (flat), `legion run ...` itself and plain readers left out."""
    return [flat(p) for p in split_command(command) if not is_legion_run(p) and not is_reader(p)]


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
        for part in parts(tool_input['command']):
            found |= {k for k, ps in PATTERNS.items() if any(re.search(p, part, re.I) for p in ps)}
    elif tool_name in ('Write', 'Edit', 'MultiEdit', 'NotebookEdit'):
        path = tool_input.get('notebook_path' if tool_name == 'NotebookEdit' else 'file_path')
        if isinstance(path, str) and re.split(r'[\\/]', path)[-1].casefold() in ('.mcp.json', '.claude.json'):
            found = {'install'}  # adding an MCP server by hand needs the same yes as `claude mcp add`
    return found


def classify(tool_name, tool_input):
    """The kind of approval the call needs (the first of KINDS if it needs several), or None."""
    found = kinds(tool_name, tool_input)
    return next((k for k in ('irreversible', 'spend', 'deploy', 'install') if k in found), None)


def allowed(state, kind, now):
    """True when a recorded approval of this kind still holds: its stage is still current, or it is under 60 minutes old."""
    for a in (state or {}).get('approvals') or []:
        if not isinstance(a, dict) or a.get('kind') != kind:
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
