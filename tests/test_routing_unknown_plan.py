"""Main model needs a known plan: pro or max sets it; no plan, or a bad one, leaves settings.json and the record alone."""
import io, json, os, subprocess, sys, tempfile, unittest
from contextlib import redirect_stdout
from pathlib import Path

from installer import legion_cli, routing_apply as ra

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / 'hooks' / 'session-rules.py'
AGENT = '---\nname: {n}\ndescription: "the {n}"\nmodel: claude-haiku-5-5\neffort: medium\ntools: Read\n---\n\nBody of {n}.\n'
OPUS = 'claude-opus-5-6'
PRO_AGENT = 'model: claude-haiku-5-5\n'


class UnknownPlanRouting(unittest.TestCase):
    def setUp(self):
        tmp = Path(tempfile.mkdtemp())
        self.plugin, self.claude, self.legion = tmp / 'plugin', tmp / 'claude', tmp / 'legion'
        (self.plugin / 'agent-templates').mkdir(parents=True)
        (self.plugin / '.claude-plugin').mkdir()
        (self.plugin / '.claude-plugin' / 'plugin.json').write_text('{"name": "legion", "version": "0.1.0"}', encoding='utf-8')
        for n in ('implementer', 'reviewer'):
            (self.plugin / 'agent-templates' / f'{n}.md').write_text(AGENT.format(n=n), encoding='utf-8')
        self.legion.mkdir()

    def apply(self, plan):
        return ra.apply(self.plugin, self.claude, self.legion, plan)

    def record(self):
        return json.loads((self.legion / 'applied.json').read_text(encoding='utf-8'))

    def write_settings(self, data):
        self.claude.mkdir(parents=True, exist_ok=True)
        (self.claude / 'settings.json').write_text(json.dumps(data), encoding='utf-8')

    def settings_text(self):
        return (self.claude / 'settings.json').read_text(encoding='utf-8')

    def test_no_plan_writes_pro_agents_and_no_settings(self):
        self.assertEqual(self.apply(None), ['Legion set up its helper agents.'])
        self.assertIn(PRO_AGENT, (self.claude / 'agents' / 'legion-implementer.md').read_text(encoding='utf-8'))
        self.assertFalse((self.claude / 'settings.json').exists())

    def test_no_plan_leaves_existing_model_alone(self):
        self.write_settings({'model': 'claude-fable-5-2', 'theme': 'dark'})
        before = self.settings_text()
        self.apply(None)
        self.assertEqual(self.settings_text(), before)

    def test_bad_plan_counts_as_unknown(self):
        for plan in ('team', 'Max', ' pro', ''):
            with self.subTest(plan=plan):
                self.write_settings({'model': 'claude-fable-5-2'})
                before = self.settings_text()
                self.apply(plan)
                self.assertEqual(self.settings_text(), before)
                self.assertNotIn('plan', self.record())

    def test_earlier_main_model_and_effort_kept_when_plan_unknown(self):
        self.apply('max')
        self.assertEqual((self.record()['main_model'], self.record()['main_effort']), (OPUS, 'medium'))
        before = self.settings_text()
        for plan in (None, 'team'):
            with self.subTest(plan=plan):
                self.apply(plan)
                record = self.record()
                self.assertEqual((record['main_model'], record['main_effort'], record['plan']), (OPUS, 'medium', 'max'))
        self.assertEqual(self.settings_text(), before)


class SessionRulesPlan(unittest.TestCase):
    def setUp(self):
        tmp = Path(tempfile.mkdtemp())
        self.legion, self.claude, self.bin = tmp / 'legion', tmp / 'claude', tmp / 'bin'
        self.legion.mkdir()

    def run_hook(self):
        env = {k: v for k, v in os.environ.items() if k not in ('CLAUDE_CODE_REMOTE', 'CLAUDE_ENV_FILE')}
        env.update({'LEGION_HOME': str(self.legion), 'CLAUDE_CONFIG_DIR': str(self.claude), 'LEGION_BIN': str(self.bin),
                    'CLAUDE_PROJECT_DIR': str(self.legion / 'project'), 'LEGION_NO_UPDATE_CHECK': '1'})
        proc = subprocess.run([sys.executable, str(HOOK)], input=b'{}', capture_output=True, timeout=60, env=env)
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_no_profile_applies_agents_but_not_the_model(self):
        self.claude.mkdir()
        (self.claude / 'settings.json').write_text('{"model": "claude-fable-5-2"}', encoding='utf-8')
        self.run_hook()
        self.assertTrue((self.claude / 'agents' / 'legion-implementer.md').exists())
        self.assertEqual(json.loads((self.claude / 'settings.json').read_text(encoding='utf-8')), {'model': 'claude-fable-5-2'})

    def test_bad_profile_plan_does_not_set_the_model(self):
        (self.legion / 'profile.json').write_text(json.dumps({'agent_name': 'Ava', 'address': 'boss', 'plan': 'Max'}), encoding='utf-8')
        self.run_hook()
        self.assertFalse((self.claude / 'settings.json').exists())


class LegionApplyPlan(unittest.TestCase):
    def setUp(self):
        tmp = Path(tempfile.mkdtemp())
        self.home, self.claude = tmp / 'legion', tmp / 'claude'
        self.home.mkdir()
        self.env = {'LEGION_HOME': str(self.home), 'CLAUDE_CONFIG_DIR': str(self.claude)}

    def run_cli(self, *argv):
        out = io.StringIO()
        with redirect_stdout(out):
            code = legion_cli.main(list(argv), env=self.env, stdin=io.StringIO())
        return code, out.getvalue()

    def test_apply_after_plan_saved_sets_main_model(self):
        self.assertEqual(self.run_cli('apply')[0], 0)
        self.assertFalse((self.claude / 'settings.json').exists())
        self.assertEqual(self.run_cli('profile', 'set', 'plan=max')[0], 0)
        code, out = self.run_cli('apply')
        self.assertEqual(code, 0)
        self.assertEqual(json.loads((self.claude / 'settings.json').read_text(encoding='utf-8'))['model'], OPUS)
        self.assertIn('Max plan', out)

    def test_apply_with_bad_plan_keeps_model_and_record(self):
        self.run_cli('profile', 'set', 'plan=max')
        self.run_cli('apply')
        before = {p: p.read_bytes() for p in (self.claude / 'settings.json', self.home / 'applied.json')}
        (self.home / 'profile.json').write_text(json.dumps({'schema': 1, 'plan': 'team'}), encoding='utf-8')
        code, out = self.run_cli('apply')
        self.assertEqual(code, 1)
        self.assertIn('is not pro or max', out)
        self.assertEqual({p: p.read_bytes() for p in before}, before)


if __name__ == '__main__':
    unittest.main()
