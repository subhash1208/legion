"""MCP step: pinned npm install, node registration, same-name servers left alone. Fake claude/npm only."""
import json, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))

from fake_claude import FakeClaude  # noqa: E402
from installer import mcp  # noqa: E402
from installer.steps import Context, Options, Status  # noqa: E402
from installer.ui import Ui  # noqa: E402


LOCK = ROOT / 'installer' / 'data' / 'mcp-lock'


class McpStepTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / 'First Last' / '.legion'

    def go(self, fake, **opts):
        ctx = Context(Ui(True, False, out=lambda t: None), fake, {'LEGION_HOME': str(self.home)}, Options(**opts))
        return mcp.step_mcp(ctx)

    def rec(self):
        p = self.home / 'installed.json'
        return json.loads(p.read_text(encoding='utf-8')) if p.exists() else {}

    def adds(self, fake):
        return [a for a in fake.mutations if a[1:3] == ['mcp', 'add']]

    def test_fresh_install_runs_one_locked_npm_ci(self):
        fake = FakeClaude()
        self.assertEqual(self.go(fake).status, Status.DONE)
        npm = [a for a in fake.mutations if a[0] == 'npm']
        self.assertEqual(npm, [['npm', 'ci', '--ignore-scripts', '--prefix', str(self.home / 'mcp')]])
        for f in ('package.json', 'package-lock.json'):
            self.assertEqual((self.home / 'mcp' / f).read_bytes(), (LOCK / f).read_bytes())

    def test_lock_matches_mcp_json_and_has_integrity(self):
        lock = json.loads((LOCK / 'package-lock.json').read_text(encoding='utf-8'))['packages']
        for s in mcp.load_servers().values():
            self.assertEqual(lock[f'node_modules/{s["package"]}']['version'], s['version'])
        for path, p in lock.items():
            if path: self.assertTrue(p.get('integrity', '').startswith('sha'), path)
        deps = json.loads((LOCK / 'package.json').read_text(encoding='utf-8'))
        self.assertEqual(deps['dependencies'], {s['package']: s['version'] for s in mcp.load_servers().values()})

    def test_registers_user_scope_with_node_not_npx(self):
        fake = FakeClaude()
        self.go(fake)
        a = next(x for x in self.adds(fake) if 'memory' in x)
        entry = mcp.entry_path(self.home, '@modelcontextprotocol/server-memory', 'dist/index.js')
        self.assertEqual(a[a.index('--') + 1:], ['node', str(entry)])
        self.assertEqual(a[a.index('--scope') + 1], 'user')
        self.assertIn(f'MEMORY_FILE_PATH={self.home}/memory.jsonl', a)
        self.assertFalse(any('npx' in x for call in fake.calls for x in call))

    def test_second_run_makes_no_changes(self):
        fake = FakeClaude()
        self.go(fake)
        n = len(fake.mutations)
        self.assertEqual(self.go(fake).status, Status.ALREADY)
        self.assertEqual(len(fake.mutations), n)

    def test_existing_server_with_same_name_left_alone(self):
        fake = FakeClaude(mcps=['memory'])
        out = self.go(fake)
        self.assertNotEqual(out.status, Status.FAILED)
        self.assertIn('Already set up, left as it is', out.message)
        self.assertFalse(any('server-memory' in x or x == 'memory' for a in fake.mutations for x in a))
        self.assertTrue(any('sequential-thinking' in a for a in self.adds(fake)))

    def test_path_with_spaces(self):
        fake = FakeClaude()
        self.go(fake)
        a = self.adds(fake)[0]
        self.assertTrue(any(' ' in x and x.endswith('index.js') for x in a))

    def test_node_missing_skips_the_two_helpers_with_one_plain_line(self):
        fake = FakeClaude(node=None)
        out = self.go(fake)
        self.assertEqual(out.status, Status.SKIPPED)
        self.assertEqual(out.message, 'Skipped two optional helpers (memory and step-by-step thinking): '
                                      'Node.js 24 or newer was not found.')
        self.assertEqual(fake.mutations, [])

    def test_servers_run_on_mise_node_when_path_has_an_older_one(self):
        fake = FakeClaude(node='v22.0.0', mise_node=('/m/bin/node', 'v24.1.0'))
        self.assertEqual(self.go(fake).status, Status.DONE)
        for a in self.adds(fake): self.assertEqual(a[a.index('--') + 1], '/m/bin/node')

    def test_node_too_old(self):
        self.assertEqual(self.go(FakeClaude(node='v20.1.0')).status, Status.SKIPPED)

    def test_npm_failure_registers_nothing(self):
        fake = FakeClaude(fail=[('npm', 'ci')])
        o = self.go(fake)
        self.assertEqual(o.status, Status.FAILED)
        self.assertNotIn('Problem:', o.message)  # the installer adds that label once
        self.assertEqual(self.adds(fake), [])

    def test_partial_state_recovers(self):
        fake = FakeClaude()
        self.go(fake)
        fake.mcps.remove('memory')
        fake.mutations.clear()
        self.assertEqual(self.go(fake).status, Status.DONE)
        self.assertEqual([a[0] for a in fake.mutations], ['claude'])

    def test_record_lists_only_servers_added_now(self):
        self.go(FakeClaude(mcps=['memory']))
        self.assertEqual(set(self.rec()['mcp']), set(mcp.load_servers()) - {'memory'})

    def test_failed_registration_not_recorded(self):
        self.go(FakeClaude(fail=[('claude', 'mcp', 'add')]))
        self.assertNotIn('mcp', self.rec())

    def test_dry_run_records_nothing(self):
        self.assertEqual(self.go(FakeClaude(), dry_run=True).status, Status.DONE)
        self.assertFalse((self.home / 'installed.json').exists())


if __name__ == '__main__':
    unittest.main()
