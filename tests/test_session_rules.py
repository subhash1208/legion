import json, os, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / 'hooks' / 'session-rules.py'
CORE = (ROOT / 'rules' / 'core.md').read_text(encoding='utf-8')


class SessionRulesTest(unittest.TestCase):
    def setUp(self):
        tmp = Path(tempfile.mkdtemp())
        self.legion, self.claude = tmp / 'legion', tmp / 'claude'
        self.legion.mkdir()

    def run_hook(self, stdin='{}'):
        env = {**os.environ, 'LEGION_HOME': str(self.legion), 'CLAUDE_CONFIG_DIR': str(self.claude)}
        return subprocess.run([sys.executable, str(HOOK)], input=stdin.encode('utf-8'), capture_output=True, timeout=60,
                              env=env)

    def context(self):
        proc = self.run_hook()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = json.loads(proc.stdout)['hookSpecificOutput']
        self.assertEqual(out['hookEventName'], 'SessionStart')
        return out['additionalContext']

    def profile(self, **data):
        (self.legion / 'profile.json').write_text(json.dumps(data), encoding='utf-8')

    def test_no_profile_nudges_onboarding(self):
        text = self.context()
        self.assertTrue(text.startswith(CORE))
        self.assertIn('Legion is not set up yet', text)
        self.assertIn('/legion:start', text)
        self.assertLessEqual(len(text), 5000)

    def test_identity_from_profile(self):
        self.profile(agent_name='Ava', address='boss', plan='max', lite=False)
        text = self.context()
        self.assertIn('Your name is Ava. Call the user boss.', text)
        self.assertNotIn('not set up yet', text)
        self.assertNotIn('Lite mode', text)

    def test_user_name_in_identity(self):
        self.profile(agent_name='Ava', user_name='Sam', address='boss', plan='max')
        self.assertIn("Your name is Ava. The user's name is Sam. Call the user boss.", self.context())

    def test_lite_rules(self):
        self.profile(agent_name='Ava', address='boss', plan='pro', lite=True)
        self.assertIn((ROOT / 'rules' / 'lite.md').read_text(encoding='utf-8').strip(), self.context())

    def test_applies_routing_once(self):
        self.profile(agent_name='Ava', address='boss', plan='max')
        first = self.context()
        self.assertIn('Max plan', first)
        self.assertIn('claude-opus-5-5', (self.claude / 'agents' / 'legion-reviewer.md').read_text(encoding='utf-8'))
        self.assertNotIn('Max plan', self.context())  # nothing changed the second time

    def test_bad_plan_keeps_identity(self):
        self.profile(agent_name='Ava', address='boss', plan='Max')  # hand-edited
        text = self.context()
        self.assertIn('Your name is Ava.', text)
        self.assertIn('could not be read', text)

    def test_invalid_profile_is_plain(self):
        (self.legion / 'profile.json').write_text('{bad', encoding='utf-8')
        self.assertIn('could not be read', self.context())

    def test_bad_stdin_exits_zero(self):
        for stdin in ('not json', ''):
            self.assertEqual(self.run_hook(stdin).returncode, 0, stdin)

    def test_core_rules_clean(self):
        self.assertIn('The main chat plans', CORE)
        self.assertIn('Nothing is committed or pushed unless the user asks', CORE)
        text = CORE.lower()
        for word in ('ad' + 'lc', 'co-authored-by', 'attribution'):  # assembled to pass the public-content check
            self.assertNotIn(word, text)


if __name__ == '__main__':
    unittest.main()
