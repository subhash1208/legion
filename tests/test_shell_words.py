import unittest

from engine import approvals
from engine import shell_words as sw


class ShellWords(unittest.TestCase):
    def test_basic(self):
        self.assertEqual(sw.split('a; b && c || d | e |& f & g'),
                         (('a', ' b ', ' c ', ' d ', ' e ', ' f ', ' g'), (';', '&&', '||', '|', '|&', '&')))

    def test_quotes_and_substitutions_do_not_split(self):
        for c in ('echo "a; surge ."', "echo 'a | b'", 'x=$(a; b)', 'echo `a; b`', 'diff <(a; b) f', 'echo ${x:-a;b}',
                  'echo $(echo $(a; b))', r'echo a\;b', "echo $'a\\'; b'", 'echo "$(a; b)"', 'x=$((1+2; 3))'):
            with self.subTest(c=c):
                self.assertEqual(len(sw.split(c)[0]), 1)

    def test_powershell_continuation_is_not_a_substitution(self):
        c = 'vercel `' + chr(10) + 'deploy'
        self.assertEqual(sw.split(c)[0], (c,))

    def test_separator_after_a_substitution_still_splits(self):
        self.assertEqual(sw.split('x=$(a; b); surge .')[0], ('x=$(a; b)', ' surge .'))

    def test_redirections_do_not_split(self):
        for c in ('a 2>&1', 'a >&2', 'a &> f', 'a &>> f'):
            with self.subTest(c=c):
                self.assertEqual(sw.split(c)[1], ())

    def test_unclosed_fails_closed(self):
        for c in ('echo "a', "echo 'a", 'x=$(a', 'echo `a', 'echo ${x', "echo $'a"):
            with self.subTest(c=c), self.assertRaises(sw.Unclear):
                sw.split(c)

    def test_unclosed_is_unchecked_in_kinds(self):
        self.assertEqual(set(approvals.kinds('Bash', {'command': 'echo "a; surge .'})), set(approvals.KINDS))
        self.assertIsInstance(approvals.kinds('Bash', {'command': 'echo "a; surge .'}), approvals.Unchecked)

    def test_install_targets_unclear_is_unknown(self):
        self.assertEqual(approvals.install_targets('claude mcp add "x'), [None])
