"""Code changed by hand, or by a helper, outside the stages is listed by the next run: pauses, questions, waits, stuck runs, skips."""
import unittest

from engine import state
from documents_support import Project

REQ = ('inception', 'requirements-analysis', 'requirements')
SPEC = ('construction', 'functional-design', 'functional-spec')


class Edits(Project):
    def done_requirements(self):
        self.put('app.py')
        self.start()
        self.reach('requirements-analysis')
        self.write_requirements()
        self.assertEqual(self.cli('done', 'requirements-analysis')[0], 0)

    def listed_changed(self):
        return self.stored_by_path()[self.path_of(REQ)]['changed']

    def test_code_changed_during_a_pause_is_listed_by_the_next_run(self):
        self.done_requirements()
        self.assertEqual(self.cli('pause', '--reason', 'break')[0], 0)
        self.put('app.py', b'x = 2\n')
        self.assertEqual(self.start('bugfix', '--replace')[0], 0)
        self.assertEqual(self.listed_changed(), ['app.py'])

    def test_code_changed_while_a_question_waits_is_listed_by_the_next_run(self):
        self.done_requirements()
        self.assertEqual(self.cli('wait', 'Is this the login page?')[0], 0)
        self.put('app.py', b'x = 2\n')
        self.assertEqual(self.start('bugfix', '--replace')[0], 0)
        self.assertEqual(self.listed_changed(), ['app.py'])

    def test_code_a_helper_writes_while_it_is_waited_for_is_listed_by_the_next_run(self):
        self.done_requirements()
        self.assertEqual(self.cli('wait', '--helper')[0], 0)
        self.put('helper.py')
        self.assertEqual(self.start('bugfix', '--replace')[0], 0)
        self.assertEqual(self.listed_changed(), ['helper.py'])

    def test_code_changed_by_a_stuck_run_mid_stage_is_listed_by_the_next_run(self):
        self.done_requirements()
        self.reach('code-generation')
        self.put('app.py', b'x = 2\n')
        self.assertEqual(self.start('bugfix', '--replace')[0], 0)
        self.assertEqual(self.listed_changed(), ['app.py'])

    def test_code_changed_between_two_chats_is_listed_by_the_next_run(self):
        self.done_requirements()
        self.put('app.py', b'x = 2\n')
        self.assertEqual(self.start('bugfix', '--replace')[0], 0)
        self.assertEqual(self.listed_changed(), ['app.py'])

    def test_code_changed_before_the_last_stage_is_skipped_is_listed_by_the_next_run(self):
        self.done_requirements()
        self.reach('go-live')
        self.put('app.py', b'x = 2\n')
        self.assertEqual(self.cli('skip', 'go-live', '--reason', 'no live target')[0], 0)
        self.assertEqual(self.start('bugfix', '--replace')[0], 0)
        self.assertEqual(self.listed_changed(), ['app.py'])

    def test_a_stage_dropped_halfway_after_it_overwrote_its_design_leaves_the_design_unknown(self):
        self.put('app.py')
        spec = self.doc(SPEC, 'spec one\n')
        self.stamp(spec)
        self.start('enterprise')
        self.reach('functional-design')
        self.doc(SPEC, 'spec two, half written\n')
        self.assertEqual(self.start('enterprise', '--replace')[0], 0)
        self.assertIsNone(self.stored_by_path()[spec]['changed'])


class OldRunFile(Project):
    def test_a_run_file_with_the_removed_fields_still_loads_and_the_check_runs(self):
        self.put('app.py')
        self.start()
        run = self.run_state()
        run['code_seen'] = 'abc'
        run['outside_edit'] = True
        state.save(self.project, run)
        self.assertEqual(self.reach('state-init')['check'], 'ok')


if __name__ == '__main__':
    unittest.main()
