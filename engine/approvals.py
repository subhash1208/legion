"""What needs the user's yes (deploying, spending, undoing nothing) and whether a recorded yes still holds."""
import datetime
import json
import os
import re
from pathlib import Path

KINDS = ('deploy', 'spend', 'irreversible')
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
        r'\bheroku\b.*\brollback\b'],
    'spend': [
        r'\bvercel@domains@buy\b', r'\baws@ec2@run-instances\b', r'\bgcloud@compute@instances@create\b',
        r'\baz@vm@create\b'],
    'deploy': [
        r'\bvercel\b.*(\bdeploy\b|--prod\b)', r'\bnetlify\b.*\bdeploy\b', r'\bfly(ctl)?@deploy\b', r'\brailway@up\b',
        r'\bheroku\b(?!.*rollback).*\b(deploy|releases)\b', r'\bgit@push@heroku\b', r'\bgcloud\b.*\bdeploy\b',
        r'\b(cdk|sam|serverless|sls)@deploy\b', r'\baws@cloudformation@(deploy|create-stack|update-stack)\b',
        r'\bterraform@apply\b', r'\bpulumi@up\b', r'\bkubectl@(apply|create|rollout@(?!undo\b)|set@image)',
        r'\bhelm@(install|upgrade)\b', r'\bwrangler@(deploy|publish)\b', r'\bfirebase@deploy\b',
        r'\baz\b.*\b(deploy|up)\b', r'\bdocker@push\b', r'\b(npm|pnpm|yarn)@publish\b', r'\btwine@upload\b',
        r'\bcargo@publish\b', r'\bgh@release@create\b'],
}
PATTERNS = {k: [p.replace('@', GAP) for p in v] for k, v in PATTERNS.items()}
MCP = {
    'irreversible': r'^delete_|_delete|rollback',
    'spend': r'buy|purchase|subscription|billing',
    'deploy': r'deploy|promote|publish',
}
# shortcut: a read never needs a yes, unless the name also holds an action word (get_and_delete_x)
READ_WORDS = {'get', 'list', 'read', 'search', 'describe', 'query', 'count', 'aggregate', 'fetch'}
ACTION_WORDS = {'delete', 'remove', 'destroy', 'drop', 'buy', 'purchase', 'subscribe', 'publish', 'promote', 'rollback',
                'deploy', 'create', 'update', 'set', 'send'}
LEGION_RUN = r'^\s*(?:\S*/)?(?:legion(?:\.cmd)?|legion_cli)\s+run\b'
LOG = 'user-words.log'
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


def parts(command):
    """The command's parts (flat), `legion run ...` itself left out (it is never blocked)."""
    return [flat(p) for p in split_command(command) if not is_legion_run(p)]


def kinds(tool_name, tool_input):
    """Every kind of approval the call needs, as a set."""
    found = set()
    if tool_name.startswith('mcp__'):
        name = re.sub(r'(?<=[a-z0-9])(?=[A-Z])', '_', tool_name.split('__')[-1]).lower()  # createDeployment
        found = {k for k, p in MCP.items() if re.search(p, name)}
        words = name.split('_')
        if words[0] in READ_WORDS and not ACTION_WORDS & set(words):
            found = set()
    elif tool_name in ('Bash', 'PowerShell') and isinstance(tool_input.get('command'), str):
        for part in parts(tool_input['command']):
            found |= {k for k, ps in PATTERNS.items() if any(re.search(p, part, re.I) for p in ps)}
    return found


def classify(tool_name, tool_input):
    """The kind of approval the call needs (the first of KINDS if it needs several), or None."""
    found = kinds(tool_name, tool_input)
    return next((k for k in ('irreversible', 'spend', 'deploy') if k in found), None)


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


def log_path(project):
    return Path(project) / '.legion' / LOG


def record_words(project, text):
    """Append the user's prompt to .legion/user-words.log (last 10 kept). Does nothing without a .legion folder."""
    path = log_path(project)
    if not path.parent.is_dir():
        return
    try:
        lines = path.read_text(encoding='utf-8').splitlines()
    except OSError:
        lines = []
    lines = (lines + [json.dumps({'text': text})])[-LOG_KEEP:]
    tmp = path.with_name(LOG + '.tmp')
    tmp.write_text(chr(10).join(lines) + chr(10), encoding='utf-8')
    os.replace(tmp, path)


def said_by_user(project, said):
    """True when `said` (whitespace collapsed, case folded) lies inside one of the last 5 prompts the user sent."""
    try:
        lines = log_path(project).read_text(encoding='utf-8').splitlines()[-LOG_CHECK:]
        texts = [norm(json.loads(line)['text']) for line in lines if line.strip()]
    except (OSError, ValueError, KeyError, TypeError):
        return False
    return bool(norm(said)) and any(norm(said) in t for t in texts)
