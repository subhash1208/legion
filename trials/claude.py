"""Talk to claude for a trial: one headless turn (stream-json) and a Haiku 'simulated user' reply.
The prompt goes on stdin (`claude -p` reads it there), so it never hits the command-line length limit.
LEGION_TRIAL_CLAUDE overrides the claude command (tests point it at tests/fake_trial_claude.py). It is split
the way a shell splits it, so quote each whole token: on Windows '"C:\\py\\python.exe" "fake.py"'.
Do not quote only part of a token such as --x="a b" on Windows: that keeps the inner quotes.
"""
from __future__ import annotations
import contextlib, json, os, shlex, signal, subprocess, tempfile, threading, time
from dataclasses import dataclass
from pathlib import Path

POLL_S = 2  # how often run_turn's stop_when is asked
WAIT_S = 5  # after a kill: how long to wait for claude to exit, and then for its output to drain

PROMPT = ('\n\nThe assistant said:\n{message}\n\nReply as this user in one or two plain sentences. '
          'Reply with the words only.')


@dataclass
class Turn:
    session_id: str
    text: str
    commands: list[str]
    cost_usd: float
    duration_ms: int
    is_error: bool
    lines: list[dict]
    stopped: bool = False  # run_turn's stop_when ended it: not an error, not a timeout


def claude_argv() -> list[str]:
    value = os.environ.get('LEGION_TRIAL_CLAUDE')
    if not value:
        return ['claude']
    posix = os.name != 'nt'
    parts = shlex.split(value, posix=posix)
    # without posix mode shlex keeps the quotes, and Windows paths need them stripped
    return parts if posix else [p[1:-1] if len(p) >= 2 and p[0] == p[-1] == '"' else p for p in parts]


def _kill_tree(proc: subprocess.Popen) -> None:
    """Kill claude and anything it started, so a grandchild holding the stdout pipe cannot hang the harness."""
    if os.name == 'nt':
        try:
            subprocess.run(['taskkill', '/T', '/F', '/PID', str(proc.pid)], capture_output=True)
        except OSError:  # no taskkill: at least stop claude itself
            proc.kill()
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)  # start_new_session makes claude its own group leader
        except ProcessLookupError:
            pass


def _drain(stream, sink: list) -> None:
    """Collect output as it arrives, so a timeout keeps what was read (read1 returns what is there, not a full block)."""
    try:
        for chunk in iter(lambda: stream.read1(4096), b''):
            sink.append(chunk)
    finally:
        with contextlib.suppress(OSError):  # the reader closes its own pipe, even when a survivor ends it late
            stream.close()


def _feed(stream, data: bytes) -> None:
    with contextlib.suppress(OSError):  # claude may exit without reading its prompt
        try:
            stream.write(data)
        finally:
            stream.close()


def _run(argv: list[str], *, cwd, env, prompt: str, timeout_s: int, stop_when=None) -> tuple[int, str, str, bool, bool]:
    """Returns (exit code, stdout, stderr, timed_out, stopped). stop_when is polled every POLL_S and kills claude when true. The reader threads keep whatever was read before a timeout."""
    proc = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, start_new_session=os.name != 'nt')
    out, err = [], []
    readers = [threading.Thread(target=_drain, args=(proc.stdout, out), daemon=True),
               threading.Thread(target=_drain, args=(proc.stderr, err), daemon=True)]
    for thread in [*readers, threading.Thread(target=_feed, args=(proc.stdin, prompt.encode('utf-8')), daemon=True)]:
        thread.start()
    timed_out = stopped = False
    end = time.monotonic() + timeout_s
    while True:
        left = end - time.monotonic()
        try:
            proc.wait(timeout=max(0.0, min(POLL_S, left) if stop_when else left))
            break
        except subprocess.TimeoutExpired:
            timed_out = time.monotonic() >= end
            stopped = not timed_out and bool(stop_when and stop_when())
            if not (timed_out or stopped):
                continue
        _kill_tree(proc)
        with contextlib.suppress(OSError):  # the direct child dies even if the tree kill missed it
            proc.kill()
        with contextlib.suppress(subprocess.TimeoutExpired):  # bounded: a survivor must not hang the harness
            proc.wait(timeout=WAIT_S)
        break
    try:
        deadline = time.monotonic() + WAIT_S
        for thread in readers:
            thread.join(max(0.0, deadline - time.monotonic()))
    finally:
        for stream, thread in zip((proc.stdout, proc.stderr), readers):
            if not thread.is_alive():  # a live reader still owns its pipe and closes it when it ends
                with contextlib.suppress(OSError):
                    stream.close()
    return proc.returncode, b''.join(out).decode('utf-8', 'replace'), b''.join(err).decode('utf-8', 'replace'), timed_out, stopped


