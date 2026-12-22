"""installer --profile NAME=VALUE: checked before any step, saved before the steps, nothing written on a bad pair."""
import json, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))

from test_installer_e2e import Fake  # noqa: E402
from installer import main as installer_main  # noqa: E402
from installer.ui import Ui  # noqa: E402

BAD_PAIRS = ['colour=x', 'plan=team', 'address', 'address=', '=boss', 'agent_name=a<b', 'approvals=none',
             'lite=maybe', 'project=a\nb', 'user_name=' + 'x' * 41]


class ProfileFlag(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        t = Path(tmp.name)
        self.claude, self.legion = t / 'claude', t / 'legion'
        self.env = {'CLAUDE_CONFIG_DIR': str(self.claude), 'LEGION_HOME': str(self.legion), 'PATH': '',
                    'LEGION_BIN': str(self.legion / 'bin')}

    def run_main(self, *args, dry=False):
        fake = Fake(node='v22.11.0')
        fake.dry_run = dry
        out = []
        ui = Ui(True, False, out=out.append, read=lambda q: self.fail('prompted: ' + q))
        with mock.patch.object(installer_main, 'DryRunner', lambda: fake):
            code = installer_main.main(list(args), runner=fake, ui=ui, env=self.env)
        return code, out, fake

    def profile(self):
        return json.loads((self.legion / 'profile.json').read_text(encoding='utf-8'))

    def test_bad_pair_prints_problem_and_runs_nothing(self):
        for pair in BAD_PAIRS:
            with self.subTest(pair=pair):
                code, out, fake = self.run_main('--cloud', '--profile', pair)
                self.assertEqual(code, 1)
                self.assertEqual(len(out), 1, out)
                self.assertTrue(out[0].startswith('Problem: '), out)
                self.assertEqual((fake.calls, fake.mutations), ([], []))
                self.assertFalse(self.legion.exists())

    def test_bad_value_message_matches_profile_set(self):
        code, out, _ = self.run_main('--cloud', '--profile', 'plan=team')
        self.assertEqual((code, out), (1, ['Problem: plan must be pro or max.']))

    def test_one_bad_pair_blocks_the_good_ones(self):
        code, _, fake = self.run_main('--cloud', '--profile', 'address=boss', '--profile', 'plan=team')
        self.assertEqual(code, 1)
        self.assertEqual((fake.calls, self.legion.exists()), ([], False))

    def test_good_pairs_are_saved_and_named(self):
        code, out, _ = self.run_main('--cloud', '--profile', 'agent_name=Hex', '--profile', 'address=boss',
                                     '--profile', 'plan=max')
        self.assertEqual(code, 0, out)
        self.assertIn('Saved your setup answers: agent_name, address, plan.', out)
        self.assertEqual({k: self.profile()[k] for k in ('agent_name', 'address', 'plan')},
                         {'agent_name': 'Hex', 'address': 'boss', 'plan': 'max'})
        self.assertTrue(self.profile()['onboarded'])

    def test_repeated_name_last_one_wins(self):
        self.run_main('--cloud', '--profile', 'address=first', '--profile', 'address=boss')
        self.assertEqual(self.profile()['address'], 'boss')

    def test_dry_run_validates_and_writes_nothing(self):
        code, out, _ = self.run_main('--dry-run', '--profile', 'address=boss', '--profile', 'plan=max', dry=True)
        self.assertEqual(code, 0, out)
        self.assertIn('Nothing will be changed. This shows what would happen.', out)
        self.assertFalse(self.legion.exists())
        self.assertFalse(any('Saved your setup answers' in line for line in out))

    def test_dry_run_with_bad_pair_still_reports_problem(self):
        code, out, _ = self.run_main('--dry-run', '--profile', 'plan=team', dry=True)
        self.assertEqual((code, out), (1, ['Problem: plan must be pro or max.']))

    def test_merges_over_existing_profile_keeping_other_keys(self):
        self.legion.mkdir(parents=True)
        (self.legion / 'profile.json').write_text(json.dumps({'agent_name': 'Ava', 'lite': True, 'project': '/work',
                                                              'address': 'old', 'schema': 1}), encoding='utf-8')
        code, out, _ = self.run_main('--cloud', '--profile', 'address=boss', '--profile', 'plan=pro')
        self.assertEqual(code, 0, out)
        data = self.profile()
        self.assertEqual({k: data[k] for k in ('agent_name', 'lite', 'project', 'address', 'plan')},
                         {'agent_name': 'Ava', 'lite': True, 'project': '/work', 'address': 'boss', 'plan': 'pro'})

    def test_write_failure_says_problem_and_returns_1(self):
        with mock.patch('installer.profile.write_json_atomic', side_effect=OSError('disk full')):
            code, out, fake = self.run_main('--cloud', '--profile', 'address=boss')
        self.assertEqual((code, out), (1, ['Problem: could not save your setup answers (disk full).']))
        self.assertEqual(fake.calls, [])

    def test_profile_added_still_recorded_alongside_profile(self):
        code, out, _ = self.run_main('--cloud', '--profile-added', '/home/me/.bashrc', '--profile', 'address=boss')
        self.assertEqual(code, 0, out)
        record = json.loads((self.legion / 'installed.json').read_text(encoding='utf-8'))
        self.assertEqual(record['tools']['profile'], '/home/me/.bashrc')

    def test_unreadable_profile_is_left_alone_and_nothing_runs(self):
        self.legion.mkdir(parents=True)
        for raw in (b'{bad', b'[1, 2]', b'\xff\xfe\x00'):
            for dry in (False, True):
                with self.subTest(raw=raw, dry=dry):
                    (self.legion / 'profile.json').write_bytes(raw)
                    args = ('--dry-run',) if dry else ()
                    code, out, fake = self.run_main(*args, '--cloud', '--profile', 'address=boss', dry=dry)
                    self.assertEqual(code, 1)
                    self.assertEqual(len(out), 1, out)
                    self.assertTrue(out[0].startswith('Problem: your Legion profile could not be read'), out)
                    self.assertIn(str(self.legion / 'profile.json'), out[0])
                    self.assertEqual((self.legion / 'profile.json').read_bytes(), raw)
                    self.assertEqual(fake.calls, [])
                    self.assertFalse((self.legion / 'installed.json').exists())

    def test_no_profile_flag_leaves_existing_profile_untouched(self):
        self.legion.mkdir(parents=True)
        raw = b'{"agent_name": "Ava", "address": "boss", "plan": "pro", "schema": 1}'
        (self.legion / 'profile.json').write_bytes(raw)
        code, out, _ = self.run_main('--cloud')
        self.assertEqual(code, 0, out)
        self.assertEqual((self.legion / 'profile.json').read_bytes(), raw)
        self.assertFalse([line for line in out if line.startswith('Saved your setup answers')])


if __name__ == '__main__':
    unittest.main()
