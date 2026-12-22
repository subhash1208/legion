"""legion cloud: prints the cloud setup script with this computer's answers, and writes nothing."""
import io, json, shlex, shutil, subprocess, sys, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))

from test_installer_e2e import Fake  # noqa: E402
from installer import legion_cli  # noqa: E402
from installer import main as installer_main  # noqa: E402
from installer.ui import Ui  # noqa: E402

SH = shutil.which('sh')
PREFIX = ['sh', '/tmp/legion/install.sh', '--cloud']
MISSING = 'Some setup answers are missing, so cloud sessions will still ask them.'
FULL = {'agent_name': 'Hex', 'user_name': 'Sam', 'address': 'boss', 'plan': 'pro', 'approvals': 'needed'}
HOSTILE = {
    'spaces': 'Ava Lee',
    'quotes': 'O\'Neil "Ace"',
    'dollar_paren': '$(id)',
    'backticks': '`id`',
    'semicolon': 'a;rm -rf x',
    'mixed': 'x\'$(touch y)`;"&|',
    'unicode': 'Zoë',
    'max_length': 'a' * 40,
}


def cloud(home, *argv):
    out = io.StringIO()
    with redirect_stdout(out):
        code = legion_cli.main(['cloud', *argv], env={'LEGION_HOME': str(home)}, stdin=io.StringIO())
    return code, out.getvalue()


def tokens(out):
    return shlex.split(out.rstrip('\n').splitlines()[-1])


def tree(home):
    if not home.exists(): return None
    return {p: p.read_bytes() if p.is_file() else None for p in home.rglob('*')}


