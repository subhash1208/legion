"""documents.check_problems: the state-init gate read as a function over the list a run stored at its start."""
import unittest

from engine import code_version, documents, graph, state
from documents_support import Project, INTENT, SPEC, STAGES

PLAN = graph.plan_for('bugfix', STAGES)
try:
    from engine import documents_gate
except ImportError:  # the check may live in documents, or in the gate module split out of it
    documents_gate = documents
CHECK = getattr(documents, 'check_problems', None) or documents_gate.check_problems


class Gate(Project):
    """The list is made in setUp, before any document changes, the way `solis run start` stores it."""

    def setUp(self):
        super().setUp()
        self.put('app.py')
        self.intent = self.doc(INTENT, 'we want X\n')
        self.spec = self.doc(SPEC, 'spec one\n')
        self.start_list = self.listed()
        self.start_run = {'run_id': 'run-1', 'documents': self.start_list,
                          'code_version': code_version.save(self.project, code_version.files(self.project))}

    def listed(self):
        return documents.outdated(self.project, PLAN, STAGES, code_version.files(self.project))

    def reads(self):
        """A `- read` line for each changed file of the start list, and app.py when the version is unknown."""
        out, seen = [], set()
        for e in self.start_list:
            if e.get('written_again_by'):
                continue
            for p in (e['changed'] or ['app.py']):
                if p not in seen:
                    seen.add(p)
                    out.append(f'- read {p}: I opened it and compared it with the documents')
        return out

    def answer(self, lines, run_line=True):
        path = state.folder(self.project) / 'initialization' / 'state-init' / 'documents-check.md'
        path.parent.mkdir(parents=True, exist_ok=True)
        head = ['run: run-1'] if run_line else []
        path.write_text('\n'.join(head + self.reads() + lines) + '\n', encoding='utf-8')

    def problems(self, run=None):
        return CHECK(self.project, run or self.start_run)

    def mention(self, rel):
        return [p for p in self.problems() if rel in p]

    def test_no_entries_needs_no_check_file(self):
        self.assertEqual(self.problems({'run_id': 'run-1', 'documents': []}), [])

    def test_entries_written_again_by_a_stage_need_no_line(self):
        entries = [dict(e, written_again_by='reverse-engineering') for e in self.start_list]
        self.assertEqual(self.problems({'run_id': 'run-1', 'documents': entries}), [])

    def test_missing_check_file_is_a_problem_that_names_the_file(self):
        problems = self.problems()
        self.assertTrue(any('documents-check.md' in p for p in problems), problems)

    def test_a_missing_run_line_is_a_problem(self):
        self.answer([f'- {self.intent}: asked the user', f'- {self.spec}: still fits'], run_line=False)
        self.assertTrue(self.problems())

    def test_a_run_line_of_another_run_is_a_problem(self):
        self.answer([f'- {self.intent}: asked the user', f'- {self.spec}: still fits'])
        path = state.folder(self.project) / 'initialization' / 'state-init' / 'documents-check.md'
        path.write_text(path.read_text(encoding='utf-8').replace('run-1', 'old-run'), encoding='utf-8')
        self.assertTrue(self.problems())

    def test_the_right_answers_pass_when_the_spec_changed(self):
        self.doc(SPEC, 'spec two\n')
        self.answer([f'- {self.intent}: still fits', f'- {self.spec}: updated'])
        self.assertEqual(self.problems(), [])

    def test_asked_document_the_user_answered_passes_even_when_its_contents_changed(self):
        self.doc(INTENT, 'we want Y\n')
        self.answer([f'- {self.intent}: asked the user', f'- {self.spec}: still fits'])
        self.assertEqual(self.problems(), [])

    def test_still_fits_on_a_changed_asked_document_is_refused(self):
        self.doc(INTENT, 'we want Y\n')
        self.answer([f'- {self.intent}: still fits', f'- {self.spec}: still fits'])
        self.assertTrue(self.mention(self.intent), self.problems())

    def test_still_fits_on_a_changed_describes_document_is_refused(self):
        self.doc(SPEC, 'spec two\n')
        self.answer([f'- {self.intent}: still fits', f'- {self.spec}: still fits'])
        self.assertTrue(self.mention(self.spec), self.problems())

    def test_updated_on_unchanged_contents_is_refused(self):
        self.answer([f'- {self.intent}: asked the user', f'- {self.spec}: updated'])
        self.assertTrue(self.mention(self.spec), self.problems())

    def test_updated_on_an_asked_document_is_refused(self):
        self.doc(INTENT, 'we want Y\n')
        self.answer([f'- {self.intent}: updated', f'- {self.spec}: still fits'])
        self.assertTrue(self.mention(self.intent), self.problems())

    def test_asked_the_user_on_a_changed_describes_document_is_allowed(self):
        self.doc(SPEC, 'spec two\n')
        self.answer([f'- {self.intent}: still fits', f'- {self.spec}: asked the user'])
        self.assertEqual(self.problems(), [])

    def test_a_listed_document_that_is_gone_is_settled_without_a_line(self):
        (self.project / self.spec).unlink()
        self.answer([f'- {self.intent}: still fits'])
        self.assertEqual(self.problems(), [])

    def test_a_listed_document_with_no_line_is_a_problem(self):
        self.answer([f'- {self.intent}: asked the user'])
        self.assertTrue(self.mention(self.spec), self.problems())

    def test_a_path_with_two_different_answers_is_a_problem(self):
        self.answer([f'- {self.intent}: asked the user', f'- {self.intent}: still fits', f'- {self.spec}: still fits'])
        self.assertTrue(self.mention(self.intent), self.problems())

    def test_the_same_answer_twice_is_not_a_conflict(self):
        self.answer([f'- {self.intent}: asked the user', f'- {self.intent}: asked the user', f'- {self.spec}: still fits'])
        self.assertEqual(self.problems(), [])

    def test_every_refusal_names_the_answer_that_gets_past_it(self):
        self.doc(INTENT, 'we want Y\n')
        self.answer([f'- {self.intent}: still fits', f'- {self.spec}: updated'])
        intent_problem = self.mention(self.intent)
        spec_problem = self.mention(self.spec)
        self.assertEqual((len(intent_problem), len(spec_problem)), (1, 1), self.problems())
        self.assertIn('asked the user', intent_problem[0])
        self.assertIn('still fits', spec_problem[0])

    def test_answer_lines_under_an_entry_and_other_lines_are_ignored(self):
        self.doc(INTENT, 'we want Y\n')
        self.answer([f'- {self.intent}: asked the user', '  answer: I want the login fixed, not the page',
                     'Checked.', f'- {self.spec}: still fits'])
        self.assertEqual(self.problems(), [])


if __name__ == '__main__':
    unittest.main()
