"""Floor step writes the install record: safety rules added, helper fork turned off, settings backup. Temp folders only."""
import json, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))

from installer import floor  # noqa: E402
from installer.steps import Status  # noqa: E402
from test_floor import ctx, env_of  # noqa: E402


class FloorRecordTest(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.home = Path(t.name) / 'claude'
        self.home.mkdir()
        self.f = self.home / 'settings.json'
        self.legion = Path(t.name) / 'legion'
        self.record = self.legion / 'installed.json'

    def rec(self):
        return json.loads(self.record.read_text(encoding='utf-8'))

    def test_step_records_the_safety_rules_it_added(self):
        floor.step_floor(ctx(self.home))
        self.assertEqual(sorted(self.rec()['floor_rules']),
                         sorted(floor.floor_rules() + floor.custom_rules(env_of(self.home))))
        self.assertIs(self.rec()['fork_env'], True)  # the fork rule is set on a fresh file too

    def test_step_records_fork_env_when_it_turns_helper_fork_off(self):
        self.f.write_text('{"env": {"FOO": "1"}}')
        floor.step_floor(ctx(self.home))
        self.assertIs(self.rec()['fork_env'], True)

    def test_step_does_not_record_a_fork_value_the_user_set(self):
        self.f.write_text('{"env": {"CLAUDE_CODE_FORK_SUBAGENT": "1"}}')
        floor.step_floor(ctx(self.home))
        self.assertNotIn('fork_env', self.rec())

    def test_step_records_the_backup_it_made(self):
        self.f.write_text('{"model": "m"}')
        floor.step_floor(ctx(self.home))
        self.assertEqual(self.rec()['backup'], [str(self.home / 'settings.json.legion-backup')])

    def test_step_records_no_backup_when_settings_was_missing(self):
        floor.step_floor(ctx(self.home))
        self.assertNotIn('backup', self.rec())

    def test_step_second_run_records_nothing_new(self):
        floor.step_floor(ctx(self.home))
        before = self.record.read_bytes()
        self.assertIs(floor.step_floor(ctx(self.home)).status, Status.ALREADY)
        self.assertEqual(self.record.read_bytes(), before)

    def test_step_rules_already_in_place_are_not_recorded(self):
        floor.step_floor(ctx(self.home))
        self.record.unlink()
        self.assertIs(floor.step_floor(ctx(self.home)).status, Status.ALREADY)
        self.assertFalse(self.record.exists())

    def test_step_dry_run_records_nothing(self):
        self.f.write_text('{"env": {"FOO": "1"}}')
        floor.step_floor(ctx(self.home, dry_run=True))
        self.assertFalse(self.record.exists())


if __name__ == '__main__':
    unittest.main()
