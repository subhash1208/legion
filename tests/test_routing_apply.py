import json, tempfile, time, unittest
from pathlib import Path

from installer import routing_apply as ra

AGENT = '---\nname: {n}\ndescription: "the {n}"\nmodel: claude-haiku-5-5\neffort: medium\ntools: Read\n---\n\nBody of {n}.\n'


class RoutingApply(unittest.TestCase):
    def setUp(self):
        tmp = Path(tempfile.mkdtemp())
        self.plugin, self.claude, self.legion = tmp / 'plugin', tmp / 'claude', tmp / 'legion'
        (self.plugin / 'agent-templates').mkdir(parents=True)
        (self.plugin / '.claude-plugin').mkdir()
        (self.plugin / '.claude-plugin' / 'plugin.json').write_text('{"name": "legion", "version": "0.1.0"}')
        for n in ('implementer', 'reviewer'):
            (self.plugin / 'agent-templates' / f'{n}.md').write_text(AGENT.format(n=n), encoding='utf-8')

    def agent(self, name):
        return (self.claude / 'agents' / f'{name}.md').read_text(encoding='utf-8')

    def settings(self):
        return json.loads((self.claude / 'settings.json').read_text(encoding='utf-8'))

    def set_version(self, version):
        (self.plugin / '.claude-plugin' / 'plugin.json').write_text(json.dumps({'name': 'legion', 'version': version}), encoding='utf-8')

    def apply(self, plan='max'):
        return ra.apply(self.plugin, self.claude, self.legion, plan)

    def test_writes_routed_copies(self):
        self.apply('max')
        text = self.agent('legion-reviewer')
        self.assertIn('name: legion-reviewer\n', text)
        self.assertIn('model: claude-opus-5-5\n', text)
        self.assertIn('effort: high\n', text)
        self.assertIn('tools: Read\n', text)
        _, body = text.split('\n---\n', 1)
        self.assertTrue(body.startswith(ra.MARKER) and 'plan=max' in body.splitlines()[0], body)
        self.assertTrue(body.endswith('\n\nBody of reviewer.\n'))
        self.assertIn('model: claude-sonnet-5-5\n', self.agent('legion-implementer'))
        self.apply('pro')
        self.assertIn('model: claude-haiku-5-5\n', self.agent('legion-implementer'))

    def test_role_groups(self):
        roles = Path(__file__).resolve().parents[1] / 'routing' / 'roles.json'
        (self.plugin / 'routing').mkdir()
        (self.plugin / 'routing' / 'roles.json').write_text(roles.read_text(encoding='utf-8'), encoding='utf-8')
        for n in ('product', 'product-lead'):
            (self.plugin / 'agent-templates' / f'{n}.md').write_text(AGENT.format(n=n), encoding='utf-8')
        self.apply('max')
        self.assertIn('model: claude-sonnet-5-5\neffort: high\n', self.agent('legion-product'))
        self.assertIn('model: claude-opus-5-5\neffort: high\n', self.agent('legion-product-lead'))

    def test_leaves_users_own_agent(self):
        (self.claude / 'agents').mkdir(parents=True)
        (self.claude / 'agents' / 'legion-reviewer.md').write_text('mine', encoding='utf-8')
        (self.claude / 'agents' / 'reviewer.md').write_text('also mine', encoding='utf-8')
        lines = self.apply()
        self.assertEqual(self.agent('legion-reviewer'), 'mine')
        self.assertEqual(self.agent('reviewer'), 'also mine')
        self.assertTrue(any('legion-reviewer' in l and 'left it as it is' in l for l in lines), lines)

    def test_removes_stale_routed_copy_and_repairs_edits(self):
        self.apply()
        stale = self.claude / 'agents' / 'legion-old.md'
        stale.write_text(self.agent('legion-reviewer').replace('source=reviewer', 'source=old'), encoding='utf-8')
        mine = self.claude / 'agents' / 'legion-keep.md'
        mine.write_text('no marker', encoding='utf-8')
        edited = self.claude / 'agents' / 'legion-reviewer.md'
        edited.write_text(edited.read_text(encoding='utf-8').replace('tools: Read', 'tools: Read, Edit'), encoding='utf-8')
        self.apply()
        self.assertFalse(stale.exists())
        self.assertTrue(mine.exists())
        self.assertIn('tools: Read\n', self.agent('legion-reviewer'))

    def test_main_model(self):
        self.apply('max')
        s = self.settings()
        self.assertEqual(s['model'], 'claude-opus-5-5')
        self.assertEqual(s['modelSettings']['claude-opus-5-5']['effortLevel'], 'medium')
        self.apply('pro')  # Legion wrote it last time, so a plan change updates it
        s = self.settings()
        self.assertEqual(s['model'], 'claude-sonnet-5-5')
        self.assertEqual(s['modelSettings']['claude-sonnet-5-5']['effortLevel'], 'high')
        s['model'] = 'claude-fable-5-2'
        (self.claude / 'settings.json').write_text(json.dumps(s), encoding='utf-8')
        lines = self.apply('max')
        self.assertEqual(self.settings()['model'], 'claude-fable-5-2')
        self.assertTrue(any('claude-fable-5-2 yourself' in l for l in lines), lines)

    def test_keeps_other_settings_and_backs_up_once(self):
        self.claude.mkdir()
        (self.claude / 'settings.json').write_text('{"theme": "dark", "permissions": {"deny": ["X"]}}', encoding='utf-8')
        self.apply('max')
        s = self.settings()
        self.assertEqual((s['theme'], s['permissions']), ('dark', {'deny': ['X']}))
        self.assertTrue((self.claude / 'settings.json.legion-backup').exists())

    def test_settings_backup_recorded_for_uninstall(self):
        self.claude.mkdir()
        (self.claude / 'settings.json').write_text('{"theme": "dark"}', encoding='utf-8')
        self.apply('max')
        self.apply('pro')
        rec = json.loads((self.legion / 'installed.json').read_text(encoding='utf-8'))
        self.assertEqual(rec['backup'], [str(self.claude / 'settings.json.legion-backup')])

    def test_no_settings_file_records_no_backup(self):
        self.apply('max')
        rec = json.loads((self.legion / 'installed.json').read_text(encoding='utf-8')) if (self.legion / 'installed.json').exists() else {}
        self.assertNotIn('backup', rec)

    def test_invalid_settings_left_alone(self):
        self.claude.mkdir()
        (self.claude / 'settings.json').write_text('{bad', encoding='utf-8')
        lines = self.apply('max')
        self.assertEqual((self.claude / 'settings.json').read_text(encoding='utf-8'), '{bad')
        self.assertTrue(any('not valid JSON' in l for l in lines), lines)
        self.assertTrue((self.claude / 'agents' / 'legion-reviewer.md').exists())

    def test_kept_lines_said_once(self):
        (self.claude / 'agents').mkdir(parents=True)
        (self.claude / 'agents' / 'legion-reviewer.md').write_text('mine', encoding='utf-8')
        (self.claude / 'settings.json').write_text('{"model": "opus"}', encoding='utf-8')
        self.assertEqual(len([l for l in self.apply() if 'left it as it is' in l or 'opus yourself' in l]), 2)
        self.assertEqual(self.apply(), [])  # nothing new to say at the next session start
        (self.claude / 'agents' / 'legion-reviewer.md').unlink()
        self.assertTrue(self.apply())  # the situation changed, so it speaks again

    def test_update_line_after_plugin_update(self):
        first = self.apply('max')
        self.assertEqual(first[0], 'Legion set up its helper agents for your Max plan.')
        (self.plugin / 'agent-templates' / 'reviewer.md').write_text(AGENT.format(n='reviewer') + 'More.\n', encoding='utf-8')
        second = self.apply('max')
        self.assertEqual(second[0], 'Legion refreshed its helper agents for your Max plan.')

    def test_older_plugin_leaves_newer_agents(self):
        self.set_version('0.1.1')
        self.apply()
        self.assertIn('version=0.1.1', self.agent('legion-reviewer'))
        agents = self.claude / 'agents'
        files = {p: p.read_bytes() for p in agents.glob('legion-*.md')}
        settings = (self.claude / 'settings.json').read_bytes()
        self.set_version('0.1.0')
        (self.plugin / 'agent-templates' / 'reviewer.md').write_text(AGENT.format(n='reviewer') + 'Older.\n', encoding='utf-8')
        self.assertEqual(self.apply(), [ra.OLDER])
        self.assertEqual({p: p.read_bytes() for p in agents.glob('legion-*.md')}, files)
        self.assertEqual((self.claude / 'settings.json').read_bytes(), settings)
        self.assertEqual(self.apply(), [])

    def test_newer_plugin_still_updates(self):
        self.set_version('0.1.0')
        self.apply()
        self.set_version('0.1.1')
        (self.plugin / 'agent-templates' / 'reviewer.md').write_text(AGENT.format(n='reviewer') + 'Newer.\n', encoding='utf-8')
        lines = self.apply()
        self.assertIn('version=0.1.1', self.agent('legion-reviewer'))
        self.assertIn('Newer.', self.agent('legion-reviewer'))
        self.assertIn('Legion refreshed its helper agents', lines[0])
        self.assertNotIn(ra.OLDER, lines)

    def test_unknown_version_does_not_block(self):
        (self.plugin / '.claude-plugin' / 'plugin.json').write_text('{"name": "legion"}', encoding='utf-8')
        self.apply()
        self.assertIn('version=unknown', self.agent('legion-reviewer'))
        (self.plugin / 'agent-templates' / 'reviewer.md').write_text(AGENT.format(n='reviewer') + 'Unknown.\n', encoding='utf-8')
        lines = self.apply()
        self.assertIn('Unknown.', self.agent('legion-reviewer'))
        self.assertNotIn(ra.OLDER, lines)

    def test_parse_orders_versions_numerically(self):
        self.assertGreater(ra._parse('0.1.10'), ra._parse('0.1.9'))
        self.assertIsNone(ra._parse('unknown'))

    def test_unreadable_agent_file_does_not_crash(self):
        (self.claude / 'agents').mkdir(parents=True)
        (self.claude / 'agents' / 'legion-reviewer.md').write_bytes(bytes([255, 254]) + b' not utf-8')
        lines = self.apply()
        self.assertTrue(any('legion-reviewer' in l and 'left it as it is' in l for l in lines), lines)

    def test_idempotent(self):
        self.assertTrue(self.apply('max'))
        files = list((self.claude / 'agents').glob('*.md')) + [self.claude / 'settings.json', self.legion / 'applied.json']
        before = {f: f.stat().st_mtime_ns for f in files}
        time.sleep(0.05)
        self.assertEqual(self.apply('max'), [])
        self.assertEqual(before, {f: f.stat().st_mtime_ns for f in files})


if __name__ == '__main__':
    unittest.main()
