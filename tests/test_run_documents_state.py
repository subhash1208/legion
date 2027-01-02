"""`solis run` when documents cannot be checked, when the run file is damaged, and when the run is started or stopped part way."""
import unittest
from pathlib import Path
from unittest import mock

from engine import code_version, documents, state
from documents_support import Project, INTENT, warnings


class Damaged(Project):
    """A run file whose documents value is damaged reads as unknown, never as a traceback."""

    def test_a_damaged_documents_value_loads_as_none(self):
        self.put('app.py')
        self.start()
        for value in ['yes', [1, 2], [{'path': 'x.md'}], {'path': 'x.md'}]:
            with self.subTest(value=value):
                run = self.run_state()
                run['documents'] = value
                state.save(self.project, run)
                self.assertIsNone(state.load(self.project)['documents'])

    def test_a_damaged_changed_value_ends_in_unknown_and_next_does_not_fail(self):
        self.put('app.py')
        intent = self.doc(INTENT, 'we want X\n')
        self.stamp(intent)
        self.put('app.py', b'x = 2\n')
        self.start()
        run = self.run_state()
        for d in run['documents']:
            d['changed'] = 5
        state.save(self.project, run)
        code, _, err = self.cli('next', '--json')
        self.assertEqual((code, 'Traceback' in err), (0, False), err)
        docs = state.load(self.project)['documents']
        self.assertTrue(docs is None or all(d['changed'] is None for d in docs), docs)

    def test_next_with_a_damaged_documents_value_does_not_fail(self):
        self.put('app.py')
        self.start()
        run = self.run_state()
        run['documents'] = 'yes'
        state.save(self.project, run)
        self.assertEqual(self.reach('state-init')['check'], 'failed')


class Warnings(Project):
    """One warning line each for an unreadable code file and for too many code files."""

    def test_an_unreadable_code_file_prints_one_warning_line_and_the_start_goes_on(self):
        self.put('app.py')
        self.put('bad.py')
        real = open

        def refuse(file, *args, **kw):
            if Path(str(file)).name == 'bad.py':
                raise OSError('locked')
            return real(file, *args, **kw)

        with mock.patch('builtins.open', refuse), mock.patch('io.open', refuse):
            code, _, err = self.start()
        lines = warnings(err)
        self.assertEqual((code, len(lines)), (0, 1), err)
        self.assertIn('bad.py', lines[0])

    def test_too_many_code_files_prints_one_line_and_the_start_goes_on(self):
        self.put('app.py')
        for i in range(3):
            self.put(f'more{i}.py')
        with mock.patch.object(code_version, 'MAX_FILES', 2):
            code, _, err = self.start()
        lines = warnings(err)
        self.assertEqual((code, len(lines)), (0, 1), err)
        self.assertIn('too many code files to compare', lines[0])


