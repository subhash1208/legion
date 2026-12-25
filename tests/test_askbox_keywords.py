"""A4 and the single-& split: shell keywords are not programs, and a saved rule covers only the programs it names."""
import sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'hooks'))
sys.path.insert(0, str(ROOT))
import _askbox  # noqa: E402

OLD_RULES = ['do *', 'then *', 'else *', 'elif *', 'if *', 'while *', 'until *', '! *', '{ *', 'for c *', 'for *', 'done *',
             'fi *', 'esac *', '} *']


def approves(command, patterns):
    store = {'projects': {}, 'all': {'patterns': patterns}, 'sessions': {}}
    return _askbox.approved(store, 'p', 's', 'Bash', command)


class Ampersand(unittest.TestCase):
    def test_a_single_ampersand_splits(self):
        for command in ('echo a & rm x', 'echo a&rm x', 'echo a &rm x', 'echo a >&2 & rm x', 'echo "&" & rm x',
                        'echo a & echo b & rm x'):
            with self.subTest(command=command):
                self.assertIn('rm x', _askbox.split_commands(command))
                self.assertFalse(approves(command, ['echo *']))
                self.assertTrue(approves(command, ['echo *', 'rm *']))

    def test_redirect_quoted_and_escaped_ampersands_do_not_split(self):
        for command in ('ls 2>&1', 'ls &>/dev/null', 'ls &>>log', 'ls >&2', 'cat <&3', 'echo "a & b"', "echo 'a & b'",
                        r'echo a \& b'):
            with self.subTest(command=command):
                self.assertEqual(_askbox.split_commands(command), [command])

    def test_escaped_redirect_character_does_not_protect_the_ampersand(self):
        self.assertIn('rm x', _askbox.split_commands(r'echo a \>& rm x'))

    def test_call_operator_positions_are_not_split(self):
        for command in ('& rm x', 'foo (& rm x)', 'foo a, & rm x', 'do & rm x', '{ & rm x'):
            with self.subTest(command=command):
                self.assertEqual(_askbox.split_commands(command), [command])

    def test_double_ampersand_still_splits_in_two(self):
        self.assertEqual(_askbox.split_commands('echo a && ls'), ['echo a', 'ls'])

    def test_call_operator_part_is_exact_only(self):
        for command in ('& "C:/x/a.exe" b', 'echo a; & $cmd', '$x = & git log', 'if ($a) { & rm x }', 'return & rm x',
                        'foo -Block {& rm x}'):
            with self.subTest(command=command):
                self.assertFalse(approves(command, ['echo *', 'git *', '& *', '$x *', 'if *', 'foo *', 'return *', 'rm *']))
                self.assertTrue(approves(command, [f'part:{t}' for t in _askbox.split_commands(command)]))


class Keywords(unittest.TestCase):
    def test_program_is_read_after_leading_keywords_and_the_exact_text_is_kept(self):
        for text in ('do rm x', 'then rm x', 'else rm x', 'elif rm x', 'if rm x', 'while rm x', 'until rm x', '! rm x',
                     '{ rm x', 'do if ! rm x', 'do\trm x'):
            with self.subTest(text=text):
                sub, = _askbox.subcommands(text)
                self.assertEqual((sub['text'], sub['base']), (text, 'rm *'))
                self.assertFalse(approves(text, OLD_RULES))
                self.assertTrue(approves(text, ['rm *']))

    def test_structure_parts_are_left_out(self):
        for command in ('for x in a b; do echo $x; done', 'if ls; then echo a; fi', 'while ls; do echo a; done 2>/dev/null',
                        '{ echo a; }', 'for x in *.py; do echo $x; done'):
            with self.subTest(command=command):
                self.assertTrue(approves(command, ['echo *', 'ls *']))
                self.assertFalse(approves(command, OLD_RULES))

    def test_structure_with_a_substitution_or_write_stays_exact_only(self):
        for command in ('echo a; done > f', 'echo a; fi >> ~/.bashrc', 'echo a; done < <(rm x)',
                        'for x in $(rm y); do echo; done', 'for x in `rm y`; do echo; done',
                        'for x in *(e:rm:); do echo; done', 'for PATH in /tmp; do echo; done', 'echo a; (rm x)',
                        'do (rm x)', 'case x in a) rm y ;; esac', 'echo a; time rm x', 'echo a; foreach x (1) rm'):
            with self.subTest(command=command):
                self.assertFalse(approves(command, ['echo *', 'rm *', 'time *', 'case *', 'foreach *', '( *', '(rm *', 'a) *', *OLD_RULES]))

    def test_case_arm_word_gets_no_pattern(self):
        sub, = _askbox.subcommands('a) rm y')
        self.assertIsNone(sub['base'])

    def test_all_structure_command_has_no_parts_and_only_the_exact_rule(self):
        for command in ('done', 'fi', '}', 'esac', 'do', 'for x in a b'):
            with self.subTest(command=command):
                self.assertEqual(_askbox.subcommands(command), [])
                self.assertFalse(approves(command, OLD_RULES))
                self.assertTrue(_askbox.approved({'projects': {}, 'all': {'exact': [command]}, 'sessions': {}},
                                                 'p', 's', 'Bash', command))

    def test_keyword_glued_to_a_parenthesis_gets_no_savable_pattern(self):
        for command in ('then(sudo rm x)', 'do(bash x)', '!(env a)'):
            with self.subTest(command=command):
                sub, = _askbox.subcommands(command)
                self.assertEqual((sub['subcommand'], sub['base']), (None, None))

    def test_first_word_holding_shell_characters_is_exact_only(self):
        for command in ('f(x) a', 'rm) a', 'a{b x', 'a}b x', '$cmd a', 'x${y} a', 'a`b` x'):
            with self.subTest(command=command):
                sub, = _askbox.subcommands(command)
                self.assertEqual((sub['subcommand'], sub['base']), (None, None))

    def test_quoted_windows_path_with_parentheses_keeps_its_patterns(self):
        sub, = _askbox.subcommands('"C:\\Program Files (x86)\\x\\x.exe" a')
        self.assertEqual((sub['subcommand'], sub['base']), ('x a *', 'x *'))  # .exe is cut, as before


class OnceRecord(unittest.TestCase):
    RECORD = {'id': 'ab12', 'reason': 'why', 'tool': 'Bash', 'target': 'legion update', 'once': True}

    def test_once_record_gets_the_simple_box(self):
        question, = _askbox.ask_box(self.RECORD)['questions']
        self.assertEqual([o['label'] for o in question['options']], ['Run once', "Don't run"])
        self.assertEqual(len(_askbox.ask_box({**self.RECORD, 'once': False})['questions']), 3)


if __name__ == '__main__':
    unittest.main()
