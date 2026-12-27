"""C3: the session start renames an old project folder once, says so, and tells Claude which folder name to read. Temp folders only."""
import json, unittest

import test_session_rules as rules  # borrowed by name only: importing the class here would run its tests again

TELL = 'Tell the user once, in plain words: '
OLD_LINE = 'This project still uses the old folder name for now'


class SessionFolder(unittest.TestCase):
    run_hook, context_for = rules.SessionRulesTest.run_hook, rules.SessionRulesTest.context_for

    def setUp(self):
        rules.SessionRulesTest.setUp(self)
        self.project = self.solis / 'project'
        self.legion = self.project / '.legion'
        (self.legion / 'memory').mkdir(parents=True)

    def test_old_folder_is_renamed_and_the_user_is_told_once(self):
        ctx = self.context_for('{"source": "startup"}')
        self.assertIn(TELL + "Renamed this project's .legion folder to .solis", ctx)
        self.assertTrue((self.project / '.solis' / 'memory').is_dir())
        self.assertFalse(self.legion.exists())
        self.assertNotIn(OLD_LINE, ctx)

    def test_folder_that_cannot_move_keeps_the_old_paths_line(self):
        (self.legion / 'state.yaml').write_text('status: running\n', encoding='utf-8')
        ctx = self.context_for('{"source": "startup"}')
        self.assertIn(OLD_LINE, ctx)
        self.assertTrue(self.legion.is_dir())
        self.assertNotIn('Renamed this project', ctx)

    def test_compact_never_renames_the_folder(self):
        ctx = self.context_for(json.dumps({'source': 'compact'}))
        self.assertTrue(self.legion.is_dir())
        self.assertNotIn('Renamed this project', ctx)


if __name__ == '__main__':
    unittest.main()
