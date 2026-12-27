"""Size and nesting limits of the three guards, through the real hook scripts. Temp home and SOLIS_HOME only."""
import os, tempfile, time, unittest
from pathlib import Path
from unittest import mock

from test_askbox import bash, hook

import _askbox
from _hooklib import TOO_COMPLEX
from engine import asks

LIMITS = {'settings-guard': 40000, 'safety-guard': 20000, 'secret-path-guard': 15000}
ASKED = TOO_COMPLEX.encode()


def padded(tail, length):
    """A command of exactly `length` characters that ends in `tail`."""
    filler = length - len(tail) - len('echo ; ')
    return f'echo {"a" * filler}; {tail}'


class Limits(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.home, self.project, user = root / 'solis', root / 'proj', root / 'user'
        self.project.mkdir()
        user.mkdir()
        patcher = mock.patch.dict(os.environ, {'HOME': str(user), 'USERPROFILE': str(user)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_hook(self, name, command):
        return hook(name, bash(command, self.project), self.home, self.project)

    def assert_asks(self, name, command):
        result = self.run_hook(name, command)
        self.assertEqual((result.returncode, result.stdout), (2, b''), result.stderr[:500])
        self.assertIn(ASKED, result.stderr)

    def assert_blocks(self, name, command):
        result = self.run_hook(name, command)
        self.assertEqual((result.returncode, result.stdout), (2, b''), result.stderr[:500])
        self.assertNotIn(ASKED, result.stderr)
        self.assertNotIn(b'AskUserQuestion', result.stderr)

    def assert_silent(self, name, command):
        result = self.run_hook(name, command)
        self.assertEqual((result.returncode, result.stdout), (0, b''), result.stderr[:500])

    def test_length_limit_is_exact(self):
        for name, limit in LIMITS.items():
            with self.subTest(name):
                self.assert_silent(name, padded('echo b', limit))
                self.assert_asks(name, padded('echo b', limit + 1))

    def test_a_command_just_under_a_limit_is_still_read_in_full(self):
        # each tail is found only by the full reading, not by the cheap search of an over-limit command
        for name, tail, reason in (('settings-guard', 'cd ~/.claude && echo x > settings.json', b'BLOCKED'),
                                   ('safety-guard', 'git push origin :old-branch', b'remote branch deletion'),
                                   ('secret-path-guard', 'cat ~/.aws/credentials', b'credentials file')):
            with self.subTest(name):
                result = self.run_hook(name, padded(tail, LIMITS[name]))
                self.assertEqual(result.returncode, 2, result.stderr[:500])
                self.assertIn(reason, result.stderr)
                self.assertNotIn(ASKED, result.stderr)

    def test_nesting_and_separator_limits(self):
        echo = 'echo ' + 'a' * 5000  # brackets are only counted past the length that is always read in full
        for name in LIMITS:
            for opening, closing in (('(', ')'), ('{ ', '; }')):
                with self.subTest(name, opening=opening):
                    self.assert_asks(name, opening * 101 + echo + closing * 101)
                    for command in (opening * 100 + echo + closing * 100, opening * 101 + 'echo a' + closing * 101):
                        self.assertNotIn(ASKED, self.run_hook(name, command).stderr)
        for mark in ('/', '\\'):
            with self.subTest(mark=mark):
                self.assert_silent('settings-guard', 'echo ' + f'a{mark}' * 3000)
                self.assert_asks('settings-guard', 'echo ' + f'a{mark}' * 3001)

    def test_huge_commands_answer_in_time_and_never_pass(self):
        inputs = {'semicolons': ';' * 200000, 'nested substitutions': '$(' * 100000, 'open parentheses': '(' * 200000,
                  'heredocs': 'cat <<A\n' * 25000, 'slashes': '/' * 200000}
        for name in LIMITS:
            for label, command in inputs.items():
                with self.subTest(name, command=label):
                    start = time.perf_counter()
                    result = self.run_hook(name, command)
                    self.assertLess(time.perf_counter() - start, 10)
                    self.assertEqual(result.returncode, 2, result.stderr[:500])

    def test_padding_does_not_turn_a_block_into_a_question(self):
        for name, tail in (('secret-path-guard', 'cat .env'), ('settings-guard', 'cat ~/.solis/security.json'),
                           ('settings-guard', 'echo x > ~/.solis/security.json'),
                           ('safety-guard', 'git push --force origin main'), ('safety-guard', 'git push origin +main')):
            with self.subTest(name, tail=tail):
                self.assert_blocks(name, padded(tail, 60000))
                self.assert_blocks(name, '(' * 101 + tail + ')' * 101)

    def test_normal_long_commands_are_silent(self):
        heredoc = "cat > notes.txt <<'EOF'\n" + 'a plain line of notes\n' * 450 + 'EOF'
        chain = ' && '.join(f'echo {i}' for i in range(200))
        for name in LIMITS:
            for label, command in (('heredoc', heredoc), ('chain', chain)):
                with self.subTest(name, command=label):
                    self.assert_silent(name, command)

    def test_run_once_answers_the_too_long_question_of_every_guard(self):
        command = padded('echo b', 40001)
        for name in LIMITS:  # all three ask the same question (too long), so one Run once answers it for each
            with self.subTest(name):
                self.assert_asks(name, command)
        records = asks.fresh_pending(self.home, asks.project_key(self.project), 's1', 'Bash', command)
        self.assertEqual(len(records), len(LIMITS))  # one pending question per guard; the answer shown is for the first
        box = _askbox.ask_box(records[0])
        answered = {'hook_event_name': 'PostToolUse', 'tool_name': 'AskUserQuestion', 'tool_input': box, 'session_id': 's1',
                    'tool_response': {'answers': {box['questions'][0]['question']: 'Run once'}}, 'cwd': str(self.project)}
        self.assertEqual(hook('ask-box', answered, self.home, self.project).returncode, 0)
        for name in LIMITS:
            with self.subTest(name):
                result = self.run_hook(name, command)
                self.assertEqual(result.returncode, 0, result.stderr[:500])
                self.assertIn(b'"permissionDecision": "allow"', result.stdout)

    def test_a_saved_echo_rule_does_not_answer_for_another_program(self):
        asks.save(self.home, 'all', '', '', patterns=['echo *'])
        for name, limit in LIMITS.items():
            with self.subTest(name):
                self.assert_asks(name, padded('python x.py', limit + 1))

    def test_file_content_of_any_size_is_not_asked_about(self):
        content = '(' * 500 + 'a/' * 100000
        for tool, args in (('Write', {'content': content}), ('Edit', {'old_string': content, 'new_string': content + 'b'})):
            for name in ('settings-guard', 'secret-path-guard'):
                with self.subTest(name, tool=tool):
                    payload = {'hook_event_name': 'PreToolUse', 'tool_name': tool, 'cwd': str(self.project),
                               'tool_input': {'file_path': str(self.project / 'big.txt'), **args}}
                    result = hook(name, payload, self.home, self.project)
                    self.assertEqual((result.returncode, result.stdout), (0, b''), result.stderr[:500])


if __name__ == '__main__':
    unittest.main()
