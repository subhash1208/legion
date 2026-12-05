"""The deploy record: <project>/.legion/deploy.yaml. Where this project is live, its budget and whether the user declined."""
import re, urllib.error, urllib.parse, urllib.request
from pathlib import Path

from engine import miniyaml, setup, state
from installer.floor import write_atomic

SCHEMA = 1
FIELDS = {'schema', 'budget_amount', 'budget_currency', 'host', 'url', 'deployed_at', 'declined_at', 'declined_run',
          'ready_only'}
ENV_PATTERNS = (r'process\.env', r'import\.meta\.env', r'os\.environ', r'os\.getenv', r'\bENV\[', r'System\.getenv',
                r'Deno\.env')


def path(project) -> Path:
    return Path(project) / '.legion' / 'deploy.yaml'


def parse_amount(v):
    f = float(v)
    return int(f) if f.is_integer() else f  # miniyaml has no floats: the amount is stored as text


def load(project) -> dict:
    p = path(project)
    try:
        data = miniyaml.load(p.read_text(encoding='utf-8-sig')) if p.exists() else {}
    except (OSError, ValueError, miniyaml.YamlError):
        return {}  # a broken record reads as not deployed; the next save rewrites it
    if not isinstance(data, dict):
        return {}
    data = {k: v for k, v in data.items() if k in FIELDS}
    try:
        if 'budget_amount' in data:
            data['budget_amount'] = parse_amount(data['budget_amount'])
    except (TypeError, ValueError):
        del data['budget_amount']
    return data


def save(project, data: dict) -> None:
    data = {**data, 'schema': SCHEMA}
    if 'budget_amount' in data:
        data['budget_amount'] = str(data['budget_amount'])
    write_atomic(path(project), miniyaml.dump(data))


def status(project) -> dict:
    data = load(project)
    try:
        run = state.load(project)
    except state.StateError:
        run = None  # a broken run state cannot match a decline; the decline reads as not for this run
    return {'budget_amount': data.get('budget_amount'), 'budget_currency': data.get('budget_currency'),
            'host': data.get('host'), 'url': data.get('url'), 'deployed_at': data.get('deployed_at'),
            'ready_only': bool(data.get('ready_only')), 'live': bool(data.get('url')),
            'declined_this_run': bool(run) and data.get('declined_run') == run['run_id']}


def check_url(url: str, timeout: float = 20):
    if urllib.parse.urlsplit(url).scheme.lower() not in ('http', 'https'):
        return None, 'only http and https addresses can be checked'
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.status, ''
    except urllib.error.HTTPError as exc:
        return exc.code, ''
    except (urllib.error.URLError, OSError, ValueError) as exc:
        return None, str(getattr(exc, 'reason', exc))


def reads_env(project) -> bool:
    pattern = re.compile('|'.join(ENV_PATTERNS))
    for f in setup.code_files(project):
        try:
            if pattern.search(f.read_text(encoding='utf-8', errors='ignore')):
                return True
        except OSError:
            continue
    return False
