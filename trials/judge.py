"""The clarity judge: a Sonnet headless claude reads a trial's questions and flags the ones a small-business owner
would not understand. Usage: python -m trials.judge <project_results>   (writes clarity.json in that folder)
Prompts go to claude on stdin, as in trials/claude.py. Tests use tests/fake_trial_claude.py."""
import json, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from trials import claude  # noqa: E402

TIMEOUT_S = 300
PROMPT = ('For each question below, would a non-technical small-business owner understand what is being asked and '
          'what each answer means? Reply with only a JSON list of {"question": ..., "why": ...} for the unclear ones, '
          'or [] if none are unclear. The question is the message text, and why says what is unclear.\n\nQuestions:\n')


def _flags(reply: str):
    """The first JSON list in the reply (fences and prose may surround it), or None."""
    decoder = json.JSONDecoder()
    for start, char in enumerate(reply):
        if char != '[':
            continue
        try:
            value, _ = decoder.raw_decode(reply, start)
        except ValueError:
            continue
        if isinstance(value, list):
            return value
    return None


def clarity(project_results: Path) -> dict:
    folder = Path(project_results)
    path = folder / 'questions.json'
    questions = json.loads(path.read_text(encoding='utf-8')) if path.exists() else []  # no file: the trial asked nothing
    if not questions:
        result = {'flagged': []}
    else:
        listed = [{'waiting_for': q.get('waiting_for'), 'message': q.get('message')} for q in questions]
        prompt = PROMPT + json.dumps(listed, indent=2)
        argv = claude.claude_argv() + ['-p', '--output-format', 'json', '--model', 'sonnet', '--max-turns', '1']
        with tempfile.TemporaryDirectory() as empty:
            code, stdout, stderr, timed_out = claude._run(argv, cwd=empty, env=None, prompt=prompt, timeout_s=TIMEOUT_S)
        raw = stdout if stdout.strip() else stderr
        try:
            reply = str(json.loads(stdout).get('result') or '')
        except (ValueError, AttributeError):
            reply = ''
        flags = _flags(reply) if code == 0 and not timed_out else None
        valid = flags is not None and all(
            isinstance(f, dict) and isinstance(f.get('question'), str) and isinstance(f.get('why'), str) for f in flags)
        if valid:
            result = {'flagged': flags}
        elif code != 0 or timed_out:
            result = {'error': 'the judge did not finish', 'raw': raw}
        else:
            result = {'error': 'the judge reply was not a JSON list of question and why', 'raw': reply or raw}
    (folder / 'clarity.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
    return result


if __name__ == '__main__':
    print(json.dumps(clarity(Path(sys.argv[1])), indent=2))
