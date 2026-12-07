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
        self.assertEqual(sw.split(c, 'powershell')[0], (c,))
        with self.assertRaises(sw.Unclear):
            sw.split(c)  # in Bash a backtick opens a substitution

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


class Substitutions(unittest.TestCase):
    def kinds(self, c, tool='Bash'):
        return set(approvals.kinds(tool, {'command': c}))

    def test_substitution_bodies_are_classified(self):
        for c in ('echo `a;vercel deploy`', 'echo a`;vercel deploy`', 'echo $(a; b; vercel deploy)', 'diff <(a; vercel deploy) f',
                  'x=`vercel deploy`', 'cat `vercel deploy`', 'x=$(vercel deploy)', 'echo "${x:-"; vercel deploy; echo "}"'):
            for tool in ('Bash', 'PowerShell'):
                with self.subTest(c=c, tool=tool):
                    self.assertIn('deploy', self.kinds(c, tool))

    def test_backslash_does_not_hide_a_separator(self):
        for c in ('cd C:\;vercel deploy', 'dir C:\|vercel --prod', 'cd C:\&vercel --prod'):
            for tool in ('Bash', 'PowerShell'):
                with self.subTest(c=c, tool=tool):
                    self.assertIn('deploy', self.kinds(c, tool))
        self.assertEqual(self.kinds('find . -exec grep x {} \;'), set())

    def test_dialects_and_comments(self):
        nl = chr(10)
        for c in ('cd C:\;surge .', 'echo hi `' + nl + 'vercel deploy`', "echo hi # it's" + nl + "vercel deploy'",
                  'echo a#b; vercel deploy', 'echo hi <# it' + chr(39) + 's #> ; vercel deploy'):
            for tool in ('Bash', 'PowerShell'):
                with self.subTest(c=c, tool=tool):
                    self.assertIn('deploy', self.kinds(c, tool))
        self.assertEqual(self.kinds('echo hi # it' + chr(39) + 's fine'), set())
        self.assertIn('deploy', self.kinds('echo <# never closed; vercel deploy'))

    def test_carriage_returns_and_fancy_quotes(self):
        cr = chr(13)
        # kinds() reads every command as both Bash and PowerShell, whatever the tool name, so one tool name is enough
        for c in ('echo hi #x' + cr + 'vercel deploy', 'a' + cr + '#x;vercel deploy', 'echo ‘a’;vercel deploy',
                  'echo “a”;vercel deploy', 'echo "“;vercel deploy;“"'):
            with self.subTest(c=c):
                self.assertEqual(self.kinds(c, 'PowerShell'), {'deploy'})  # exactly: Unchecked would also hold deploy
        self.assertIsInstance(approvals.kinds('PowerShell', {'command': 'echo “a; vercel deploy'}), approvals.Unchecked)


class Timing(unittest.TestCase):
    def test_many_substitutions_stay_fast(self):
        import time
        for c in (';'.join(['echo $(echo $(echo x))'] * 4000), ';'.join(['echo $(a)'] * 9000)):
            for tool in ('Bash', 'PowerShell'):
                t = time.perf_counter()
                approvals.kinds(tool, {'command': c})
                self.assertLess(time.perf_counter() - t, 2.0, (len(c), tool))  # ~0.85 s worst here; room for slow CI machines
