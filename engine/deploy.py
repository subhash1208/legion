"""The deploy record: <project>/.legion/deploy.yaml. Where this project is live, its budget and whether the user declined."""
from __future__ import annotations
import http.client, math, re, socket, ssl, urllib.error, urllib.parse, urllib.request
from pathlib import Path

from engine import miniyaml, setup, state
from installer.floor import write_atomic

SCHEMA = 1
FIELDS = {'schema', 'budget_amount', 'budget_currency', 'host', 'url', 'deployed_at', 'declined_at', 'declined_run',
          'ready_only'}
ENV_RE = re.compile('|'.join((r'process\.env', r'import\.meta\.env', r'os\.environ', r'os\.getenv', r'\bENV\[',
                              r'System\.getenv', r'Deno\.env')))
MAX_SCAN = 1_000_000  # bytes: larger files are not read for env use
BUDGET_MAX = 1_000_000  # the most a budget may be, also enforced by `legion deploy record`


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
    if 'budget_amount' in data:
        try:
            amount = parse_amount(data['budget_amount'])
        except (TypeError, ValueError):
            amount = None
        if amount is None or not math.isfinite(amount) or not 0 <= amount <= BUDGET_MAX:
            del data['budget_amount']  # a budget we cannot read counts as unset
        else:
            data['budget_amount'] = amount
    return data


def save(project, data: dict) -> None:
    data = {**data, 'schema': SCHEMA}
    if 'budget_amount' in data:
        data['budget_amount'] = str(data['budget_amount'])
    write_atomic(path(project), miniyaml.dump(data))


def current_run_id(project) -> str:
    """The run a decline belongs to: its run_id, or '' when there is no readable run."""
    try:
        run = state.load(project)
    except state.StateError:
        return ''  # a broken run state cannot match a decline
    return run['run_id'] if run else ''


def status(project) -> dict:
    data = load(project)
    run = current_run_id(project)
    return {'budget_amount': data.get('budget_amount'), 'budget_currency': data.get('budget_currency'),
            'host': data.get('host'), 'url': data.get('url'), 'deployed_at': data.get('deployed_at'),
            'ready_only': bool(data.get('ready_only')), 'live': bool(data.get('url')),
            'declined_this_run': bool(run) and data.get('declined_run') == run}


class _WebOnlyRedirects(urllib.request.HTTPRedirectHandler):
    # the stdlib refuses some non-web Locations with a 3xx HTTPError before redirect_request runs, so hook each code
    def _follow(self, step, req, fp, code, msg, headers):
        location = headers.get('Location') or headers.get('URI') or ''
        if location and urllib.parse.urlsplit(urllib.parse.urljoin(req.full_url, location)).scheme.lower() not in (
                'http', 'https'):
            raise urllib.error.URLError('redirected to a non-web address')
        return step(req, fp, code, msg, headers)

    def http_error_301(self, req, fp, code, msg, headers):
        return self._follow(super().http_error_301, req, fp, code, msg, headers)

    def http_error_302(self, req, fp, code, msg, headers):
        return self._follow(super().http_error_302, req, fp, code, msg, headers)

    def http_error_303(self, req, fp, code, msg, headers):
        return self._follow(super().http_error_303, req, fp, code, msg, headers)

    def http_error_307(self, req, fp, code, msg, headers):
        return self._follow(super().http_error_307, req, fp, code, msg, headers)

    def http_error_308(self, req, fp, code, msg, headers):
        return self._follow(super().http_error_308, req, fp, code, msg, headers)


_OPENER = urllib.request.build_opener(_WebOnlyRedirects)  # the system proxy settings apply, as for any tool here


def _reason(reason) -> str:
    if isinstance(reason, str):
        return reason
    if isinstance(reason, socket.gaierror):
        return 'address not found'
    if isinstance(reason, ssl.SSLError):
        return 'certificate problem'
    if isinstance(reason, TimeoutError):
        return 'timed out'
    if isinstance(reason, OSError):
        return 'could not connect'
    if isinstance(reason, ValueError):
        return 'not a valid address'
    return 'unexpected error'


def check_url(url: str, timeout: float = 20) -> tuple[int | None, str]:
    try:
        if urllib.parse.urlsplit(url).scheme.lower() not in ('http', 'https'):
            return None, 'only http and https addresses can be checked'
        with _OPENER.open(url, timeout=timeout) as r:
            return r.status, ''
    except urllib.error.HTTPError as exc:
        return exc.code, ''
    except urllib.error.URLError as exc:
        return None, _reason(exc.reason)
    except http.client.HTTPException as exc:
        return None, 'unexpected error'
    except (OSError, ValueError) as exc:
        return None, _reason(exc)


def reads_env(project) -> bool:
    for f in setup.code_files(project):
        try:
            if f.stat().st_size <= MAX_SCAN and ENV_RE.search(f.read_text(encoding='utf-8', errors='ignore')):
                return True
        except OSError:
            continue
    return False
