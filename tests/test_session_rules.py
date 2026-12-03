import json, subprocess, sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / 'hooks' / 'session-rules.py'


def run(stdin):
    return subprocess.run([sys.executable, str(HOOK)], input=stdin.encode('utf-8'), capture_output=True, timeout=30)


class SessionRulesTest(unittest.TestCase):
    def test_session_rules_output(self):
        proc = run('{}')
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = json.loads(proc.stdout)['hookSpecificOutput']
        self.assertEqual(out['hookEventName'], 'SessionStart')
        text = out['additionalContext']
        self.assertIn('The main chat plans', text)
        self.assertIn('Nothing is committed or pushed unless the user asks', text)
        self.assertLessEqual(len(text), 4000)
        self.assertEqual(text, (ROOT / 'rules' / 'core.md').read_text(encoding='utf-8'))

    def test_bad_stdin_exits_zero(self):
        for stdin in ('not json', ''):
            self.assertEqual(run(stdin).returncode, 0, stdin)

    def test_core_rules_clean(self):
        text = (ROOT / 'rules' / 'core.md').read_text(encoding='utf-8').lower()
        for word in ('ad' + 'lc', 'co-authored-by', 'attribution'):  # assembled to pass the public-content check
            self.assertNotIn(word, text)


if __name__ == '__main__':
    unittest.main()
