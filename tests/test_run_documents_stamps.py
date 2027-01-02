"""`solis run` stamps: which stamps are final or provisional, what a run leaves alone, and what two runs in a row list."""
import unittest

from engine import documents
from documents_support import Project, ARCH, REQ, INTENT

BUILD = ('construction', 'build-and-test')
CODE_GEN = ('construction', 'code-generation')
BUILD_OPT = BUILD + ('integration-test-instructions',)
TEST_TEXT = ('## Framework setup\n\npytest\n\n## How to run the tests\n\npython -m unittest\n\n'
             '## Expected coverage targets\n\nnone\n\n## Mocking guidance\n\nnone\n\n## Test data\n\nnone\n')


def key_of(path):
    return '/'.join(path.split('/')[1:])


class Stamps(Project):
    def stamp_of(self, path):
        return documents.stamps(self.project)[key_of(path)]

    def test_reverse_engineering_done_stamps_its_documents_final(self):
        self.put('app.py')
        self.start()
        self.reach('reverse-engineering')
        self.complete('reverse-engineering')
        self.assertEqual(self.cli('done', 'reverse-engineering')[0], 0)
        self.assertFalse(self.stamp_of(self.path_of(ARCH)).get('open'))

    def test_requirements_done_stamps_open_until_the_run_finishes(self):
        self.put('app.py')
        self.start()
        self.reach('requirements-analysis')
        self.write_requirements()
        self.assertEqual(self.cli('done', 'requirements-analysis')[0], 0)
        self.assertTrue(self.stamp_of(self.path_of(REQ)).get('open'))
        self.finish()
        self.assertFalse(self.stamp_of(self.path_of(REQ)).get('open'))

    def test_optional_output_not_rewritten_by_its_stage_keeps_its_old_stamp(self):
        self.put('app.py', b'x = 1\n')
        opt = self.doc(BUILD_OPT, '# Integration\n\n' + TEST_TEXT)
        self.stamp(opt)
        old = self.stamp_of(opt)['version']
        self.put('app.py', b'x = 2\n')
        self.start()
        self.reach('build-and-test')
        self.complete('build-and-test')
        self.doc(BUILD + ('build-and-test-summary',), '# Summary\n\n## Target Verification Matrix\n\nok\n')
        self.doc(BUILD + ('build-test-results',), '# Results\n\n## Loop-Back Log\n\nnone\n')
        self.doc(CODE_GEN + ('unit-test-instructions',), TEST_TEXT)
        self.assertEqual(self.cli('done', 'build-and-test')[0], 0)
        got = self.stamp_of(opt)
        self.assertEqual((got['version'], bool(got.get('open'))), (old, False))

    def test_asked_document_a_stage_reads_and_that_changed_is_not_closed_by_the_stage_done(self):
        self.put('app.py')
        intent = self.doc(INTENT)
        self.start()
        self.reach('requirements-analysis')
        self.doc(INTENT, 'we want Y\n')
        self.write_requirements()
        self.assertEqual(self.cli('done', 'requirements-analysis')[0], 0)
        self.assertIn(intent, self.stored_by_path())

    def test_two_finished_runs_list_the_first_runs_requirements_once_then_a_third_lists_nothing(self):
        self.put('app.py')
        self.start()
        self.reach('requirements-analysis')
        self.write_requirements()
        self.assertEqual(self.cli('done', 'requirements-analysis')[0], 0)
        self.finish(build=lambda: self.put('feature.py'))
        self.assertEqual(self.start('bugfix', '--replace')[0], 0)
        req = self.path_of(REQ)
        self.assertEqual(self.stored_by_path()[req]['changed'], ['feature.py'])
        self.reach('state-init')
        self.assertEqual(self.check([f'- {d["path"]}: asked the user' for d in self.stored()])[0], 0)
        self.reach('requirements-analysis')
        self.write_requirements()
        self.assertEqual(self.cli('done', 'requirements-analysis')[0], 0)
        self.finish()
        self.assertEqual(self.start('bugfix', '--replace')[0], 0)
        self.assertEqual(self.stored(), [])

    def test_reopening_state_init_deletes_its_check_file_and_lists_later_documents_as_unknown(self):
        self.put('app.py')
        self.start()
        self.reach('state-init')
        self.assertEqual(self.check([])[0], 0)
        self.reach('requirements-analysis')
        self.write_requirements()
        self.assertEqual(self.cli('done', 'requirements-analysis')[0], 0)
        self.assertEqual(self.cli('reopen', 'state-init', '--reason', 'missing case')[0], 0)
        self.assertFalse(self.gate_path().exists())
        req = self.stored_by_path()[self.path_of(REQ)]
        self.assertEqual((req['changed'], req['written_again_by']), (None, 'requirements-analysis'))


if __name__ == '__main__':
    unittest.main()
