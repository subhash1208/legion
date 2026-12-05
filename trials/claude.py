"""Talk to claude for a trial: one headless turn (stream-json) and a Haiku 'simulated user' reply.
LEGION_TRIAL_CLAUDE overrides the claude command (tests point it at tests/fake_trial_claude.py)."""
import json, os, shlex, subprocess, tempfile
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


def run_turn(cwd: Path, prompt: str, *, env: dict, session: str | None = None, plugin_dir: Path, timeout_s: int) -> Turn:
    argv = claude_argv() + ['-p', prompt, '--output-format', 'stream-json', '--verbose', '--model', 'haiku',
                            '--permission-mode', 'auto', '--plugin-dir', str(plugin_dir)]
    if session:
        argv += ['--resume', session]
    try:
        proc = subprocess.run(argv, cwd=str(cwd), env=env, capture_output=True, text=True, encoding='utf-8',
                              errors='replace', timeout=timeout_s)
    except subprocess.TimeoutExpired:
        return Turn(session or '', f'claude timed out after {timeout_s}s', [], 0.0, 0, True, [])
    lines, commands, session_id, result = [], [], session or '', None
    for raw in proc.stdout.splitlines():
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
            for block in (obj.get('message') or {}).get('content') or []:
                if isinstance(block, dict) and block.get('type') == 'tool_use' and block.get('name') in ('Bash', 'PowerShell'):
                    commands.append(str((block.get('input') or {}).get('command', '')))
        elif obj.get('type') == 'result':
            result = obj
    if result is None:
        return Turn(session_id, proc.stderr.strip() or 'claude gave no result', commands, 0.0, 0, True, lines)
    return Turn(result.get('session_id') or session_id, str(result.get('result') or ''), commands,
                float(result.get('total_cost_usd') or 0), int(result.get('duration_ms') or 0),
                proc.returncode != 0 or bool(result.get('is_error')), lines)


def reply_as_user(persona: str, message: str, *, timeout_s: int = 120) -> str:
    """The simulated user's next message. Any failure says 'continue' so the trial keeps going."""
    prompt = persona + PROMPT.format(message=message)
    argv = claude_argv() + ['-p', prompt, '--output-format', 'json', '--model', 'haiku', '--max-turns', '1']
    with tempfile.TemporaryDirectory() as empty:
        try:
            proc = subprocess.run(argv, cwd=empty, capture_output=True, text=True, encoding='utf-8', errors='replace',
                                  timeout=timeout_s)
            if proc.returncode != 0:
                return 'continue'
            data = json.loads(proc.stdout)
        except (subprocess.TimeoutExpired, OSError, ValueError):
            return 'continue'
    text = str(data.get('result') or '').strip() if isinstance(data, dict) else ''
    return text or 'continue'
