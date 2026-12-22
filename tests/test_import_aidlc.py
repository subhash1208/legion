"""tools/import_aidlc.convert drops engine-only keys from work types but keeps them on stages."""
import sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import import_aidlc  # noqa: E402

ENGINE_KEYS = ['skeleton', 'runner', 'review_cap', 'guard_policy', 'learnings',
               'summary_confirmation', 'plan_approval', 'collaborators', 'testStrategy']
WORK_TYPE = ('---\nname: bugfix\n' + ''.join(f'{key}: value\n' for key in ENGINE_KEYS) +
             '---\n\n# Bugfix\n')


class ImportConvert(unittest.TestCase):
    def test_convert_work_type_drops_engine_keys_and_stage_keeps_summary_confirmation(self):
        work_fm, _ = import_aidlc.split_fm(import_aidlc.convert(WORK_TYPE, drop=import_aidlc.WORK_TYPE_DROPPED))
        for key in ENGINE_KEYS:
            self.assertNotIn(f'{key}:', work_fm)
        stage_fm, _ = import_aidlc.split_fm(import_aidlc.convert(WORK_TYPE, 'user-stories'))
        self.assertIn('summary_confirmation: value', stage_fm)


if __name__ == '__main__':
    unittest.main()
