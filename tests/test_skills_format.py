"""The onboarding and settings skills: frontmatter is right, and every `legion ...` command they name exists."""
import io, re, unittest
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path

from installer import legion_cli, profile

ROOT = Path(__file__).resolve().parents[1]


class SkillsFormat(unittest.TestCase):
    def read(self, name):
        text = (ROOT / 'skills' / name / 'SKILL.md').read_text(encoding='utf-8')
        m = re.match(r'---\n(.*?)\n---\n', text, re.S)
        self.assertTrue(m, name)
        self.assertIn(f'name: {name}\n', m.group(1) + '\n')
        self.assertRegex(m.group(1), r'description: ".{40,}"')
        self.assertNotIn('disable-model-invocation: true', m.group(1))  # the session nudge asks Claude to run it
        return text

    def test_commands_exist(self):
        for name in ('start', 'settings'):
            text = self.read(name)
            subs = set(re.findall(r'`legion (\w+)', text))
            self.assertTrue(subs, name)
            for sub in subs:
                with self.subTest(skill=name, sub=sub), redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                    self.assertEqual(legion_cli.main([sub, '--help'], env={}), 0)
            for field in re.findall(r'`legion profile set ([a-z_]+)=', text) + re.findall(r' ([a-z_]+)=\S', text):
                with self.subTest(skill=name, field=field):
                    self.assertIn(field, profile.FIELDS)

    def test_start_follows_the_spec_order(self):
        text = self.read('start')
        steps = ["Hi, I'm ***", 'user_name=', 'Subhash Medaka, the architect of Legion, asks me to call him boss', 'Pro or Max',
                 '`legion machine`', '`legion security`', 'only where I truly need you', 'long tasks',
                 'project folder']
        positions = [text.find(s) for s in steps]
        self.assertNotIn(-1, positions, dict(zip(steps, positions)))
        self.assertEqual(positions, sorted(positions))
        for field in ('agent_name', 'user_name', 'address', 'plan', 'lite', 'security', 'approvals', 'project'):
            self.assertIn(field, text.split('legion-memory-updater')[1])  # every answer goes to memory too

    def test_run_conductor_skill(self):
        text = self.read('run')
        subs = set(re.findall(r'`legion run (\w[\w-]*)', text))
        for sub in ('start', 'work-types', 'next', 'done', 'skip', 'wait', 'continue', 'reopen', 'approve', 'status'):
            self.assertIn(sub, subs)
        for sub in subs:
            with self.subTest(sub=sub), redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                self.assertEqual(legion_cli.main(['run', sub, '--help'], env={}), 0)
        for s in ('legion-composer', '`legion run wait', '`legion run approve', 'plugin_root'):
            self.assertIn(s, text)
        for s in ('`legion run reopen', 'Quote them exactly', 'never dispatches other agents', 'reviewer_max_iterations',
                  '`deploy`, `spend` and `irreversible`', 'run `legion run status`', 'without the `legion-` prefix'):
            self.assertIn(s, text)
        for proto in re.findall(r'lifecycle/protocols/([\w-]+\.md)', text):
            self.assertTrue((ROOT / 'lifecycle' / 'protocols' / proto).exists(), proto)
        self.assertIn('/legion:run', (ROOT / 'rules' / 'core.md').read_text(encoding='utf-8'))

    def test_core_offers_a_run_and_waits_for_yes(self):
        core = (ROOT / 'rules' / 'core.md').read_text(encoding='utf-8')
        for s in ('offer once', 'Start the run only after the user says yes', 'do not ask again'):
            self.assertIn(s, core)


if __name__ == '__main__':
    unittest.main()
