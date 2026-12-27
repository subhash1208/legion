"""Once-a-day check for a newer Solis on the branch the source names (main by default), said once per version. Never raises."""
from __future__ import annotations
import json, math, re, time, urllib.request
from pathlib import Path
from typing import Callable, Mapping

from .floor import write_json_atomic
from .routing_apply import _parse, _version

URL = 'https://raw.githubusercontent.com/{repo}/{ref}/.claude-plugin/plugin.json'
# Solis's own address and the one it is renamed to later; both count as the same source
OWN_REPOS = ('subhash1208/legion', 'subhash1208/legion-solis')
TIMEOUT = 2  # seconds for the whole check, both addresses together
DAY = 24 * 60 * 60
OFF_VARS = ('SOLIS_NO_UPDATE_CHECK', 'LEGION_NO_UPDATE_CHECK', 'CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC', 'DISABLE_UPDATES')
REPO = re.compile(r'^(?!\.\.?/)[A-Za-z0-9_.-]+/(?!\.\.?$)[A-Za-z0-9_.-]+$')
REF = re.compile(r'^(?!.*\.\.)(?!/)[A-Za-z0-9_./-]+$')


def split_ref(source: str) -> tuple[str, str | None]:
    """(repo, ref) from 'owner/repo#ref' or 'owner/repo@ref' as Claude Code reads them; ref is None when there is none."""
    for sep in '#@':
        repo, found, ref = source.partition(sep)
        # a local folder may hold '#' or '@' itself; '@' after a URL is the git@host form, not a ref
        if found and ref and sep not in ref and (REPO.match(repo) or (sep == '#' and repo.startswith(('http', 'git')))): return repo, ref
    return source, None


def _fetch(url: str, timeout: float = TIMEOUT) -> str:
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        return resp.read(65536).decode('utf-8')


def _state(path: Path) -> dict:
    try: raw = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError): return {}
    if not isinstance(raw, dict): return {}
    checked = raw.get('checked', 0)
    ok = (isinstance(checked, (int, float)) and not isinstance(checked, bool) and math.isfinite(checked)
          and all(raw.get(k) is None or isinstance(raw.get(k), str) for k in ('latest', 'said')))
    return raw if ok else {}


def _latest(repo: str, ref: str, fetch: Callable[[str], str] | None) -> str | None:
    """The version published at repo, trying Solis's new address when the old one fails; None when it cannot be read."""
    end = time.monotonic() + TIMEOUT
    for name in OWN_REPOS if repo == OWN_REPOS[0] else (repo,):
        left = end - time.monotonic()
        if left <= 0: break
        url = URL.format(repo=name, ref=ref)
        try:
            latest = json.loads(_fetch(url, left) if fetch is None else fetch(url))['version']
        except Exception:  # offline or a bad reply
            continue
        return latest if isinstance(latest, str) else None
    return None


def _check(plugin_root: Path, solis_home: Path, env: Mapping[str, str], now: float | None,
           fetch: Callable[[str], str] | None) -> list[str]:
    if any(env.get(v) for v in OFF_VARS): return []
    try: source = json.loads((plugin_root / 'installer' / 'data' / 'plugins.json').read_text(encoding='utf-8')).get('legion_marketplace_source')
    except (OSError, ValueError, AttributeError): return []
    if not isinstance(source, str): return []
    repo, ref = split_ref(source)
    ref = ref or 'main'
    if not REPO.match(repo) or not REF.match(ref): return []
    path = solis_home / 'update-check.json'
    old = _state(path)
    state = dict(old)
    now = time.time() if now is None else now
    if now - state.get('checked', 0) >= DAY:
        latest = _latest(repo, ref, fetch)
        if latest is not None: state['latest'] = latest  # else keep the last known version, and do not retry until tomorrow
        state['checked'] = now
    mine_s, latest = _version(plugin_root), state.get('latest')
    mine, latest_v = _parse(mine_s), (_parse(latest) if isinstance(latest, str) else None)
    out = []
    if mine is not None and latest_v is not None and latest_v > mine and state.get('said') != latest:
        state['said'] = latest
        # a plugin-only install has no solis command (the installer writes app or python), so name the plugin commands
        full = (solis_home / 'app').exists() or (solis_home / 'python').exists()
        try: copy = _parse((solis_home / 'app' / 'VERSION').read_text(encoding='utf-8').strip())
        except (OSError, ValueError): copy = None
        ask = 'ask Claude to update Solis, or ' if copy and copy >= (0, 8, 0) else ''  # older copies refuse inside Claude
        how = f'To update, {ask}run solis update in your own terminal.' if full else \
            'To update, run claude plugin marketplace update legion, then claude plugin update solis@legion.'
        out = [f'Solis {latest} is out (you have {mine_s}). {how}']
    if state != old:
        try: write_json_atomic(path, state)
        except OSError: pass  # the check is a bonus
    return out


def check(plugin_root: Path, solis_home: Path, env: Mapping[str, str], now: float | None = None,
          fetch: Callable[[str], str] | None = None) -> list[str]:
    """Lines to tell the user about a newer Solis; [] when checked recently, off, or nothing newer."""
    try: return _check(plugin_root, solis_home, env, now, fetch)
    except Exception: return []
