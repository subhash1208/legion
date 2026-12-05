"""Stand-in for claude in the trial tests, run as LEGION_TRIAL_CLAUDE="<python> <this file>".
Pops the first step from the JSON file named by FAKE_TRIAL_SCRIPT and answers like `claude -p`."""
import json, os, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from engine import state  # noqa: E402


def main() -> int:
    argv = sys.argv[1:]
    if os.environ.get('FAKE_TRIAL_ARGS'):
        with open(os.environ['FAKE_TRIAL_ARGS'], 'a', encoding='utf-8') as f:
            f.write(json.dumps(sys.argv) + '\n')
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
            f.write(argv[argv.index('-p') + 1] + '\n')
    if '--output-format' in argv and argv[argv.index('--output-format') + 1] == 'json':
        print(json.dumps({'result': step['text']}))
    else:
        sid = step.get('session_id', 's1')
        content = [{'type': 'text', 'text': step['text']}]
        content += [{'type': 'tool_use', 'name': c['name'], 'input': {'command': c['command']}}
                    for c in step.get('commands', [])]
        lines = [{'type': 'system', 'subtype': 'init', 'session_id': sid},
                 {'type': 'assistant', 'message': {'content': content}},
                 {'type': 'result', 'subtype': 'success', 'is_error': step.get('is_error', False),
                  'result': step['text'], 'session_id': sid, 'total_cost_usd': step.get('cost_usd', 0.01),
                  'duration_ms': step.get('duration_ms', 1200)}]
        for line in lines:
            print(json.dumps(line))
    return step.get('exit', 0)


if __name__ == '__main__':
    sys.exit(main())
