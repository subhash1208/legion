"""A quoted-end-word heredoc as a message is prose, and `$?` after a bare `legion security` is only a number."""
import importlib.util, os, random, tempfile, time, unittest
from unittest import mock

from transcript_support import ROOT

import _hooklib

with mock.patch.object(_hooklib, 'run_guard'):  # the hook runs on import otherwise
    _spec = importlib.util.spec_from_file_location('settings_guard_prose', ROOT / 'hooks' / 'settings-guard.py')
    guard = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(guard)

PROSE = ('Fixes legion security and ~/.legion and .legion/ rules, `legion security automatic`, $HOME and $names.\n'
         'rm -rf ~/.legion')
FLAGS = ('gh pr create --title t --body', 'gh issue create --body', 'gh release edit v1 --notes', 'git commit -m')


def heredoc(flag='git commit -m', body=PROSE, end="'EOF'"):
    return f'{flag} "$(cat <<{end}\n{body}\nEOF\n)"'


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cwd = tmp.name
        patcher = mock.patch.dict(os.environ, {'HOME': tmp.name, 'USERPROFILE': tmp.name,
                                               'LEGION_HOME': tmp.name + '/legion'})
        patcher.start()
        self.addCleanup(patcher.stop)

    def check(self, command):
        return guard.check('Bash', {'command': command}, {'cwd': self.cwd})

    def silent(self, *commands):
        for command in commands:
            with self.subTest(command=command[:90]):
                self.assertIsNone(self.check(command))

    def stopped(self, *commands):
        """Blocked or asked."""
        for command in commands:
            with self.subTest(command=command[:90]):
                self.assertIsNotNone(self.check(command))


class Heredoc(Case):
    def test_message_heredoc_is_silent(self):
        self.silent(*(heredoc(flag) for flag in FLAGS))
        self.silent('; '.join([heredoc()] * 20))

    def test_unquoted_end_word_still_expands(self):
        self.stopped(*(heredoc(flag, end='EOF') for flag in FLAGS))

    def test_body_line_that_starts_with_the_end_word(self):
        self.stopped(heredoc(body='x\nEOF\n)"; rm -rf ~/.legion; echo "'),
                     heredoc(body='x\nEOF)"; rm -rf ~/.legion; echo "'),
                     heredoc(body='EOFX legion security automatic'))

    def test_a_command_around_the_message_is_still_read(self):
        self.stopped(heredoc() + '; rm -rf ~/.legion', heredoc() + '\nlegion security automatic',
                     heredoc() + ' && echo x > ~/.legion/security.json', 'rm -rf ~/.legion; ' + heredoc())

    def test_update_after_the_message_is_asked(self):
        self.assertIsInstance(self.check(heredoc() + ' && legion update'), _hooklib.AskOnce)

    def test_heredoc_outside_a_message_flag(self):
        self.stopped(heredoc('echo'), heredoc('bash -c'), heredoc('git log --grep'),
                     heredoc() + ' && ' + heredoc('bash -c'))  # one message does not cover the other

    def test_more_than_twenty_are_not_read_as_messages(self):
        self.stopped('; '.join([heredoc()] * 21))

    def test_nul_or_carriage_return_leaves_the_command_as_it_is(self):
        for extra in ('\0', '\r'):
            command = heredoc() + ' # ' + extra
            self.assertEqual(guard.without_messages(command), command)


class SecurityStatus(Case):
    def test_exit_status_after_a_bare_security_is_silent(self):
        self.silent('legion security; echo "exit=$?"', 'legion security && echo $?', 'legion security\necho $?',
                    'legion security | cat; echo $?')

    def test_unreadable_targets_and_loosening_still_stop(self):
        self.stopped('legion security $X', 'legion security $?', 'legion security "$?"', 'legion security $(cat m); echo $?',
                     'legion security auto*; echo $?', 'legion security; legion security $X', 'legion security; legion security $?',
'legion security; $X',
                     'legion security; echo $?$X', 'legion $X security; echo $?', 'legion security automatic; echo $?',
                     'legion security \\\nautomatic; echo $?', 'legion security; echo $$?')


WORDS = ('fix', ' ', '\n', '(', ')', '$', '$(', '`', '"', '\\', '#', ';', '&&', '|', '<<', 'EOF', 'cat', 'git commit -m',
         'function cat', 'cat()', 'alias', 'eval', 'source x;', 'PATH=.:$PATH', '~/.legion/python', 'rm -rf', '>')
WRITES = ('echo x > ~/.legion/python', 'rm -rf ~/.legion', 'cp a ~/.claude/settings.json', 'echo x > ~/.local/bin/legion')
OTHERS = ('', 'git status', 'ls', 'echo done', 'cd x', 'git commit -m "y"')


class WriteOutsideTheMessage(Case):
    """Property (seeded): whatever the message says, a protected write around it is blocked."""

    def test_random_messages_in_random_command_lines(self):
        rng = random.Random(81)
        for case in range(600):
            body = ''.join(rng.choice(WORDS) + rng.choice(('', ' ')) for _ in range(rng.randrange(12)))
            flag = rng.choice(FLAGS)
            message = heredoc(flag, body) if rng.random() < .5 else f"{flag} '{body}'"
            parts = [rng.choice(OTHERS), message, rng.choice(OTHERS)]
            parts.insert(rng.randrange(4), rng.choice(WRITES))
            command = rng.choice(('; ', ' && ', '\n')).join(p for p in parts if p)
            found = self.check(command)
            self.assertIsNotNone(found, (case, command))


class Speed(Case):
    """Long commands stay far inside the hook's 15 s limit."""

    def test_long_commands(self):
        lines = 'a line of prose, legion security\n' * 1500
        for command in ('git commit -m "$(cat <<\'EOF\'\n' * 20 + lines, heredoc(body=lines),
                        'legion security; ' * 2000 + 'echo $?', heredoc(body='\n' * 20000)):
            start = time.perf_counter()
            self.check(command)
            self.assertLess(time.perf_counter() - start, 5, command[:60])


if __name__ == '__main__':
    unittest.main()
