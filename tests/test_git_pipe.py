"""safety-guard: git output piped into a shell or interpreter is asked about; a pipe into a reader or a message is not. In process."""
import importlib.util, tempfile, time, unittest
from unittest import mock

from transcript_support import ROOT

import _hooklib

with mock.patch.object(_hooklib, 'run_guard'):  # the hook runs on import otherwise
    _spec = importlib.util.spec_from_file_location('safety_guard_pipes', ROOT / 'hooks' / 'safety-guard.py')
    safety = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(safety)

ASKED = (
    'git log -1 --format=%B | sh', 'git show HEAD:run.sh | bash', 'git show x 2>&1 | sh', 'git log |& bash',
    'git cat-file -p x | python', 'git log -1 --format=%B | zsh', 'git show HEAD:a.py | python3 -',
    'bash -c "git log -1 --format=%B | sh"', "sh -c 'git show HEAD:run.sh | bash'", 'git log -1 --format=%B |\n  sh',
    'eval "$(git log -1 --format=%B)"', 'eval $(git show HEAD:env)', 'eval `git show HEAD:env`', 'sh -c "$(git log -1 --format=%B)"',
    'bash -lc "$(git show HEAD:x)"', 'bash <(git show HEAD:x)', 'source <(git show HEAD:x)', '. <(git show HEAD:x)',
    'python -c "$(git show HEAD:a.py)"', 'node -e "$(git show HEAD:a.js)"',
)
SILENT = (
    'git log | grep x', 'git log | sort', 'git log | python -m json.tool', 'git log | xargs git show', 'git status & echo x | sh',
    'git commit -m "docs: a | sh example"', 'echo x | sh', 'git log --oneline | head -5',
    'python tools/lint.py $(git ls-files "*.py")', 'bash "$(git rev-parse --show-toplevel)/run.sh"', 'cd "$(git rev-parse --show-toplevel)" && ls',
    'bash -c "cd $(git rev-parse --show-toplevel) && ls"', 'source "$(git rev-parse --show-toplevel)/env.sh"', 'x=$(git log -1); echo "$x"',
    'git log |\n  grep x', 'diff <(git show HEAD:a) a',
)


class GitPipes(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cwd = tmp.name

    def check(self, command):
        return safety.check_call('Bash', {'command': command}, {'cwd': self.cwd})

    def test_git_output_run_as_commands_asks(self):
        for command in ASKED:
            with self.subTest(command=command):
                self.assertIsInstance(self.check(command), _hooklib.Ask)

    def test_pipes_that_read_git_output_are_silent(self):
        for command in SILENT:
            with self.subTest(command=command):
                self.assertIsNone(self.check(command))

    def test_sixteen_thousand_characters_of_git_pipes_answer_in_time(self):
        for piece in ('git a | ', 'git 2>&1 ', 'bash -a ', 'eval `git', 'sh -c "', ' ', '|\n'):
            command = (piece * 16000)[:16000]
            for text in (command, f'bash -c "{command}"'):
                with self.subTest(piece=piece, nested=text is not command):
                    started = time.monotonic()
                    self.check(text)
                    self.assertLess(time.monotonic() - started, 5.0)


if __name__ == '__main__':
    unittest.main()
