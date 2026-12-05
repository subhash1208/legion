"""Talk to claude for a trial: one headless turn (stream-json) and a Haiku 'simulated user' reply.
The prompt goes on stdin (`claude -p` reads it there), so it never hits the command-line length limit.
LEGION_TRIAL_CLAUDE overrides the claude command (tests point it at tests/fake_trial_claude.py). It is split
the way a shell splits it, so quote each whole token: on Windows '"C:\\py\\python.exe" "fake.py"'.
Do not quote only part of a token such as --x="a b" on Windows: that keeps the inner quotes.
"""
import json, os, shlex, signal, subprocess, tempfile
from dataclasses import dataclass
from pathlib import Path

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
        subprocess.run(['taskkill', '/T', '/F', '/PID', str(proc.pid)], capture_output=True)
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)  # start_new_session makes claude its own group leader
        except ProcessLookupError:
            pass


def _run(argv: list[str], *, cwd, env, prompt: str, timeout_s: int) -> tuple[int, str, str, bool]:
    """Returns (exit code, stdout, stderr, timed_out). On timeout the output read so far is kept."""
    proc = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, start_new_session=os.name != 'nt')
    try:
        out, err = proc.communicate(prompt.encode('utf-8'), timeout=timeout_s)
        timed_out = False
    except subprocess.TimeoutExpired:
        _kill_tree(proc)
        out, err = proc.communicate()
        timed_out = True
    return proc.returncode, out.decode('utf-8', 'replace'), err.decode('utf-8', 'replace'), timed_out


def _num(value, kind):
    """A number from the stream, or zero when it is missing or malformed."""
    try:
        return kind(value or 0)
    except (TypeError, ValueError):
        return kind(0)


def run_turn(cwd: Path, prompt: str, *, env: dict, session: str | None = None, plugin_dir: Path, timeout_s: int) -> Turn:
    argv = claude_argv() + ['-p', '--output-format', 'stream-json', '--verbose', '--model', 'haiku',
                            '--permission-mode', 'auto', '--plugin-dir', str(plugin_dir)]
    if session:
        argv += ['--resume', session]
    try:
        code, stdout, stderr, timed_out = _run(argv, cwd=str(cwd), env=env, prompt=prompt, timeout_s=timeout_s)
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
    if timed_out:
        return Turn(session_id, f'claude timed out after {timeout_s}s', commands, 0.0, 0, True, lines)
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
            code, stdout, _, timed_out = _run(argv, cwd=empty, env=None, prompt=prompt, timeout_s=timeout_s)
            if code != 0 or timed_out:
                return 'continue'
            data = json.loads(stdout)
        except (OSError, ValueError):
            return 'continue'
    text = str(data.get('result') or '').strip() if isinstance(data, dict) else ''
    return text or 'continue'
