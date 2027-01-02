"""The state-init gate's proof of reading, and the one line the user hears after `done state-init`."""
import unittest

from engine import documents
from documents_support import Project, INTENT, SPEC

TELL = 'Tell the user now, in this one line:'
OPEN_EACH = 'Open each one and compare its rules, limits and texts with the documents before you answer.'


class Reading(Project):
    def at_state_init(self):
        self.put('app.py')
        self.intent = self.doc(INTENT, 'we want X\n')
        self.spec = self.doc(SPEC, 'spec one\n')
        self.stamp(self.intent, self.spec)
        self.put('app.py', b'x = 2\n')
        self.assertEqual(self.start()[0], 0)
        self.reach('state-init')

    def test_a_missing_read_line_for_a_changed_file_is_refused_and_names_the_file(self):
        self.at_state_init()
        code, out, err = self.check([f'- {self.intent}: still fits', f'- {self.spec}: still fits'], reads=False)
        self.assertEqual((code, self.stage('state-init')), (1, 'active'), out + err)
        self.assertIn('app.py', out + err)
        self.assertIn(OPEN_EACH, out + err)

    def test_a_read_line_shorter_than_fifteen_characters_is_refused(self):
        self.at_state_init()
        lines = ['- read app.py: ok', f'- {self.intent}: still fits', f'- {self.spec}: still fits']
        code, out, err = self.check(lines, reads=False)
        self.assertEqual(code, 1, out + err)

    def test_a_read_line_for_a_document_is_never_an_answer_for_it(self):
        self.at_state_init()
        lines = ['- read app.py: I opened it and compared it', f'- read {self.spec}: I opened it and compared it',
                 f'- {self.intent}: still fits']
        code, out, err = self.check(lines, reads=False)
        self.assertEqual(code, 1, out + err)
        self.assertIn(self.spec, out + err)

    def test_a_deleted_file_and_a_name_with_spaces_and_colons_pass_with_their_read_lines(self):
        self.put('app.py')
        self.put('my dir/a: b.py')
        self.intent = self.doc(INTENT, 'we want X\n')
        self.spec = self.doc(SPEC, 'spec one\n')
        self.stamp(self.intent, self.spec)
        self.put('app.py', b'x = 2\n')
        (self.project / 'my dir/a: b.py').unlink()
        self.assertEqual(self.start()[0], 0)
        self.reach('state-init')
        code, out, err = self.check([f'- {self.intent}: still fits', f'- {self.spec}: still fits'])
        self.assertEqual((code, self.stage('state-init')), (0, 'done'), out + err)

    def test_more_than_ten_missing_read_lines_name_the_first_ten_and_the_count(self):
        self.put('app.py')
        self.spec = self.doc(SPEC, 'spec one\n')
        self.stamp(self.spec)
        for i in range(12):
            self.put(f'f{i:02d}.py')
        self.start()
        self.reach('state-init')
        code, out, err = self.check([f'- {self.spec}: still fits'], reads=False)
        text = out + err
        self.assertEqual(code, 1, text)
        self.assertIn('12', text)
        self.assertIn('f09.py', text)
        self.assertNotIn('f10.py', text)

    def test_an_unknown_entry_needs_a_read_line_for_an_existing_code_file(self):
        self.put('app.py')
        intent = self.doc(INTENT, 'we want X\n')
        self.start()
        self.reach('state-init')
        self.assertEqual(self.check([f'- {intent}: asked the user'], reads=False)[0], 1)
        self.assertEqual(self.check([f'- {intent}: asked the user'])[0], 0)

    def test_entries_written_again_by_a_stage_ask_nothing(self):
        self.put('app.py')
        arch = self.doc(('inception', 'reverse-engineering', 'architecture'))
        self.stamp(arch)
        self.put('app.py', b'x = 2\n')
        self.start()
        self.reach('state-init')
        self.assertEqual((self.check([], reads=False)[0], self.stage('state-init')), (0, 'done'))


def key_of(rel):
    return '/'.join(rel.split('/')[1:])


class Names(Project):
    """Names that are easy to get wrong, the deleted-file form, and the unknown list's saved version."""

    def stamped_then_changed(self, extra=None):
        self.put('app.py')
        self.intent = self.doc(INTENT, 'we want X\n')
        self.spec = self.doc(SPEC, 'spec one\n')
        self.stamp(self.intent, self.spec)
        self.put('app.py', b'x = 2\n')
        if extra:
            extra()
        self.assertEqual(self.start()[0], 0)
        self.reach('state-init')

    def test_a_file_name_with_a_line_separator_does_not_get_stuck(self):
        def make():
            try:
                self.put('a\u2028b.py')
            except OSError as e:
                self.skipTest(f'the system refuses this name: {e}')
        self.stamped_then_changed(make)
        code, out, err = self.check([f'- {self.intent}: still fits', f'- {self.spec}: still fits'])
        self.assertEqual((code, self.stage('state-init')), (0, 'done'), out + err)

    def test_a_file_name_in_decomposed_form_does_not_get_stuck(self):
        def make():
            try:
                self.put('cafe\u0301.py')
            except OSError as e:
                self.skipTest(f'the system refuses this name: {e}')
        self.stamped_then_changed(make)
        code, out, err = self.check([f'- {self.intent}: still fits', f'- {self.spec}: still fits'])
        self.assertEqual((code, self.stage('state-init')), (0, 'done'), out + err)

    def test_a_refusal_for_a_deleted_file_names_the_deleted_form_and_the_fifteen_characters(self):
        def make():
            (self.project / 'gone.py').unlink()
        self.put('gone.py')
        self.stamped_then_changed(make)
        lines = [ln for ln in self.read_lines() if 'gone.py' not in ln]
        code, out, err = self.check(lines + [f'- {self.intent}: still fits', f'- {self.spec}: still fits'], reads=False)
        text = out + err
        self.assertEqual(code, 1, text)
        self.assertIn('gone.py', text)
        self.assertIn('deleted,', text)
        self.assertIn('15 characters', text)

    def test_for_an_unknown_list_only_a_path_in_the_saved_code_version_counts(self):
        self.put('app.py')
        self.put('README.md', b'# readme\n')
        intent = self.doc(INTENT, 'we want X\n')
        self.start()
        self.reach('state-init')
        long = 'I opened it and compared it with the documents'
        self.assertEqual(self.check([f'- {intent}: asked the user', f'- read README.md: {long}'], reads=False)[0], 1)
        self.assertEqual(self.check([f'- {intent}: asked the user', f'- read {intent}: {long}'], reads=False)[0], 1)
        self.assertEqual(self.check([f'- {intent}: asked the user', f'- read app.py: {long}'], reads=False)[0], 0)