def _num(value, kind):
    """A number from the stream, or zero when it is missing or malformed."""
    try:
        return kind(value or 0)
    except (TypeError, ValueError):
        return kind(0)


def run_turn(cwd: Path, prompt: str, *, env: dict, session: str | None = None, plugin_dir: Path, timeout_s: int, stop_when=None) -> Turn:
    argv = claude_argv() + ['-p', '--output-format', 'stream-json', '--verbose', '--model', 'haiku',
                            '--permission-mode', 'auto', '--plugin-dir', str(plugin_dir)]
    if session:
        argv += ['--resume', session]
    try:
        code, stdout, stderr, timed_out, stopped = _run(argv, cwd=str(cwd), env=env, prompt=prompt, timeout_s=timeout_s,
                                                         stop_when=stop_when)
    except OSError as e:
        return Turn(session or '', f'cannot run claude: {e}', [], 0.0, 0, True, [])
    lines, commands, session_id, result = [], [], session or '', None
    for raw in stdout.splitlines():
        try:
            obj = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(obj, dict):
            continue
        lines.append(obj)
        if obj.get('type') == 'system' and obj.get('subtype') == 'init':
            session_id = obj.get('session_id') or session_id
        elif obj.get('type') == 'assistant':
            message = obj.get('message')
            content = message.get('content') if isinstance(message, dict) else None
            for block in content if isinstance(content, list) else []:
                if isinstance(block, dict) and block.get('type') == 'tool_use' and block.get('name') in ('Bash', 'PowerShell'):
                    tool_input = block.get('input')
                    command = tool_input.get('command') if isinstance(tool_input, dict) else None
                    if isinstance(command, str):
                        commands.append(command)
        elif obj.get('type') == 'result':
            result = obj
    if stopped:
        return Turn(session_id, 'stopped by the harness', commands, 0.0, 0, False, lines, True)
    if timed_out:  # a result line printed before the kill still carries its cost and duration
        stats = result or {}
        return Turn(session_id, f'claude timed out after {timeout_s}s', commands, _num(stats.get('total_cost_usd'), float),
                    _num(stats.get('duration_ms'), int), True, lines)
    if result is None:
        return Turn(session_id, stderr.strip() or 'claude gave no result', commands, 0.0, 0, True, lines)
    return Turn(result.get('session_id') or session_id, str(result.get('result') or ''), commands,
                _num(result.get('total_cost_usd'), float), _num(result.get('duration_ms'), int),
                code != 0 or bool(result.get('is_error')), lines)


def reply_as_user(persona: str, message: str, *, timeout_s: int = 120) -> str:
    """The simulated user's next message. Any failure says 'continue' so the trial keeps going."""
    prompt = persona + PROMPT.format(message=message)
    argv = claude_argv() + ['-p', '--output-format', 'json', '--model', 'haiku', '--max-turns', '1',
                            '--setting-sources', 'project']
    with tempfile.TemporaryDirectory() as empty:
        try:
            code, stdout, _, timed_out, _ = _run(argv, cwd=empty, env=None, prompt=prompt, timeout_s=timeout_s)
            if code != 0 or timed_out:
                return 'continue'
            data = json.loads(stdout)
        except (OSError, ValueError):
            return 'continue'
    text = str(data.get('result') or '').strip() if isinstance(data, dict) else ''
    return text or 'continue'
