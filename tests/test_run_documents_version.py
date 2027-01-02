"""One code version per run: start keeps its id in the run, every stamp of the run uses it, and a null or missing id stamps nothing."""
import unittest

from engine import code_version, documents, state
from documents_support import Project, REQ, ARCH, SPEC


class OneVersion(Project):
    def listed(self, path):
        return self.stored_by_path()[path]['changed']

    def test_code_edited_while_state_init_waits_for_an_answer_is_listed_by_the_next_run(self):
        self.put('app.py')
        req = self.doc(REQ, '# Requirements\n\nR1: login works.\n')
        self.stamp(req)
        self.start()
        self.reach('state-init')
        self.assertEqual(self.cli('wait', 'Which page?')[0], 0)
        self.put('app.py', b'x = 2\n')
        self.assertEqual(self.start('bugfix', '--replace')[0], 0)
        self.assertEqual(self.listed(req), ['app.py'])

    def test_code_added_between_a_written_scan_and_its_done_is_listed_by_the_next_run(self):
        self.put('app.py')
        self.start()
        self.reach('reverse-engineering')
        self.complete('reverse-engineering')
        self.put('feature.py')
        self.assertEqual(self.cli('done', 'reverse-engineering')[0], 0)
        self.assertEqual(self.start('bugfix', '--replace')[0], 0)
        self.assertEqual(self.listed(self.path_of(ARCH)), ['feature.py'])

    def test_a_document_code_generation_brings_up_to_date_before_it_builds_is_listed_next_time(self):
        self.put('app.py')
        spec = self.doc(SPEC, 'spec one\n')
        self.start()
        self.reach('code-generation')
        self.doc(SPEC, 'spec brought up to date\n')
        self.put('feature.py')
        self.complete('code-generation')
        self.assertEqual(self.cli('done', 'code-generation')[0], 0)
        self.assertEqual(self.start('bugfix', '--replace')[0], 0)
        self.assertEqual(self.listed(spec), ['feature.py'])

    def test_a_project_that_starts_with_no_code_lists_its_requirements_after_the_build(self):
        self.start()
        self.reach('requirements-analysis')
        self.write_requirements()
        self.assertEqual(self.cli('done', 'requirements-analysis')[0], 0)
        self.finish(build=lambda: self.put('feature.py'))
        self.assertEqual(self.start('bugfix', '--replace')[0], 0)
        self.assertEqual(self.listed(self.path_of(REQ)), ['feature.py'])

    def test_a_run_with_a_null_or_missing_version_stamps_nothing(self):
        for missing in (True, False):
            with self.subTest(missing=missing):
                self.fresh()
                self.put('app.py')
                self.start()
                self.reach('requirements-analysis')
                self.write_requirements()
                run = self.run_state()
                if missing:
                    run.pop('code_version', None)
                else:
                    run['code_version'] = None
                state.save(self.project, run)
                self.assertEqual(self.cli('done', 'requirements-analysis')[0], 0)
                self.assertEqual(documents.stamps(self.project), {})

    def test_the_run_version_survives_a_replaced_run(self):
        self.put('app.py')
        self.start()
        vid = self.run_state()['code_version']
        self.reach('requirements-analysis')
        self.write_requirements()
        self.assertEqual(self.cli('done', 'requirements-analysis')[0], 0)
        self.put('feature.py')
        self.assertEqual(self.start('bugfix', '--replace')[0], 0)
        self.assertIsNotNone(code_version.load(self.project, vid))
        self.assertEqual(self.listed(self.path_of(REQ)), ['feature.py'])


if __name__ == '__main__':
    unittest.main()
