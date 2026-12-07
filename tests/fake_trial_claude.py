"""Stand-in for claude in the trial tests, run as LEGION_TRIAL_CLAUDE="<python> <this file>".
Pops the first step from the JSON file named by FAKE_TRIAL_SCRIPT and answers like `claude -p`, which reads the prompt from stdin.
Step keys: text, commands [{name, command}], session_id, cost_usd, duration_ms, is_error, exit, state, user_words,
sleep (print the lines so far, then sleep N seconds with no result line), grandchild (N: also start a child that
holds the stdout pipe and sleeps N seconds), later_state + later_sleep (after the lines, sleep that long, then
save later_state, before the usual sleep or result)."""
import json, os, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from engine import state  # noqa: E402


def emit(line):
    print(json.dumps(line), flush=True)


def record_pid(pid) -> None:
    """Tests read FAKE_TRIAL_PIDS to kill anything that outlived a timeout."""
    if os.environ.get('FAKE_TRIAL_PIDS'):
        with open(os.environ['FAKE_TRIAL_PIDS'], 'a', encoding='utf-8') as f:
            f.write(f'{pid}\n')


def main() -> int:
    record_pid(os.getpid())
    argv = sys.argv[1:]
    prompt = sys.stdin.buffer.read().decode('utf-8') if '-p' in argv else ''
    if os.environ.get('FAKE_TRIAL_ARGS'):
        with open(os.environ['FAKE_TRIAL_ARGS'], 'a', encoding='utf-8') as f:
            f.write(json.dumps({'argv': sys.argv, 'prompt': prompt}) + '\n')
    script = Path(os.environ['FAKE_TRIAL_SCRIPT'])
    steps = json.loads(script.read_text(encoding='utf-8'))
    if not steps:
        print('fake claude: the script has no steps left', file=sys.stderr)
        return 3
    step = steps.pop(0)
    script.write_text(json.dumps(steps), encoding='utf-8')
    if 'state' in step:
        state.save(Path.cwd(), step['state'])
    if step.get('user_words') and os.environ.get('LEGION_HOME'):
        log = Path(os.environ['LEGION_HOME']) / 'user-words' / 'trial.log'
        log.parent.mkdir(parents=True, exist_ok=True)
        with open(log, 'a', encoding='utf-8') as f:
            f.write(prompt + '\n')
    if '--output-format' in argv and argv[argv.index('--output-format') + 1] == 'json':
        print(json.dumps({'result': step['text']}))
        return step.get('exit', 0)
    sid = step.get('session_id', 's1')
    emit({'type': 'system', 'subtype': 'init', 'session_id': sid})
    emit({'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': step['text']}]}})
    for i, c in enumerate(step.get('commands', [])):
        emit({'type': 'assistant', 'message': {'content': [
            {'type': 'tool_use', 'id': f'toolu_{i}', 'name': c['name'], 'input': {'command': c['command']}}]}})
        emit({'type': 'user', 'message': {'content': [
            {'type': 'tool_result', 'tool_use_id': f'toolu_{i}', 'content': 'ok'}]}})
    if 'later_state' in step:
        time.sleep(step.get('later_sleep', 0))
        state.save(Path.cwd(), step['later_state'])
    if 'sleep' in step:
        if step.get('grandchild'):
            child = subprocess.Popen([sys.executable, '-c', f'import time; time.sleep({step["grandchild"]})'])
            record_pid(child.pid)
        time.sleep(step['sleep'])
        return 0
    emit({'type': 'result', 'subtype': 'success', 'is_error': step.get('is_error', False), 'result': step['text'],
          'session_id': sid, 'total_cost_usd': step.get('cost_usd', 0.01), 'duration_ms': step.get('duration_ms', 1200)})
    return step.get('exit', 0)


if __name__ == '__main__':
    sys.exit(main())
