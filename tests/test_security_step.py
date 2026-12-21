"""Security-mode step: choice, record in LEGION_HOME, settings written, never project/local."""
import json, os, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine import asks  # noqa: E402
from installer import floor, security  # noqa: E402
from installer.runner import DryRunner  # noqa: E402
from installer.steps import Context, Options, Status  # noqa: E402
from installer.ui import Ui  # noqa: E402

JARGON = ('classifier', 'defaultMode', 'allowlist')


class SecurityStepTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        t = Path(self.tmp.name)
        self.claude, self.legion = t / 'claude', t / 'legion'
        self.env = {'CLAUDE_CONFIG_DIR': str(self.claude), 'LEGION_HOME': str(self.legion)}
        self.settings = self.claude / 'settings.json'

    def put(self, obj):
        self.claude.mkdir(parents=True, exist_ok=True)
        self.settings.write_text(obj if isinstance(obj, str) else json.dumps(obj), encoding='utf-8')

    def go(self, kind='macos', answers=(), interactive=True, **opts):
        said, answers = [], list(answers)

        def read(q):
            if not answers: raise AssertionError('unexpected prompt: ' + q)
            return answers.pop(0)
        ui = Ui(opts.get('assume_yes', False), interactive, out=said.append, read=read)
        with mock.patch.object(security, 'detect_kind', return_value=kind):
            return security.step_security(Context(ui, DryRunner(), self.env, Options(**opts))), said

    def test_sandboxed_offered_only_on_mac_linux_wsl2(self):
        self.assertEqual(security.available_modes('windows'), ['automatic', 'manual'])
        for k in ('macos', 'linux', 'wsl2'): self.assertIn('sandboxed', security.available_modes(k))
        self.assertNotIn('sandboxed', security.available_modes('wsl1'))

    def test_native_windows_explains_why_no_sandbox(self):
        o, said = self.go('windows', ['2'])
        text = ' '.join(said)
        self.assertIn('does not run on plain Windows', text)
        self.assertIn('WSL2', text)
        self.assertIn('safety rules and Legion hooks still apply', text)
        self.assertNotIn('sandboxed:', text)
        self.assertEqual(o.status, Status.DONE)

    def test_sandboxed_flag_on_windows_is_a_problem_and_writes_nothing(self):
        o, _ = self.go('windows', security='sandboxed', assume_yes=True, interactive=False)
        self.assertEqual(o.status, Status.FAILED)
        self.assertIn('not available here', o.message)
        self.assertFalse(self.legion.exists() or self.settings.exists())

    def test_each_mode_is_explained_in_plain_words(self):
        for m, d in security.load_modes().items():
            self.assertLess(len(d['explain']), 300, m)
            self.assertFalse([j for j in JARGON if j in d['explain']], m)
        _, said = self.go('macos', ['1'])
        self.assertTrue(any('automatic:' in s for s in said) and any('sandboxed:' in s for s in said))

    def test_choice_recorded_in_legion_home_not_claude_home(self):
        o, said = self.go(answers=['2'])
        rec = json.loads((self.legion / 'security.json').read_text())
        self.assertEqual((rec['mode'], rec['scope'], rec['by']), ('manual', 'user', 'installer'))
        self.assertFalse((self.claude / 'security.json').exists())
        self.assertIn('Loosening it needs a command you run yourself', o.message)

    def test_settings_match_mode_and_keep_the_rest(self):
        for mode, idx in (('automatic', '1'), ('manual', '2'), ('sandboxed', '3')):
            with self.subTest(mode=mode):
                self.setUp()
                self.put({'model': 'm', '//note': 'keep', 'permissions': {'deny': ['Bash(x)', 'Read(y)']}})
                self.go(answers=[idx])
                s = json.loads(self.settings.read_text())
                self.assertEqual(s['model'], 'm')
                self.assertEqual(s['permissions']['deny'], ['Bash(x)', 'Read(y)'])
                want = security.load_modes()[mode]['settings']
                self.assertEqual(s['permissions']['defaultMode'], want['permissions']['defaultMode'])
                if mode == 'automatic': self.assertEqual(s['permissions']['defaultMode'], 'auto')
                if mode == 'manual': self.assertNotIn('allow', s['permissions'])  # read-only commands never ask; a wildcard allow such as git diff * could write files with --output
                if mode == 'sandboxed': self.assertEqual(s['sandbox'], want['sandbox'])
                self.assertEqual(list(s)[:2], ['model', '//note'])

    def test_never_writes_project_or_local_settings(self):
        cwd = os.getcwd()
        with tempfile.TemporaryDirectory() as d:
            os.chdir(d)
            try:
                self.go(answers=['2'])
                self.assertEqual(list(Path(d).rglob('settings*.json')), [])
            finally:
                os.chdir(cwd)
        self.assertFalse((self.claude / 'settings.local.json').exists())

    def test_no_default_and_no_tty_leaves_mode_unset(self):
        self.put({'a': 1})
        before = self.settings.read_bytes()
        o, _ = self.go(interactive=False)
        self.assertEqual(o.status, Status.SKIPPED)
        self.assertIn('Run the installer again in a terminal', o.message)
        self.assertEqual(self.settings.read_bytes(), before)
        self.assertFalse(self.legion.exists())

    def test_security_flag_with_yes_applies_without_prompt(self):
        o, _ = self.go(security='manual', assume_yes=True, interactive=False)
        self.assertEqual(o.status, Status.DONE)
        self.assertEqual(security.read_record(self.legion)['mode'], 'manual')
        self.assertEqual(json.loads(self.settings.read_text())['permissions']['defaultMode'], 'default')

    def test_second_run_changes_nothing_and_does_not_reask(self):
        self.go(answers=['2'])
        stamp = (self.settings.read_bytes(), (self.legion / 'security.json').read_bytes(), self.settings.stat().st_mtime_ns)
        o, _ = self.go(answers=[])
        self.assertEqual(o.status, Status.ALREADY)
        self.assertEqual(stamp, (self.settings.read_bytes(), (self.legion / 'security.json').read_bytes(), self.settings.stat().st_mtime_ns))

    def test_backup_made_once_before_first_change(self):
        self.put({'a': 1})
        original = self.settings.read_bytes()
        self.go(answers=['2'])
        self.assertEqual((self.claude / 'settings.json.legion-backup').read_bytes(), original)

    def test_existing_different_user_value_is_not_overwritten_silently(self):
        self.put({'permissions': {'defaultMode': 'acceptEdits'}})
        o, _ = self.go(security='automatic', assume_yes=True, interactive=False)
        self.assertIn('Kept your current setting for permissions.defaultMode', o.message)
        self.assertEqual(json.loads(self.settings.read_text())['permissions']['defaultMode'], 'acceptEdits')
        self.assertEqual(security.read_record(self.legion)['kept'], ['permissions.defaultMode'])

    def test_existing_different_value_asks_and_can_replace(self):
        self.put({'permissions': {'defaultMode': 'acceptEdits'}})
        self.go(answers=['1', 'y'])
        self.assertEqual(json.loads(self.settings.read_text())['permissions']['defaultMode'], 'auto')

    def test_record_is_protected_by_floor(self):
        self.assertTrue(any(r.startswith(('Edit(', 'Write(')) and '.legion/security.json' in r for r in floor.floor_rules()))

    def test_dry_run_writes_nothing(self):
        o, _ = self.go(answers=['2'], dry_run=True)
        self.assertEqual(o.status, Status.DONE)
        self.assertIn('Would set manual', o.message)
        self.assertFalse(self.settings.exists() or self.legion.exists())

    def test_automatic_disabled_falls_back_to_manual_message(self):
        self.put({'permissions': {'disableAutoMode': 'disable'}})
        o, said = self.go(answers=['1'])
        text = ' '.join(said)
        self.assertNotIn('automatic:', text)
        self.assertIn('Automatic mode is turned off', text)
        self.assertIn('Manual is the closest choice', text)
        self.assertEqual(security.read_record(self.legion)['mode'], 'manual')
        o, _ = self.go(security='automatic', interactive=False, assume_yes=True)
        self.assertEqual(o.status, Status.ALREADY)  # record from the first call exists

    def test_automatic_flag_refused_when_disabled(self):
        self.put({'disableAutoMode': 'disable'})
        o, _ = self.go(security='automatic', assume_yes=True, interactive=False)
        self.assertEqual(o.status, Status.FAILED)

    def test_bad_settings_shape_is_plain_problem(self):
        self.put({'permissions': []})
        before = self.settings.read_bytes()
        o, _ = self.go(answers=['2'])
        self.assertEqual(o.status, Status.FAILED)
        self.assertEqual(self.settings.read_bytes(), before)
        self.assertFalse(self.legion.exists())

    def test_invalid_json_untouched(self):
        self.put('{oops')
        o, _ = self.go(answers=['2'])
        self.assertEqual(o.status, Status.FAILED)
        self.assertEqual(self.settings.read_text(), '{oops')

    def record(self):
        return json.loads((self.legion / 'installed.json').read_text(encoding='utf-8'))

    def test_step_records_absent_mode_key_on_empty_settings(self):
        self.go(answers=['2'])
        self.assertEqual(self.record()['security']['permissions.defaultMode'], {'absent': True})

    def test_step_dry_run_records_nothing(self):
        self.go(answers=['2'], dry_run=True)
        self.assertFalse((self.legion / 'installed.json').exists())

    def test_change_records_previous_value_and_backup(self):
        self.put({'permissions': {'defaultMode': 'acceptEdits'}})
        self.assertEqual(security.change(self.legion, self.claude, 'manual', from_claude=False, kind='macos')[0], 0)
        self.assertEqual(self.record()['security'], {'permissions.defaultMode': {'before': 'acceptEdits'}})
        self.assertEqual(self.record()['backup'], [str(self.claude / 'settings.json.legion-backup')])

    def test_change_for_a_project_records_under_its_key_only(self):
        proj = Path(self.tmp.name) / 'proj'
        proj.mkdir()
        code, _ = security.change(self.legion, self.claude, 'manual', from_claude=False, kind='macos', project=proj)
        self.assertEqual(code, 0)
        rec = self.record()
        self.assertEqual(rec['project_security'], {asks.project_key(proj): {'permissions.defaultMode': {'absent': True}}})
        self.assertNotIn('security', rec)

    def test_change_user_level_records_security_not_project(self):
        security.change(self.legion, self.claude, 'manual', from_claude=False, kind='macos')
        self.assertNotIn('project_security', self.record())

    def test_befores_absent_and_before_values(self):
        old = {'permissions': {'defaultMode': 'auto'}}
        new = {'permissions': {'defaultMode': 'default'}, 'sandbox': {'enabled': True}}
        self.assertEqual(security.befores(old, new),
                         {'permissions.defaultMode': {'before': 'auto'}, 'sandbox.enabled': {'absent': True}})

    def test_befores_removed_key_records_its_old_value(self):
        self.assertEqual(security.befores({'permissions': {'allow': ['x']}}, {}), {'permissions.allow': {'before': ['x']}})

    def test_befores_null_old_value_is_still_recorded(self):
        self.assertEqual(security.befores({'permissions': {'x': None}}, {}), {'permissions.x': {'before': None}})

    def test_befores_unchanged_and_other_sections_ignored(self):
        old = {'model': 'a', 'permissions': {'deny': ['x']}}
        self.assertEqual(security.befores(old, {'model': 'b', 'permissions': {'deny': ['x']}}), {})

    def test_befores_non_dict_section_counts_as_empty(self):
        self.assertEqual(security.befores({'permissions': []}, {'permissions': {'defaultMode': 'default'}}),
                         {'permissions.defaultMode': {'absent': True}})


if __name__ == '__main__':
    unittest.main()
