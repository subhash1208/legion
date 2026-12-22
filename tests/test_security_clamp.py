"""Security step under Claude: a fresh computer may be tightened to manual, never loosened; no marker means no clamp."""
import json, shutil, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))

from installer import security  # noqa: E402
from installer.runner import DryRunner  # noqa: E402
from installer.steps import Context, Options, Status  # noqa: E402
from installer.ui import Ui  # noqa: E402
from test_installer_e2e import MODES  # noqa: E402

DEFAULT_MODE = MODES['manual']['settings']['permissions']['defaultMode']
AUTO_MODE = MODES['automatic']['settings']['permissions']['defaultMode']
MARKERS = [{'CLAUDECODE': '1'}, {'CLAUDE_CODE_CHILD_SESSION': '1'}, {'CLAUDECODE': ''}]


class SecurityClamp(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        t = Path(tmp.name)
        self.claude, self.legion = t / 'claude', t / 'legion'
        self.settings = self.claude / 'settings.json'
        self.base_env = {'CLAUDE_CONFIG_DIR': str(self.claude), 'LEGION_HOME': str(self.legion)}

    def put(self, obj):
        self.claude.mkdir(parents=True, exist_ok=True)
        self.settings.write_text(json.dumps(obj), encoding='utf-8')

    def step(self, extra=None, **opts):
        said = []
        ui = Ui(True, False, out=said.append, read=lambda q: self.fail('prompted: ' + q))
        env = {**self.base_env, **(extra or {})}
        opts = {'assume_yes': True, **opts}
        with mock.patch.object(security, 'detect_kind', return_value='linux'):
            return security.step_security(Context(ui, DryRunner(), env, Options(**opts))), said

    def mode_in_settings(self):
        return json.loads(self.settings.read_text(encoding='utf-8'))['permissions']['defaultMode']

    def test_step_fresh_computer_under_claude_is_tightened_to_manual(self):
        for extra in MARKERS:
            for mode in ('automatic', 'sandboxed'):
                with self.subTest(marker=extra, asked=mode):
                    shutil.rmtree(self.claude, ignore_errors=True)
                    shutil.rmtree(self.legion, ignore_errors=True)
                    o, _ = self.step(extra, security=mode)
                    self.assertEqual(o.status, Status.DONE, o.message)
                    self.assertEqual(self.mode_in_settings(), DEFAULT_MODE)
                    self.assertEqual(security.read_record(self.legion)['mode'], 'manual')
                    self.assertIn(mode, o.message)
                    self.assertIn(f'legion security {mode}', o.message)

    def test_step_manual_under_claude_stays_manual_with_plain_message(self):
        o, _ = self.step(MARKERS[0], security='manual')
        self.assertEqual(o.status, Status.DONE)
        self.assertEqual(security.read_record(self.legion)['mode'], 'manual')
        self.assertNotIn('could not pick', o.message)

    def test_step_settings_already_automatic_without_record_is_not_loosened_or_clamped(self):
        self.put({'permissions': {'defaultMode': AUTO_MODE}})
        o, _ = self.step(MARKERS[0], security='automatic')
        self.assertEqual(o.status, Status.DONE)
        self.assertEqual(security.read_record(self.legion)['mode'], 'automatic')
        self.assertEqual(self.mode_in_settings(), AUTO_MODE)
        self.assertNotIn('could not pick', o.message)

    def test_step_without_markers_cloud_automatic_really_sets_automatic(self):
        o, _ = self.step(None, security='automatic', cloud=True)
        self.assertEqual(o.status, Status.DONE, o.message)
        self.assertEqual(security.read_record(self.legion)['mode'], 'automatic')
        self.assertEqual(self.mode_in_settings(), AUTO_MODE)
        self.assertNotIn('could not pick', o.message)

    def test_step_clamp_keeps_user_value_and_says_so(self):
        self.put({'permissions': {'defaultMode': 'acceptEdits'}})
        o, _ = self.step(MARKERS[0], security='automatic')
        self.assertEqual(o.status, Status.DONE, o.message)
        self.assertEqual(self.mode_in_settings(), 'acceptEdits')
        self.assertEqual(security.read_record(self.legion)['mode'], 'manual')
        self.assertIn('Kept your current setting for permissions.defaultMode', o.message)

    def test_step_existing_record_under_claude_is_unchanged(self):
        security.write_record(self.legion, 'sandboxed')
        record = (self.legion / 'security.json').read_bytes()
        o, _ = self.step(MARKERS[0], security='automatic')
        self.assertEqual(o.status, Status.ALREADY)
        self.assertEqual((self.legion / 'security.json').read_bytes(), record)
        self.assertFalse(self.settings.exists())

    def test_step_dry_run_under_claude_writes_nothing(self):
        o, _ = self.step(MARKERS[0], security='automatic', dry_run=True)
        self.assertEqual(o.status, Status.DONE)
        self.assertIn('Would set manual', o.message)
        self.assertFalse(self.settings.exists() or self.legion.exists())


if __name__ == '__main__':
    unittest.main()