class Asked(Project):
    """An asked document the user overruled at state-init: closed without a stamp, and stamped by requirements-analysis."""

    def at_state_init(self):
        self.put('app.py')
        self.intent = self.doc(INTENT, 'we want X\n')
        self.spec = self.doc(SPEC, 'spec one\n')
        self.stamp(self.intent, self.spec)
        self.put('app.py', b'x = 2\n')
        self.assertEqual(self.start()[0], 0)
        self.reach('state-init')
        return self.check([f'- {self.intent}: asked the user', f'- {self.spec}: still fits'])

    def test_asked_the_user_at_state_init_closes_the_entry_without_a_stamp(self):
        code, out, err = self.at_state_init()
        self.assertEqual(code, 0, out + err)
        self.assertNotIn(self.intent, [d['path'] for d in self.stored() or []])
        self.assertTrue(documents.stamps(self.project)[key_of(self.intent)]['owner'].startswith('old-run'))

    def test_a_run_dropped_before_requirements_analysis_lists_the_asked_document_again(self):
        self.at_state_init()
        self.assertEqual(self.start('bugfix', '--replace')[0], 0)
        self.assertIn(self.intent, self.stored_by_path())

    def test_a_complete_run_stamps_the_asked_document_at_requirements_analysis(self):
        self.at_state_init()
        self.reach('requirements-analysis')
        self.write_requirements()
        self.assertEqual(self.cli('done', 'requirements-analysis')[0], 0)
        self.assertIn(key_of(self.intent), documents.stamps(self.project))

    def test_done_state_init_prints_nothing_when_every_listed_document_is_gone(self):
        self.put('app.py')
        self.intent = self.doc(INTENT, 'we want X\n')
        self.spec = self.doc(SPEC, 'spec one\n')
        self.stamp(self.intent, self.spec)
        self.put('app.py', b'x = 2\n')
        self.assertEqual(self.start()[0], 0)
        self.reach('state-init')
        (self.project / self.intent).unlink()
        (self.project / self.spec).unlink()
        code, out, err = self.check([])
        self.assertEqual(code, 0, out + err)
        self.assertNotIn(TELL, out)


class Tell(Project):
    def at_state_init(self, intent_answer, spec_answer, spec_changed=False):
        self.put('app.py')
        self.intent = self.doc(INTENT, 'we want X\n')
        self.spec = self.doc(SPEC, 'spec one\n')
        self.stamp(self.intent, self.spec)
        self.put('app.py', b'x = 2\n')
        self.assertEqual(self.start()[0], 0)
        self.reach('state-init')
        if spec_changed:
            self.doc(SPEC, 'spec two\n')
        return self.check([f'- {self.intent}: {intent_answer}', f'- {self.spec}: {spec_answer}'])

    def test_done_state_init_says_the_notes_still_fit(self):
        code, out, err = self.at_state_init('still fits', 'still fits')
        self.assertEqual(code, 0, out + err)
        self.assertIn(f'{TELL} "The code changed since I last wrote about it; my notes still fit."', out)

    def test_done_state_init_says_how_many_notes_were_updated(self):
        code, out, err = self.at_state_init('still fits', 'updated', spec_changed=True)
        self.assertEqual(code, 0, out + err)
        self.assertIn(f'{TELL} "The code changed since I last wrote about it, so I updated 1 of my notes; the rest still fit."', out)

    def test_done_state_init_says_the_older_notes_were_checked_when_none_has_a_stamp(self):
        self.put('app.py')
        self.intent = self.doc(INTENT, 'we want X\n')
        self.spec = self.doc(SPEC, 'spec one\n')
        self.start()
        self.reach('state-init')
        code, out, err = self.check([f'- {self.intent}: still fits', f'- {self.spec}: still fits'])
        self.assertEqual(code, 0, out + err)
        self.assertIn(f'{TELL} "I checked my older notes against the code."', out)

    def test_done_state_init_prints_no_tell_line_when_the_user_was_asked(self):
        code, out, err = self.at_state_init('asked the user', 'still fits')
        self.assertEqual(code, 0, out + err)
        self.assertNotIn(TELL, out)

    def test_done_state_init_prints_no_tell_line_when_there_was_nothing_to_settle(self):
        self.put('app.py')
        self.start()
        self.reach('state-init')
        code, out, err = self.check([])
        self.assertEqual(code, 0, out + err)
        self.assertNotIn(TELL, out)


if __name__ == '__main__':
    unittest.main()
