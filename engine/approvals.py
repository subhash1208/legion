"""What needs the user's yes (deploying, spending, undoing nothing) and whether a recorded yes still holds."""
import datetime
import re

KINDS = ('deploy', 'spend', 'irreversible')
VALID_MINUTES = 60

# Patterns run on one command part with quotes and backslashes stripped, case-insensitive.
PATTERNS = {
    'irreversible': [
        r'\bterraform\s+destroy', r'\bpulumi\s+destroy', r'\bkubectl\s+delete', r'\baws\s+s3\s+rb\b',
        r'\bgcloud\b.*\bdelete\b', r'\bdrop\s+(table|database|schema)\b', r'\bvercel\s+(remove|rm)\b',
        r'\bheroku\s+apps:destroy', r'\bkubectl\s+rollout\s+undo\b', r'\bvercel\b.*\brollback\b',
        r'\bheroku\b.*\brollback\b'],
    'spend': [
        r'\bvercel\s+domains\s+buy\b', r'\baws\s+ec2\s+run-instances\b', r'\bgcloud\s+compute\s+instances\s+create\b',
        r'\baz\s+vm\s+create\b'],
    'deploy': [
        r'\bvercel\b.*(\bdeploy\b|--prod\b)', r'\bnetlify\b.*\bdeploy\b', r'\bfly(ctl)?\s+deploy\b', r'\brailway\s+up\b',
        r'\bheroku\b(?!.*rollback).*\b(deploy|releases)\b', r'\bgit\s+push\s+heroku\b', r'\bgcloud\b.*\bdeploy\b',
        r'\b(cdk|sam|serverless|sls)\s+deploy\b', r'\baws\s+cloudformation\s+(deploy|create-stack|update-stack)\b',
        r'\bterraform\s+apply\b', r'\bpulumi\s+up\b', r'\bkubectl\s+(apply|create|rollout\s+(?!undo\b)|set\s+image)',
        r'\bhelm\s+(install|upgrade)\b', r'\bwrangler\s+(deploy|publish)\b', r'\bfirebase\s+deploy\b',
        r'\baz\b.*\b(deploy|up)\b', r'\bdocker\s+push\b', r'\b(npm|pnpm|yarn)\s+publish\b', r'\btwine\s+upload\b',
        r'\bcargo\s+publish\b', r'\bgh\s+release\s+create\b'],
}
MCP = {
    'irreversible': r'^delete_|_delete|rollback',
    'spend': r'buy|purchase|subscription|billing',
    'deploy': r'deploy|promote|publish',
}
READ_ONLY_TOOL = r'^(get|list|read|search|describe|query|count|aggregate|fetch)_'  # shortcut: a read never needs a yes
LEGION_RUN = r'^\s*(?:\S*/)?(?:legion(?:\.cmd)?|legion_cli)\s+run\b'


def flat(text):
    """Quotes and backslashes stripped, as settings-guard G3 does, so `ter"raform` still reads terraform."""
    return re.sub(r'["\'`\\]', '', text)


def parts(command):
    """The command's parts, `legion run ...` itself left out (it is never blocked)."""
    return [p for p in re.split(r'[;&|\n]+', flat(command)) if not re.match(LEGION_RUN, p, re.I)]


def kinds(tool_name, tool_input):
    """Every kind of approval the call needs, as a set."""
    found = set()
    if tool_name.startswith('mcp__'):
        name = tool_name.lower().split('__')[-1]
        if not re.match(READ_ONLY_TOOL, name):
            found = {k for k, p in MCP.items() if re.search(p, name)}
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
