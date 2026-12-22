"""The chat question and the question box show a command the same way: unprintables escaped, a fence Claude cannot close, a cut note."""
import unittest
from transcript_support import TARGET  # noqa: F401  (puts hooks/ and the plugin root on sys.path)

import _askbox
import _chat_yes


class Printable(unittest.TestCase):
    def test_right_to_left_and_zero_width_characters_are_written_as_escapes(self):
        self.assertEqual(_chat_yes.printable('rm\u202e x\u200b'), 'rm\\u202e x\\u200b')

    def test_newline_and_tab_stay(self):
        self.assertEqual(_chat_yes.printable('a\tb\nc'), 'a\tb\nc')

    def test_astral_unprintable_characters_are_escaped_with_eight_digits(self):
        self.assertEqual(_chat_yes.printable('\U000E0001'), '\\U000e0001')  # a language tag: a format character

    def test_printable_astral_characters_stay(self):
        self.assertEqual(_chat_yes.printable('\U0001F600'), '\U0001F600')

    def test_nineteen_spaces_stay_and_twenty_become_a_count(self):
        self.assertEqual(_chat_yes.printable(' ' * 19), ' ' * 19)
        self.assertEqual(_chat_yes.printable(' ' * 20), '[20 spaces]')

    def test_four_tabs_stay_and_five_become_a_count(self):
        self.assertEqual(_chat_yes.printable('\t' * 4), '\t' * 4)
        self.assertEqual(_chat_yes.printable('\t' * 5), '[5 tabs]')

    def test_repeated_nineteen_spaces_and_a_tab_become_one_mixed_count(self):
        self.assertEqual(_chat_yes.printable((' ' * 19 + '\t') * 2), '[40 spaces and tabs]')

    def test_exactly_twenty_mixed_whitespace_is_replaced_and_nineteen_stays(self):
        self.assertEqual(_chat_yes.printable(' ' * 10 + '\t' * 10), '[20 spaces and tabs]')
        self.assertEqual(_chat_yes.printable(' ' * 10 + '\t' * 9), ' ' * 10 + '\t' * 9)

    def test_spaces_only_and_tabs_only_keep_their_own_notes(self):
        self.assertEqual(_chat_yes.printable(' ' * 25), '[25 spaces]')
        self.assertEqual(_chat_yes.printable('\t' * 7), '[7 tabs]')

    def test_blank_looking_characters_are_escaped(self):
        for code in (0x115F, 0x1160, 0x3164, 0xFFA0, 0x2800):
            with self.subTest(code=hex(code)):
                self.assertEqual(_chat_yes.printable(chr(code)), f'\\u{code:04x}')


class Question(unittest.TestCase):
    def test_shell_question_has_the_fence_and_the_reply_line(self):
        self.assertEqual(_chat_yes.question('abcd', 'why', 'Bash', 'ls'),
                         'Legion check abcd: why. The command:\n```\nls\n```\nReply yes abcd to run it once, or no to skip it.')

    def test_file_or_mcp_call_says_call(self):
        for tool in ('Write', 'mcp__x__y'):
            with self.subTest(tool=tool):
                self.assertIn('. The call:\n```\n', _chat_yes.question('abcd', 'why', tool, 'a.md'))

    def test_fence_is_longer_than_any_backtick_run_in_the_command(self):
        self.assertIn('\n````\necho ```x\n````\n', _chat_yes.question('abcd', 'r', 'Bash', 'echo ```x'))
        self.assertIn('\n`````\necho ````\n`````\n', _chat_yes.question('abcd', 'r', 'Bash', 'echo ````'))

    def test_newline_is_kept_in_the_shown_command(self):
        self.assertIn('\n```\n# note\nrm -rf build\n```\n', _chat_yes.question('abcd', 'r', 'Bash', '# note\nrm -rf build'))

    def test_cut_note_gives_the_first_1500_and_the_total(self):
        target = 'x' * 1600
        text = _chat_yes.question('abcd', 'r', 'Bash', target)
        self.assertIn('\n(This is the first 1500 of 1600 characters. The rest is not shown.)\n', text)
        self.assertEqual(text.count('x'), 1500)

    def test_cut_note_counts_the_escaped_characters_it_shows(self):
        target = '\u202e' + 'x' * 1499 + 'y'  # escaping makes the first character six long
        text = _chat_yes.question('abcd', 'r', 'Bash', target)
        escaped = _chat_yes.printable(target)
        self.assertIn(f'of {len(escaped)} characters', text)

    def test_cut_note_number_agrees_with_the_shown_text_after_escapes(self):
        target = '\u2800' * 800  # each escapes to six characters: 4800 shown in total
        lines = _chat_yes.question('abcd', 'r', 'Bash', target).split('\n')
        self.assertEqual(len(lines[2]), 1500)
        self.assertIn('(This is the first 1500 of 4800 characters. The rest is not shown.)', lines)

    def test_cut_note_agrees_with_the_shown_text_after_mixed_whitespace_counts(self):
        target = (' ' * 19 + '\t') * 100 + 'x' * 1600  # the mixed run becomes one count, so the total is not the raw length
        lines = _chat_yes.question('abcd', 'r', 'Bash', target).split('\n')
        self.assertEqual(len(lines[2]), 1500)
        self.assertIn(f'(This is the first 1500 of {len(_chat_yes.printable(target))} characters. The rest is not shown.)', lines)

    def test_no_cut_note_at_exactly_1500_characters(self):
        self.assertNotIn('rest is not shown', _chat_yes.question('abcd', 'r', 'Bash', 'x' * 1500))


class BoxText(unittest.TestCase):
    def test_short_command_is_shown_whole(self):
        self.assertEqual(_askbox.box_text('ls \u200b'), 'ls \\u200b')

    def test_long_command_gets_the_box_cut_note(self):
        self.assertEqual(_askbox.box_text('x' * 350), 'x' * 300 + ' (first 300 of 350 characters; the rest is not shown)')

    def test_question_box_carries_the_cut_note(self):
        record = {'id': 'abcd', 'tool': 'Bash', 'target': 'git log ' + 'x' * 400, 'reason': 'why', 'stage': 0}
        question = _askbox.ask_box(record)['questions'][0]['question']
        self.assertTrue(question.endswith('(first 300 of 408 characters; the rest is not shown)'), question)


if __name__ == '__main__':
    unittest.main()