class Unknown(Project):
    """Documents the run cannot check read as unknown, never as current."""

    def test_a_check_that_fails_at_start_leaves_every_document_unknown_and_the_run_goes_on(self):
        for target, exc in [('engine.code_version.files', RuntimeError('odd')), ('engine.documents.outdated', OSError('disk')),
                            ('engine.documents.outdated', ValueError('bad'))]:
            with self.subTest(target=target, error=type(exc).__name__):
                self.fresh()
                self.stale_pair()
                with mock.patch(target, side_effect=exc):
                    code, _, err = self.start()
                self.assertEqual((code, len(warnings(err)), self.stored()), (0, 1, None))
                info = self.reach('state-init')
                self.assertEqual((info['outdated_documents'], info['check']), ([], 'failed'))
                self.assertEqual(self.cli('done', 'state-init')[0], 0)

    def test_unknown_documents_read_as_null_changed_since_for_their_readers(self):
        self.stale_pair()
        with mock.patch('engine.code_version.files', side_effect=RuntimeError('odd')):
            self.start()
        info = self.reach('requirements-analysis')
        entry = next(c for c in info['consumes'] if c['artifact'] == 'intent-statement')
        self.assertIn('changed_since', entry)
        self.assertIsNone(entry['changed_since'])

    def test_a_run_file_without_the_field_counts_as_unknown(self):
        self.stale_pair()
        self.start()
        run = self.run_state()
        run.pop('documents', None)
        state.save(self.project, run)
        self.assertEqual(self.reach('state-init')['check'], 'failed')
        info = self.reach('requirements-analysis')
        self.assertIsNone(next(c for c in info['consumes'] if c['artifact'] == 'intent-statement')['changed_since'])

    def test_a_project_over_the_file_cap_is_unknown(self):
        self.stale_pair()
        self.put('more.py')
        with mock.patch.object(code_version, 'MAX_FILES', 1):
            self.assertEqual(self.start()[0], 0)
        self.assertIsNone(self.stored())

    def test_documents_but_no_code_files_is_unknown_and_no_documents_and_no_code_is_empty(self):
        self.doc(INTENT)
        self.assertEqual(self.start()[0], 0)
        self.assertIsNone(self.stored())
        self.assertIsNone(self.run_state().get('code_version'))
        self.assertEqual(self.reach('state-init')['check'], 'failed')
        self.assertEqual(self.cli('done', 'state-init')[0], 0)
        self.fresh()
        self.assertEqual(self.start()[0], 0)
        self.assertEqual(self.stored(), [])

    def test_a_run_with_unknown_documents_still_finishes_its_stages(self):
        self.put('app.py')
        with mock.patch('engine.code_version.files', side_effect=RuntimeError('odd')):
            self.start()
        self.reach('requirements-analysis')
        self.write_requirements()
        self.assertEqual(self.cli('done', 'requirements-analysis')[0], 0)
        self.finish()
        self.cli('next')
        self.assertEqual(self.run_state()['status'], 'done')


class Order(Project):
    """Start saves the run first with unknown documents, then the list."""

    def test_start_saves_the_run_before_it_works_the_list_out(self):
        self.put('app.py')
        self.doc(INTENT)
        seen = []

        def look(project, plan, stages, now):
            run = state.load(self.project)
            seen.append(None if run is None else run.get('documents', 'missing'))
            return []
        with mock.patch('engine.documents.outdated', side_effect=look):
            self.assertEqual(self.start()[0], 0)
        self.assertEqual(seen, [None])
        self.assertEqual(self.stored(), [])

    def test_an_interrupt_while_the_list_is_worked_out_leaves_the_run_treating_everything_as_unknown(self):
        self.put('app.py')
        self.doc(INTENT)
        with mock.patch('engine.documents.outdated', side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.start()
        self.assertIsNotNone(self.run_state())
        self.assertIsNone(self.run_state()['documents'])


class Failures(Project):
    """A failure while stamping or finishing is one warning and the command goes on."""

    def test_a_failure_in_stamping_done_never_stops_done(self):
        self.put('app.py')
        self.start()
        self.reach('requirements-analysis')
        self.write_requirements()
        self.block_stamps()
        code, out, err = self.cli('done', 'requirements-analysis')
        self.assertEqual((code, self.stage('requirements-analysis'), len(warnings(err))), (0, 'done', 1), out + err)

    def test_a_failure_in_finishing_the_run_never_stops_done(self):
        self.put('app.py')
        self.start()
        self.reach('requirements-analysis')
        self.write_requirements()
        self.assertEqual(self.cli('done', 'requirements-analysis')[0], 0)
        self.block_stamps()
        self.finish_before_last()
        code, out, err = self.cli('done', 'code-generation')
        self.assertEqual((code, self.stage('code-generation'), len(warnings(err)) >= 1), (0, 'done', True), out + err)

    def finish_before_last(self):
        names = [s['slug'] for s in self.run_state()['stages']]
        after = names[names.index('code-generation') + 1:]
        self.edit_stages(lambda s: s.update(status='done') if s['slug'] in after else None)
        self.reach('code-generation')
        self.complete('code-generation')

    def test_records_are_never_stamped_by_done(self):
        self.put('app.py')
        self.start()
        self.reach('requirements-analysis')
        self.write_requirements()
        self.assertEqual(self.cli('done', 'requirements-analysis')[0], 0)
        stamped = documents.stamps(self.project)
        self.assertFalse(any(k.endswith('requirements-analysis-questions.md') for k in stamped), stamped)
        self.assertIn('inception/requirements-analysis/requirements.md', stamped)


if __name__ == '__main__':
    unittest.main()
