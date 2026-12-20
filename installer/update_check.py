"""Once-a-day check for a newer Legion on the default branch, said once per version. Never raises."""
from __future__ import annotations
import json, math, re, time, urllib.request
from pathlib import Path
from typing import Callable, Mapping

from .floor import write_json_atomic
from .routing_apply import _parse, _version

URL = 'https://raw.githubusercontent.com/{repo}/main/.claude-plugin/plugin.json'
DAY = 24 * 60 * 60
OFF_VARS = ('LEGION_NO_UPDATE_CHECK', 'CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC', 'DISABLE_UPDATES')
REPO = re.compile(r'^(?!\.\.?/)[A-Za-z0-9_.-]+/(?!\.\.?$)[A-Za-z0-9_.-]+$')


def _fetch(url: str) -> str:
    with urllib.request.urlopen(url, timeout=2) as resp:
        return resp.read(65536).decode('utf-8')


def _state(path: Path) -> dict:
    try: raw = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError): return {}
    if not isinstance(raw, dict): return {}
    checked = raw.get('checked', 0)
    ok = (isinstance(checked, (int, float)) and not isinstance(checked, bool) and math.isfinite(checked)
          and all(raw.get(k) is None or isinstance(raw.get(k), str) for k in ('latest', 'said')))
    return raw if ok else {}


def _check(plugin_root: Path, legion_home: Path, env: Mapping[str, str], now: float | None, fetch: Callable[[str], str]) -> list[str]:
    if any(env.get(v) for v in OFF_VARS): return []
    try: repo = json.loads((plugin_root / 'installer' / 'data' / 'plugins.json').read_text(encoding='utf-8')).get('legion_marketplace_source')
    except (OSError, ValueError, AttributeError): return []
    if not isinstance(repo, str) or not REPO.match(repo): return []
    path = legion_home / 'update-check.json'
    old = _state(path)
    state = dict(old)
    now = time.time() if now is None else now
    if now - state.get('checked', 0) >= DAY:
        try:
            latest = json.loads(fetch(URL.format(repo=repo)))['version']
            if isinstance(latest, str): state['latest'] = latest
        except Exception:  # offline or a bad reply: keep the last known version, and do not retry until tomorrow
            pass
        state['checked'] = now
    mine_s, latest = _version(plugin_root), state.get('latest')
    mine, latest_v = _parse(mine_s), (_parse(latest) if isinstance(latest, str) else None)
    out = []
    if mine is not None and latest_v is not None and latest_v > mine and state.get('said') != latest:
        state['said'] = latest
        out = [f'Legion {latest} is out (this is {mine_s}). To update, run claude plugin update legion@legion in your own terminal, then run the Legion installer again.']
    if state != old:
        try: write_json_atomic(path, state)
        except OSError: pass  # the check is a bonus
    return out


def check(plugin_root: Path, legion_home: Path, env: Mapping[str, str], now: float | None = None, fetch: Callable[[str], str] = _fetch) -> list[str]:
    """Lines to tell the user about a newer Legion; [] when checked recently, off, or nothing newer."""
    try: return _check(plugin_root, legion_home, env, now, fetch)
    except Exception: return []
