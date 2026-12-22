"""Cloud mode: `--cloud` sets Legion up on a fresh cloud computer with no questions and no installs."""
import json, re, shlex, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))

from test_installer_e2e import Fake, PIN, PLUGINS, MODES  # noqa: E402
import test_bootstrap_sh as tbs  # noqa: E402
from installer import main as installer_main  # noqa: E402
from installer import profile  # noqa: E402
from installer.runner import Result  # noqa: E402
from installer.ui import Ui  # noqa: E402

BANNED = ('mise', 'winget', 'brew', 'apt', 'apt-get', 'curl', 'npm-install')


class CloudTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        t = Path(self.tmp.name)
        self.env = {'CLAUDE_CONFIG_DIR': str(t / 'claude'), 'LEGION_HOME': str(t / 'legion'), 'PATH': '',
                    'LEGION_BIN': str(t / 'legion' / 'bin')}
        self.legion, self.claude = t / 'legion', t / 'claude'

    def cloud(self, fake, *args):
        out = []
        ui = Ui(True, False, out=out.append, read=lambda q: self.fail('prompted: ' + q))
        code = installer_main.main(['--cloud', *args], runner=fake, ui=ui, env=self.env)
        return code, out

    def test_cloud_never_prompts(self):
        code, out = self.cloud(Fake(node='v22.11.0'))
        self.assertEqual(code, 0, out)

    def test_cloud_installs_no_runtimes(self):
        fake = Fake(node='v22.11.0')
        self.cloud(fake)
        for argv in fake.calls:
            self.assertNotIn(argv[0], BANNED, argv)
            if argv[0] == 'claude': self.assertNotIn('install.sh', ' '.join(argv))
        self.assertFalse([a for a in fake.mutations if a[0] != 'claude'], fake.mutations)

    def test_cloud_adds_marketplace_and_plugins(self):
        fake = Fake(node='v22.11.0')
        self.cloud(fake)
        self.assertIn('legion', fake.marketplaces)
        self.assertEqual(fake.refs.get('legion'), 'main')
        self.assertEqual(set(PLUGINS['mandatory']), set(fake.plugins))

    def test_cloud_pins_python3(self):
        self.cloud(Fake(node='v22.11.0'))
        self.assertEqual((self.legion / 'python').read_text(encoding='utf-8'), PIN + '\n')

    def test_cloud_skips_node_helpers_on_node_22(self):
        fake = Fake(node='v22.11.0')
        code, out = self.cloud(fake)
        self.assertEqual(code, 0)
        self.assertEqual(fake.mcps, [])
        self.assertIn('Node.js 24 or newer was not found', '\n'.join(out))

    def test_cloud_security_defaults_to_manual(self):
        self.cloud(Fake(node='v22.11.0'))
        self.assertEqual(json.loads((self.legion / 'security.json').read_text(encoding='utf-8'))['mode'], 'manual')
        s = json.loads((self.claude / 'settings.json').read_text(encoding='utf-8'))
        self.assertEqual(s['permissions']['defaultMode'], MODES['manual']['settings']['permissions']['defaultMode'])


    def test_cloud_explicit_security_wins(self):
        self.cloud(Fake(node='v22.11.0'), '--security', 'automatic')
        self.assertEqual(json.loads((self.legion / 'security.json').read_text(encoding='utf-8'))['mode'], 'automatic')

    def test_cloud_without_claude_fails_plainly(self):
        fake = Fake(node='v22.11.0')
        fake.run_orig = fake.run
        fake.run = lambda argv, **k: Result(127, '', 'not found') if argv[0] == 'claude' else fake.run_orig(argv, **k)
        code, out = self.cloud(fake)
        text = chr(10).join(out)
        self.assertEqual(code, 1)
        self.assertIn('Claude Code was not found on this cloud computer', text)
        self.assertNotIn('install.sh', text)
        self.assertNotIn('install.ps1', text)
        self.assertEqual(fake.mutations, [])


class CloudShTest(tbs.BootstrapTest):
    # reuse the stub harness only: drop the inherited tests so they do not run twice
    locals().update({n: None for n in dir(tbs.BootstrapTest) if n.startswith('test_')})

    def test_install_sh_cloud_hands_over(self):
        self.present('python3', 'curl')  # no git, mise, claude, brew: nothing may be installed
        rc, out, log = self.run_sh('--cloud', '--dry-run', os_name='Linux')
        self.assertEqual(rc, 0, out)
        self.assertIn('python3 -m installer --cloud --dry-run', log)
        self.assertIn('would run: python -m installer --cloud --dry-run', out)
        self.present()
        rc, out, log = self.run_sh('--cloud', '--dry-run', os_name='Linux', PATH=str(self.stubs) + '/none')
        self.assertIn('would run: python -m installer --cloud', out)


class CloudDocsTest(unittest.TestCase):
    def test_cloud_doc_has_setup_script(self):
        t = (ROOT / 'docs' / 'cloud.md').read_text(encoding='utf-8')
        self.assertIn('rm -rf /tmp/legion' + chr(10) + 'git clone --depth 1 --branch main https://github.com/subhash1208/legion /tmp/legion', t)
        self.assertIn('sh /tmp/legion/install.sh --cloud', t)
        self.assertIn('/legion:start', t)
        self.assertIn('will not start', t)
        self.assertNotIn('latest Legion', t)
        self.assertIn('setup log', t)
        low = t.lower()
        self.assertIn('environment variables', low)
        self.assertIn('never', low)
        self.assertIn('public', low)
        self.assertIn('docs/cloud.md', (ROOT / 'README.md').read_text(encoding='utf-8'))

    def test_checklist_has_cloud_step(self):
        lines = (ROOT / 'docs' / 'release-checklist.md').read_text(encoding='utf-8').splitlines()
        items = [l for l in lines if l[:1].isdigit() and '. ' in l[:4]]
        pub = next(i for i, l in enumerate(items) if 'Check that the repo is public' in l)
        for w in ('cloud session', 'second', 'whoami', 'HOME', '~/.legion/python'):
            self.assertIn(w, items[pub + 1])

    def test_cloud_doc_install_lines_in_code_blocks_pick_automatic(self):
        t = (ROOT / 'docs' / 'cloud.md').read_text(encoding='utf-8')
        blocks = re.findall(r'```\n(.*?)```', t, re.S)
        lines = [l for b in blocks for l in b.splitlines() if 'install.sh' in l]
        self.assertGreaterEqual(len(lines), 2, lines)
        for line in lines: self.assertIn('--security automatic', line)

    def test_cloud_doc_generic_line_has_valid_profile_names(self):
        t = (ROOT / 'docs' / 'cloud.md').read_text(encoding='utf-8')
        generic = [l for l in t.splitlines() if 'install.sh' in l and '--profile' in l]
        self.assertEqual(len(generic), 1, generic)
        words = shlex.split(generic[0])
        names = [w.partition('=')[0] for prev, w in zip(words, words[1:]) if prev == '--profile']
        self.assertEqual(names, ['agent_name', 'user_name', 'address', 'plan'])
        for name in names: self.assertIn(name, profile.FIELDS)


if __name__ == '__main__':
    unittest.main()
