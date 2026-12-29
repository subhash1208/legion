"""End to end: all five steps against a fake claude, temp homes, no network, no real settings."""
import json, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))

from fake_claude import FakeClaude  # noqa: E402
from installer import main as installer_main  # noqa: E402
from installer.runner import Result  # noqa: E402
from installer.ui import Ui  # noqa: E402

PIN = 'C:/Py313/python.exe'
DATA = ROOT / 'installer' / 'data'
PLUGINS = json.loads((DATA / 'plugins.json').read_text(encoding='utf-8'))
SERVERS = json.loads((DATA / 'mcp.json').read_text(encoding='utf-8'))['servers']
MODES = json.loads((DATA / 'modes.json').read_text(encoding='utf-8'))


class Fake(FakeClaude):
    """FakeClaude plus the Python the prerequisite check looks for; dry_run records instead of applying."""
    dry_run = False

    def run(self, argv, *, changes=False, timeout=600, env=None):
        if argv[:2] == ['mise', 'which']: return Result(127, '', 'mise not found')
        if '-c' in argv: return Result(0, PIN + chr(10), '')  # sys.executable of the Python found
        if argv[0] in ('python3', 'python', 'py', PIN): return Result(0, 'Python 3.13.1' + chr(10), '')
        if self.dry_run and changes:
            self.mutations.append(list(argv))
            return Result(0, '', '')
        return super().run(argv, changes=changes, timeout=timeout, env=env)


class E2ETest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        t = Path(self.tmp.name)
        self.claude, self.solis = t / 'claude', t / 'solis'
        self.env = {'CLAUDE_CONFIG_DIR': str(self.claude), 'SOLIS_HOME': str(self.solis), 'PATH': '',
                    'SOLIS_BIN': str(self.solis / 'bin')}  # never the real ~/.local/bin
        self.settings = self.claude / 'settings.json'

    def run_installer(self, fake, *args, interactive=False, answers=()):
        out, prompts, answers = [], [], list(answers)

        def read(q):
            prompts.append(q)
            return answers.pop(0)
        ui = Ui('--yes' in args, interactive, out=out.append, read=read)
        with mock.patch.object(installer_main, 'DryRunner', lambda: fake):
            code = installer_main.main(list(args), runner=fake, ui=ui, env=self.env)
        return code, out, prompts

    def snapshot(self):
        return {str(p.relative_to(self.tmp.name)): p.read_bytes() for p in Path(self.tmp.name).rglob('*') if p.is_file()}

    def test_fresh_run_exits_0_and_everything_is_in_place(self):
        fake = Fake()
        code, out, _ = self.run_installer(fake, '--yes', '--security', 'manual')
        self.assertEqual(code, 0)
        self.assertEqual(set(PLUGINS['mandatory']), set(fake.plugins))
        self.assertEqual(set(SERVERS), set(fake.mcps))
        settings = json.loads(self.settings.read_text(encoding='utf-8'))
        self.assertTrue(set(settings['permissions']['deny']) >= set(installer_main.floor.floor_rules()))
        self.assertEqual(settings['permissions']['defaultMode'], MODES['manual']['settings']['permissions']['defaultMode'])
        self.assertEqual(json.loads((self.solis / 'security.json').read_text(encoding='utf-8'))['mode'], 'manual')
        self.assertEqual((self.solis / 'python').read_text(encoding='utf-8'), PIN + chr(10))
        self.assertEqual(out[-1].strip(), installer_main.CLOSING)

    def test_second_run_changes_nothing(self):
        fake = Fake()
        self.run_installer(fake, '--yes', '--security', 'manual')
        before, mtime = self.snapshot(), self.settings.stat().st_mtime_ns
        fake.mutations.clear()
        code, out, _ = self.run_installer(fake, '--yes', '--security', 'manual')
        self.assertEqual(code, 0)
        self.assertEqual(fake.mutations, [])
        self.assertEqual(self.snapshot(), before)  # no new file, so no new backup either
        self.assertEqual(self.settings.stat().st_mtime_ns, mtime)
        results = [l for l in out if l.startswith(('Done.', 'Already done', 'Checked. ', 'Skipped', 'Problem'))]
        self.assertEqual(len(results), 6)
        self.assertTrue(results[0].startswith('Checked. '), results)  # step 1 only looks, so it says so
        self.assertTrue(all(l.startswith('Already done') for l in results[1:]), results)

    def test_dry_run_changes_nothing_anywhere(self):
        fake = Fake()
        fake.dry_run = True
        code, out, _ = self.run_installer(fake, '--dry-run', '--yes', '--security', 'manual')
        self.assertEqual(code, 0, out)
        self.assertEqual(self.snapshot(), {})
        self.assertFalse(self.solis.exists())
        self.assertEqual((fake.plugins, fake.mcps), ([], []))

    def test_output_has_no_secret_prompts(self):
        fake = Fake()
        _, _, prompts = self.run_installer(fake, interactive=True, answers=['n', 'n', '2'])
        self.assertTrue(prompts)
        for p in prompts:
            self.assertFalse(any(w in p.lower() for w in ('key', 'token', 'password', 'secret')), p)

    def test_no_tty_run_leaves_security_unset_and_says_so(self):
        fake = Fake()
        code, out, _ = self.run_installer(fake)
        self.assertEqual(code, 0)
        self.assertTrue(self.settings.exists())
        self.assertFalse((self.solis / 'security.json').exists())
        self.assertIn('Run the installer again in a terminal', '\n'.join(out))

    def test_output_explains_jargon(self):
        _, out, _ = self.run_installer(Fake(), '--yes', '--security', 'manual')
        first = next(i for i, l in enumerate(out) if 'plugin' in l.lower())
        self.assertTrue(any('agents, skills' in l for l in out[:first + 1]), 'plugin used before it is explained')
        for word in ('MCP', 'hooks', 'dependencies'):
            self.assertFalse([l for l in out if word.lower() in l.lower()], f'{word} is never explained, so it is not used')

    def test_docs_match_data(self):
        docs = (ROOT / 'docs' / 'install.md').read_text(encoding='utf-8')
        ids = PLUGINS['mandatory'] + list(PLUGINS['optional'].values())
        for name in [*ids, *SERVERS]:
            self.assertIn(name, docs)

    def test_docs_say_how_to_update(self):
        docs = (ROOT / 'docs' / 'install.md').read_text(encoding='utf-8')
        section = docs.split('## Updating', 1)[1].split('\n## ', 1)[0]
        self.assertIn('solis update', section)
        self.assertIn('in your own terminal', section)


if __name__ == '__main__':
    unittest.main()
