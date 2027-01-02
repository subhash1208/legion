"""The state-init step with documents: the gate's answers, the settled entries and the stamps that `done state-init` writes."""
import sys, unittest
from unittest import mock

from engine import code_version, documents
from documents_support import Project, INTENT, SPEC, REQ, warnings


class Gate(Project):
    def at_state_init(self, intent_changed=False, spec_changed=False):
        intent, spec = self.stale_pair()
        self.assertEqual(self.start()[0], 0)
        self.reach('state-init')
        if intent_changed:
            self.doc(INTENT, 'we want Y\n')
        if spec_changed:
            self.doc(SPEC, 'spec two\n')
        return intent, spec

    def test_state_init_check_accepts_the_answers_that_fit(self):
        cases = [(False, True, 'still fits', 'updated'), (False, False, 'still fits', 'asked the user'),
                 (False, False, 'asked the user', 'still fits'), (True, False, 'asked the user', 'still fits'),
                 (True, True, 'asked the user', 'updated')]
        for ic, fc, ia, fa in cases:
            with self.subTest(intent=ia, spec=fa, changed=(ic, fc)):
                self.fresh()
                i, f = self.at_state_init(ic, fc)
                code, out, _ = self.check([f'- {i}: {ia}', f'- {f}: {fa}', '- other/notes.md: updated', 'Checked.'])
                self.assertEqual((code, self.stage('state-init')), (0, 'done'), out)

    def test_state_init_check_refuses_the_answers_that_do_not_fit(self):
        cases = [(False, True, 'still fits', 'still fits'), (False, False, 'still fits', 'updated'),
                 (True, False, 'still fits', 'asked the user'), (False, False, 'updated', 'asked the user'),
                 (True, True, 'updated', 'updated')]
        for ic, fc, ia, fa in cases:
            with self.subTest(intent=ia, spec=fa, changed=(ic, fc)):
                self.fresh()
                i, f = self.at_state_init(ic, fc)
                code, out, _ = self.check([f'- {i}: {ia}', f'- {f}: {fa}'])
                self.assertEqual((code, 'not done yet' in out, self.stage('state-init')), (1, True, 'active'), out)

    def test_state_init_check_refuses_a_missing_file_a_missing_line_and_conflicts(self):
        i, f = self.at_state_init(False, True)
        cases = {'no file': None, 'missing line': [f'- {f}: updated'],
                 'two answers': [f'- {i}: still fits', f'- {i}: asked the user', f'- {f}: updated']}
        for name, lines in cases.items():
            with self.subTest(case=name):
                code, out, _ = self.check(lines)
                self.assertEqual((code, 'documents-check.md' in out), (1, True), out)

    def test_state_init_check_without_the_run_line_is_refused(self):
        i, f = self.at_state_init(False, True)
        code, out, _ = self.check([f'- {i}: still fits', f'- {f}: updated'], run_line=False)
        self.assertEqual((code, self.stage('state-init')), (1, 'active'), out)

    def test_state_init_check_from_an_older_run_is_refused(self):
        i, f = self.at_state_init(False, True)
        gate = self.gate_path()
        gate.parent.mkdir(parents=True, exist_ok=True)
        gate.write_text(f'run: old-run\n- {i}: still fits\n- {f}: updated\n', encoding='utf-8')
        self.assertEqual(self.cli('done', 'state-init')[0], 1)

    def test_a_check_file_that_is_not_utf8_is_refused_and_the_message_says_to_write_it_as_utf8(self):
        self.at_state_init(False, True)
        self.gate_path().parent.mkdir(parents=True, exist_ok=True)
        self.gate_path().write_bytes(b'run: x\n\xff\xfe\n')
        code, out, err = self.cli('done', 'state-init')
        self.assertEqual(code, 1, out + err)
        self.assertIn('plain UTF-8', out + err)

    def test_start_removes_an_old_documents_check_file(self):
        self.gate_path().parent.mkdir(parents=True, exist_ok=True)
        self.gate_path().write_text('run: old-run\n', encoding='utf-8')
        self.assertEqual(self.start()[0], 0)
        self.assertFalse(self.gate_path().exists())

    def test_a_vanished_document_is_settled_and_needs_no_line(self):
        i, f = self.at_state_init(False, False)
        (self.project / f).unlink()
        code, out, _ = self.check([f'- {i}: still fits'])
        self.assertEqual((code, self.stage('state-init')), (0, 'done'), out)

    def test_a_requirement_the_user_edited_can_be_answered_asked_the_user_without_getting_stuck(self):
        self.put('app.py')
        self.stamp(self.doc(REQ))
        self.put('app.py', b'x = 2\n')
        self.start()
        self.reach('state-init')
        self.doc(REQ, '# Requirements\n\nuser edit\n')
        code, out, _ = self.check([f'- {self.path_of(REQ)}: asked the user'])
        self.assertEqual((code, self.stage('state-init')), (0, 'done'), out)

    def test_state_init_done_stamps_and_closes_the_settled_entries(self):
        i, f = self.at_state_init(False, True)
        self.assertEqual(self.check([f'- {i}: still fits', f'- {f}: updated'])[0], 0)
        stamps = documents.stamps(self.project)
        version = code_version.save(self.project, code_version.files(self.project))
        self.assertEqual((stamps[self.key(f)]['version'], stamps[self.key(i)]['version']), (version, version))
        self.assertEqual(self.stored(), [])

    def test_state_init_done_leaves_entries_written_again_by_a_stage_in_the_list(self):
        self.put('app.py')
        self.stamp(self.doc(('inception', 'reverse-engineering', 'architecture')))
        self.put('app.py', b'x = 2\n')
        self.start()
        self.reach('state-init')
        self.assertEqual(self.cli('done', 'state-init')[0], 0)
        self.assertEqual([d['path'] for d in self.stored()], [self.path_of(('inception', 'reverse-engineering', 'architecture'))])

    def test_a_still_fits_answer_is_settled_and_the_code_changed_after_it_shows_in_the_next_run(self):
        i, f = self.at_state_init(False, True)
        self.assertEqual(self.check([f'- {i}: still fits', f'- {f}: updated'])[0], 0)
        self.finish(build=lambda: self.put('later.py'))
        self.assertEqual(self.start('bugfix', '--replace')[0], 0)
        self.assertEqual(self.stored_by_path()[i]['changed'], ['later.py'])

    def test_a_state_init_check_that_raises_goes_on_with_unknown_documents_and_writes_no_stamp(self):
        i, f = self.at_state_init(False, True)
        before = documents.stamps(self.project)
        failing = RuntimeError('odd')
        patchers = [mock.patch(target, side_effect=failing) for target in
                    ('engine.documents_gate.check_problems', 'engine.documents.check_problems')
                    if self.has(target)]
        self.assertTrue(patchers)
        for p in patchers:
            p.start()
        self.addCleanup(lambda: [p.stop() for p in patchers])
        code, out, err = self.cli('done', 'state-init')
        self.assertEqual((code, self.stage('state-init'), len(warnings(err))), (0, 'done', 1), out + err)
        self.assertIsNone(self.stored())
        self.assertEqual(documents.stamps(self.project), before)

    def has(self, target):
        module, attr = target.rsplit('.', 1)
        try:
            __import__(module)
            return hasattr(sys.modules[module], attr)
        except ImportError:
            return False

    def key(self, rel):
        return '/'.join(rel.split('/')[1:])


if __name__ == '__main__':
    unittest.main()
