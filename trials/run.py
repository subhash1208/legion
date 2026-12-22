"""Drive one whole trial: real claude with Legion in a fresh folder, a Haiku 'simulated user' answering its questions.
The project folder is kept after a trial (the scorer runs its tests there); the plugin copy is deleted.
Usage: python -m trials.run [--preflight] [name ...]   (no names = all four projects)
checks.md is the scorer's and is never read here, so it cannot leak into the trial."""
from __future__ import annotations
import datetime, json, os, shutil, subprocess, sys, tempfile, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from engine import state as legion_state  # noqa: E402
from trials import claude  # noqa: E402
from trials.common import RESULTS, done_count  # noqa: E402

PROJECTS = ROOT / 'trials' / 'projects'
TURN_MAX_S = 1800
RESUME_WINDOW = 5
PREFLIGHT_PROMPT = 'Run the command legion run status and reply with only what it printed.'
# insulate git from the user's own config: hooks, signing, line endings, templates
GIT = ['git', '-c', 'user.name=trial', '-c', 'user.email=trial', '-c', 'commit.gpgsign=false', '-c', 'tag.gpgsign=false',
       '-c', f'core.hooksPath={os.devnull}', '-c', 'core.autocrlf=false', '-c', 'init.templateDir=']


def _git(folder, *args, raw=False):
    r = subprocess.run([*(['git'] if raw else GIT), *args], cwd=folder, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(f'git {" ".join(args)} failed: {r.stderr.strip()}')
    return r.stdout if raw else r.stdout.strip()


SKIP = ('trials', 'tests')


def _plugin_copy(root: Path, src: Path = ROOT) -> Path:
    """The plugin as its working tree is (tracked and untracked, not ignored), minus trials/ and tests/:
    the trial claude must not be able to read checks.md. copy2 keeps the executable bit of launcher/legion."""
    dest = root / 'plugin'
    for rel in _git(src, 'ls-files', '-co', '--exclude-standard', '-z', raw=True).split(chr(0)):
        if rel and rel.split('/')[0] not in SKIP and (src / rel).is_file():
            (dest / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src / rel, dest / rel)
    return dest


def _dirty(src: Path = ROOT) -> bool:
    """True when the plugin has uncommitted changes, so the report can say the trial ran uncommitted code."""
    return bool(_git(src, 'status', '--porcelain', '--', '.', *[f':!{x}' for x in SKIP], raw=True).strip())


def _words_logged(home: Path, needle: str | None = None) -> bool:
    logs = (home / 'user-words').glob('*.log') if (home / 'user-words').is_dir() else []
    return any(needle is None or needle in p.read_text(encoding='utf-8', errors='replace') for p in logs)


def _load(folder):
    try:
        return legion_state.load(folder)
    except Exception:  # a broken or half-written state counts as not started
        return None


def _two_stages_done(folder, run_key):
    """stop_when for a turn: the current run has 2 stages done and is still going, so the resume check can start."""
    def check():
        state = _load(folder)
        if not state or (run_key and (state.get('run_id'), state.get('work_type')) != run_key):
            return False
        return done_count(state) >= 2 and state.get('status') not in ('done', 'paused', 'stuck')
    return check


def _make_folder(name, seed: Path | None) -> tuple[Path, Path]:
    """Returns (project folder, trial root)."""
    base = Path(tempfile.gettempdir()) / 'legion-trials'
    base.mkdir(parents=True, exist_ok=True)
    root = Path(tempfile.mkdtemp(prefix=f'{datetime.datetime.now():%Y%m%d-%H%M%S}-{name}-', dir=base))
    folder = root / 'project'
    if seed is not None and seed.is_dir():
        shutil.copytree(seed, folder)
    else:
        folder.mkdir()
    _git(folder, 'init', '-q')
    _git(folder, 'add', '-A')
    _git(folder, 'commit', '-q', '--allow-empty', '-m', 'seed')
    return folder, root


def run_trial(name: str, results_root: Path, *, cap_s: int = 5400, no_progress: int = 15) -> Path:
    src = PROJECTS / name
    prompt = (src / 'prompt.md').read_text(encoding='utf-8')
    persona = (src / 'persona.md').read_text(encoding='utf-8')
    folder, troot = _make_folder(name, src / 'seed')
    home, plugin = troot / 'legion-home', _plugin_copy(troot)
    env = {**os.environ, 'LEGION_HOME': str(home)}
    out = Path(results_root) / name
    out.mkdir(parents=True, exist_ok=True)
    now = lambda: datetime.datetime.now().astimezone().isoformat(timespec='seconds')  # noqa: E731
    meta = {'project': name, 'folder': str(folder), 'plugin_dir': str(plugin), 'plugin_dirty': _dirty(), 'legion_home': str(home),
            'seed_commit': _git(folder, 'rev-parse', 'HEAD'), 'started': now(), 'ended': None, 'end_reason': None,
            'resume': {'tried': False, 'ok': None, 'why': ''}, 'turns': 0, 'cost_usd': 0.0, 'duration_s': 0.0}
    questions, resume = [], meta['resume']
    start = time.monotonic()
    session, send = None, prompt
    last_done, stale, stuck_seen, check, run_key = 0, 0, set(), None, None  # check: {'at', 'base', 'stages'} while a resume check runs
    reason = None
    try:
        with open(out / 'turns.jsonl', 'w', encoding='utf-8') as log:
            while reason is None:
                remaining = cap_s - (time.monotonic() - start)
                if remaining <= 0:
                    reason = 'time-cap'
                    break
                turn = claude.run_turn(folder, send, env=env, session=session, plugin_dir=plugin,
                                       timeout_s=max(1, int(min(remaining, TURN_MAX_S))),
                                       stop_when=None if resume['tried'] else _two_stages_done(folder, run_key))
                meta['turns'] += 1
                meta['cost_usd'] += turn.cost_usd
                for line in turn.lines:
                    log.write(json.dumps({'turn': meta['turns'], 'session': turn.session_id, 'line': line}) + '\n')
                log.flush()
                if check and meta['turns'] == check['at'] and not turn.session_id and not turn.is_error:
                    raise RuntimeError('the new session for the resume check gave no session id')
                session = turn.session_id or session
                state = _load(folder)
                key = (state.get('run_id'), state.get('work_type')) if state else run_key
                new_run = key != run_key
                if new_run:  # a new run (after setup) counts its own progress
                    last_done = stale = 0
                run_key = key
                count = done_count(state)
                if check and new_run and state:  # the earlier run ended and the next one started: the new session carried on
                    resume.update(ok=True, why='the new session finished the earlier run and started the next one')
                    check = None
                if check:  # the resume check: progress, and nothing finished before was redone
                    done_now = {x['slug'] for x in (state or {}).get('stages', []) if x['status'] == 'done'}
                    lost = [x for x in check['stages'] if x not in done_now] if state else []  # an unreadable state proves nothing
                    if lost:
                        resume.update(ok=False, why=f'stage {lost[0]} was no longer done after the new session')
                        check = None
                    elif count > check['base']:
                        resume.update(ok=True, why='the new session carried on and finished more stages')
                        check = None
                    elif meta['turns'] - check['at'] + 1 >= RESUME_WINDOW:
                        resume.update(ok=False, why=f'no new stage finished within {RESUME_WINDOW} turns of the new session')
                        check = None
                stale = 0 if count > last_done else stale + 1
                last_done = max(last_done, count)
                status = (state or {}).get('status')
                if turn.is_error:
                    reason, meta['exception'] = 'error', turn.text[:500]
                elif meta['turns'] == 1 and not _words_logged(home):
                    reason = 'hooks-not-firing'
                elif status == 'done' and not (state.get('work_type') == 'setup' and state.get('then_request')):
                    reason = 'done'
                elif status == 'paused':
                    reason = 'paused'
                elif status == 'stuck' and (state.get('current') in stuck_seen):
                    reason = 'stuck-twice'
                elif stale >= no_progress:
                    reason = 'no-progress'
                elif status == 'stuck' or status == 'done':  # done here means a setup run whose original request still has to run
                    if status == 'stuck':
                        stuck_seen.add(state.get('current'))
                    send = 'continue'
                elif turn.stopped:  # two stages are done mid-turn: resume check in a new session
                    resume['tried'] = True
                    check = {'at': meta['turns'] + 1, 'base': count,
                             'stages': [x['slug'] for x in state['stages'] if x['status'] == 'done']}
                    session, send = None, 'continue my Legion run'
                else:
                    answer = claude.reply_as_user(persona, turn.text)
                    questions.append({'turn': meta['turns'], 'waiting_for': state.get('waiting_for') if status == 'waiting' else None,
                                      'message': turn.text, 'reply': answer})
                    send = answer
                    if status == 'waiting' and count >= 2 and not resume['tried']:
                        resume['tried'] = True
                        check = {'at': meta['turns'] + 1, 'base': count,
                                 'stages': [x['slug'] for x in state['stages'] if x['status'] == 'done']}
                        session, send = None, f'continue my Legion run. {answer}'
    except Exception as e:  # keep what the trial recorded, whatever broke
        reason, meta['exception'] = 'error', repr(e)
    finally:
        if check and resume['ok'] is None:
            resume.update(ok=False, why=f'the trial ended ({reason}) before the new session finished a stage')
        meta.update(ended=now(), end_reason=reason or 'error', duration_s=round(time.monotonic() - start, 1))
        (out / 'questions.json').write_text(json.dumps(questions, indent=2), encoding='utf-8')
        if legion_state.path(folder).exists():
            shutil.copyfile(legion_state.path(folder), out / 'state.yaml')
        (out / 'meta.json').write_text(json.dumps(meta, indent=2), encoding='utf-8')
        shutil.rmtree(plugin, ignore_errors=True)
    return out


def preflight(results_root: Path) -> tuple[bool, str]:
    """One turn in a temp folder: claude runs, finds `legion`, and the user-words hook fires."""
    with tempfile.TemporaryDirectory(prefix='legion-preflight-') as d:
        home = Path(d) / 'legion-home'
        work = Path(d) / 'project'
        work.mkdir()
        turn = claude.run_turn(work, PREFLIGHT_PROMPT, env={**os.environ, 'LEGION_HOME': str(home)}, plugin_dir=_plugin_copy(Path(d)), timeout_s=300)
        if turn.is_error:
            return False, f'the turn failed: {turn.text}'
        if 'not found' in turn.text or 'not recognized' in turn.text:
            return False, f'legion is not on the PATH: {turn.text}'
        if not _words_logged(home, PREFLIGHT_PROMPT):
            return False, 'the user-words hook did not log the prompt'
        return True, 'ok'


def _stamp() -> str:
    return f'{datetime.datetime.now():%Y-%m-%d-%H%M%S}'


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    pre = '--preflight' in args
    known = sorted(p.name for p in PROJECTS.iterdir() if p.is_dir())
    names = [a for a in args if a != '--preflight'] or known
    bad = [n for n in names if n not in known]
    if bad:
        print(f'unknown project: {", ".join(bad)} (known: {", ".join(known)})')
        return 2
    root = RESULTS / _stamp()
    if root.exists():
        print(f'{root} already exists; wait a second and run again')
        return 2
    if pre:
        ok, why = preflight(root)
        print('preflight ok' if ok else f'preflight FAILED: {why}')
        if not ok:
            return 1
    failed = False
    for name in names:
        try:
            print(run_trial(name, root))
        except Exception as e:  # one broken trial must not stop the others
            failed = True
            print(f'{name}: trial crashed: {e!r}')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
