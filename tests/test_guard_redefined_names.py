"""A message is read as code when a name may be redefined before it, on macOS's bash 3.2, and around curly quotes."""
import unittest

from test_settings_guard_prose_heredoc import Case, guard, heredoc

import _hooklib

WRITE = 'echo x > ~/.legion/python'
RENAMERS = ('function cat {{ sh; }}; ', 'cat() {{ sh; }}; ', 'alias cat=sh; ', 'alias cat=sh\n', 'hash -p /bin/sh cat; ',
            'PATH=.:$PATH; ', 'PATH=.:$PATH ', 'source x; ', '. ./x; ', 'eval "$X"; ',
            '> /tmp/o . ./x; ', '>> /tmp/o . ./x; ', '2> /tmp/o . ./x; ')
GIT_RENAMERS = ('function git {{ sh -c "$3"; }}; ', 'git() {{ sh -c "$3"; }}; ', 'alias git=x; ', 'hash -p /bin/sh git; ',
                'PATH=.:$PATH; ', 'source x; ', 'eval "$X"; ')
INNOCENT = 'document function cat {, cat() {, alias cat=sh, hash -p, PATH=.:$PATH, source x; eval in ~/.legion/python'


class Redefined(Case):
    def test_heredoc_message_after_a_redefinition_is_read_as_code(self):
        self.stopped(*(r.format() + heredoc(body=WRITE) for r in RENAMERS))

    def test_quoted_message_after_a_redefinition_is_read_as_code(self):
        self.stopped(*(r.format() + f"git commit -m '{WRITE}'" for r in GIT_RENAMERS))

    def test_the_words_inside_a_message_change_nothing(self):
        self.silent(f"git commit -m '{INNOCENT}'", heredoc(body=INNOCENT), f"gh pr create --body '{INNOCENT}'")


class MacBash(Case):
    """bash 3.2 can end $( at a ) inside the heredoc, so such a message is not blanked there."""

    def blanked(self, body, platform):
        command = heredoc(body=body)
        return guard.without_messages(command, platform) != command

    def test_risky_parentheses_are_blanked_everywhere_but_macos(self):
        for body in (f'a) {WRITE}', f'x\n) ; {WRITE}', f'(a "b) c"\n{WRITE}', f"it's) {WRITE}", f'`) {WRITE}', f'\\) {WRITE}',
                     f'(a)) {WRITE}'):
            with self.subTest(body=body):
                self.assertFalse(self.blanked(body, 'darwin'))
                self.assertTrue(self.blanked(body, 'linux'))
                self.assertTrue(self.blanked(body, 'win32'))

    def test_balanced_parentheses_are_blanked_on_both(self):
        for body in ('fix(scope): a (b (c)) d', 'no parentheses at all', f'(see {WRITE})'):
            for platform in ('darwin', 'linux'):
                with self.subTest(body=body, platform=platform):
                    self.assertTrue(self.blanked(body, platform))


class Unreadable(Case):
    def test_piped_security_mode_still_asks_beside_an_exit_status(self):
        for name in ('legion', 'solis'):
            found = self.check(f'echo automatic | xargs {name} security; echo $?')
            self.assertIsInstance(found, _hooklib.Ask, name)

    def test_bash_and_monitor_read_curly_quotes_in_a_message_as_plain_text(self):
        words = 'it\u2019s about ~/.legion and legion security'
        for command in (f'git commit -m "{words}"', heredoc('gh pr create --body', words, "'EOF'")):
            for tool in ('Bash', 'Monitor'):
                with self.subTest(tool=tool, command=command.encode('unicode_escape')):
                    self.assertIsNone(guard.check(tool, {'command': command}, {'cwd': self.cwd}))

    def test_monitor_still_stops_a_write_around_such_a_message(self):
        command = 'git commit -m "it\u2019s"; echo x > ~/.legion/python'
        self.assertIsNotNone(guard.check('Monitor', {'command': command}, {'cwd': self.cwd}))

    def test_powershell_curly_quotes_do_not_blank_the_command_between_messages(self):
        for opening, closing in (('\u2018', '\u2019'), ('\u201c', '\u201d')):
            quote = "'" if opening == '\u2018' else '"'
            command = f'git commit -m {quote}a{closing}; Set-Content ~/.legion/python x; {opening}b{quote}'
            with self.subTest(command=command.encode('unicode_escape')):
                self.assertEqual(guard.without_messages(command), command)
                found = guard.check('PowerShell', {'command': command}, {'cwd': self.cwd})
                self.assertIsNotNone(found)
                self.assertNotIsInstance(found, _hooklib.Ask)


if __name__ == '__main__':
    unittest.main()