class CloudCommand(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / 'legion'

    def save(self, data):
        self.home.mkdir(parents=True, exist_ok=True)
        (self.home / 'profile.json').write_text(json.dumps(data), encoding='utf-8')

    def test_cloud_full_profile_prints_exact_script(self):
        self.save({**FULL, 'schema': 1})
        code, out = cloud(self.home)
        self.assertEqual(code, 0)
        self.assertEqual(out, '\n'.join([
            'Paste these lines into the "Setup script" box of your cloud environment (claude.ai/code, New, Environments):',
            '',
            'rm -rf /tmp/legion',
            'git clone --depth 1 --branch main https://github.com/subhash1208/legion /tmp/legion',
            'sh /tmp/legion/install.sh --cloud --profile agent_name=Hex --profile user_name=Sam --profile address=boss'
            ' --profile plan=pro --profile approvals=needed --security automatic',
        ]) + '\n')
        self.assertNotIn(MISSING, out)

    def test_cloud_script_is_last_and_unindented(self):
        self.save(FULL)
        lines = cloud(self.home)[1].splitlines()
        self.assertTrue(lines[-1].startswith('sh /tmp/legion/install.sh --cloud'))
        self.assertFalse(lines[-1][:1].isspace())

    def test_cloud_default_security_is_automatic(self):
        self.save(FULL)
        self.assertEqual(tokens(cloud(self.home)[1])[-2:], ['--security', 'automatic'])

    def test_cloud_security_flag_is_always_printed(self):
        for mode in ('manual', 'sandboxed', 'automatic'):
            with self.subTest(mode=mode):
                self.save(FULL)
                self.assertEqual(tokens(cloud(self.home, '--security', mode)[1])[-2:], ['--security', mode])

    def test_cloud_unknown_security_is_refused(self):
        self.save(FULL)
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = legion_cli.main(['cloud', '--security', 'yolo'], env={'LEGION_HOME': str(self.home)}, stdin=io.StringIO())
        self.assertEqual(code, 2)
        self.assertIn('invalid choice', err.getvalue())
        self.assertNotIn('install.sh', out.getvalue())

    def test_cloud_never_carries_lite_project_machine_or_onboarded(self):
        self.save({**FULL, 'lite': True, 'project': '/work/app', 'machine': {'os': 'Windows'}, 'onboarded': '2026-12-01'})
        line = tokens(cloud(self.home)[1])
        self.assertEqual(line, PREFIX + ['--profile', 'agent_name=Hex', '--profile', 'user_name=Sam',
                                         '--profile', 'address=boss', '--profile', 'plan=pro',
                                         '--profile', 'approvals=needed', '--security', 'automatic'])

    def test_cloud_no_profile_prints_note_and_working_script(self):
        code, out = cloud(self.home)
        self.assertEqual(code, 0)
        self.assertIn(MISSING, out)
        self.assertEqual(tokens(out), PREFIX + ['--security', 'automatic'])
        self.assertLess(out.index(MISSING), out.index('rm -rf /tmp/legion'))

    def test_cloud_partial_profile_prints_note_and_only_present_answers(self):
        cases = {
            'agent name only': ({'agent_name': 'Ava'}, ['--profile', 'agent_name=Ava']),
            'missing plan': ({'agent_name': 'Ava', 'address': 'boss'},
                             ['--profile', 'agent_name=Ava', '--profile', 'address=boss']),
        }
        for name, (data, pairs) in cases.items():
            with self.subTest(name):
                self.save(data)
                code, out = cloud(self.home)
                self.assertEqual(code, 0)
                self.assertIn(MISSING, out)
                self.assertEqual(tokens(out), PREFIX + pairs + ['--security', 'automatic'])

    def test_cloud_complete_profile_prints_no_note(self):
        self.save(FULL)
        self.assertNotIn(MISSING, cloud(self.home)[1])

    def test_cloud_unreadable_profile_says_bad_profile_and_exits_1(self):
        for name, write in {
            'not json': lambda p: p.write_text('{bad', encoding='utf-8'),
            'json list': lambda p: p.write_text('[1, 2]', encoding='utf-8'),
            'not utf-8': lambda p: p.write_bytes(b'\xff\xfe\x00'),
            'folder in the way': lambda p: p.mkdir(),
        }.items():
            with self.subTest(name):
                self.home.mkdir(parents=True, exist_ok=True)
                write(self.home / 'profile.json')
                code, out = cloud(self.home)
                self.assertEqual(code, 1)
                self.assertEqual(out, legion_cli.BAD_PROFILE + '\n')
                target = self.home / 'profile.json'
                if target.is_dir(): target.rmdir()
                else: target.unlink()

    def test_cloud_hostile_values_survive_shell_quoting(self):
        for name, value in HOSTILE.items():
            with self.subTest(name):
                self.save({'agent_name': value, 'user_name': value, 'address': value, 'plan': 'pro'})
                out = cloud(self.home)[1]
                self.assertEqual(tokens(out), PREFIX + ['--profile', f'agent_name={value}', '--profile', f'user_name={value}',
                                                        '--profile', f'address={value}', '--profile', 'plan=pro',
                                                        '--security', 'automatic'])
                if SH:
                    check = subprocess.run([SH, '-n'], input=out.splitlines()[-1] + '\n', capture_output=True, text=True)
                    self.assertEqual(check.returncode, 0, check.stderr)

    def test_cloud_invalid_stored_values_are_left_out(self):
        bad = {'agent_name': 'Ha\nmax', 'user_name': 'a<b', 'address': 'x' * 41, 'plan': 'team', 'approvals': 5,
               'lite': True}
        for name in ('agent_name', 'user_name', 'address', 'plan', 'approvals'):
            with self.subTest(name):
                self.save({**FULL, name: bad[name]})
                line = tokens(cloud(self.home)[1])
                self.assertFalse([t for t in line if t.startswith(f'{name}=')], line)
                self.assertIn('--security', line)
        self.save({**FULL, 'agent_name': '', 'address': '   ', 'plan': None})
        line = tokens(cloud(self.home)[1])
        self.assertEqual(line, PREFIX + ['--profile', 'user_name=Sam', '--profile', 'approvals=needed',
                                         '--security', 'automatic'])

    def test_cloud_writes_nothing_to_disk(self):
        self.save(FULL)
        before = tree(self.home)
        cloud(self.home)
        cloud(self.home, '--security', 'manual')
        self.assertEqual(tree(self.home), before)

    def test_cloud_without_profile_creates_no_folder(self):
        cloud(self.home)
        self.assertFalse(self.home.exists())


class CloudRoundTrip(unittest.TestCase):
    ANSWERS = {'agent_name': 'Hex', 'user_name': 'Sam', 'address': 'boss', 'plan': 'max', 'approvals': 'strict'}

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        t = Path(tmp.name)
        self.laptop, self.cloud_home, self.claude = t / 'laptop', t / 'cloud' / 'legion', t / 'cloud' / 'claude'
        self.env = {'CLAUDE_CONFIG_DIR': str(self.claude), 'LEGION_HOME': str(self.cloud_home), 'PATH': '',
                    'LEGION_BIN': str(self.cloud_home / 'bin')}

    def test_printed_profile_args_rebuild_answers_and_agents_on_a_fresh_computer(self):
        self.laptop.mkdir(parents=True)
        (self.laptop / 'profile.json').write_text(json.dumps(self.ANSWERS), encoding='utf-8')
        _, out = cloud(self.laptop)
        args = tokens(out)[3:]
        self.assertEqual(args[0], '--profile')
        messages = []
        ui = Ui(True, False, out=messages.append, read=lambda q: self.fail('prompted: ' + q))
        code = installer_main.main(['--cloud', *args], runner=Fake(node='v22.11.0'), ui=ui, env=self.env)
        self.assertEqual(code, 0, messages)
        data = json.loads((self.cloud_home / 'profile.json').read_text(encoding='utf-8'))
        self.assertEqual({k: data[k] for k in self.ANSWERS}, self.ANSWERS)
        self.assertTrue(data.get('onboarded'))
        implementer = (self.claude / 'agents' / 'legion-implementer.md').read_text(encoding='utf-8')
        self.assertIn('model: claude-sonnet-5-6\n', implementer)
        self.assertNotIn('claude-haiku-5-5', implementer)


if __name__ == '__main__':
    unittest.main()
