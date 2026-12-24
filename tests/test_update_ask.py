"""A3: which commands settings-guard reads as running `legion update`. In process; no command is run."""
import importlib.util, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'hooks'))
import _hooklib  # noqa: E402

with mock.patch.object(_hooklib, 'run_guard'):
    spec = importlib.util.spec_from_file_location('settings_guard_update', ROOT / 'hooks' / 'settings-guard.py')
    guard = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(guard)

RUNS = (
    'legion update', 'legion update --force', 'legion.cmd update', '~/.local/bin/legion update', 'LEGION.CMD update',
    r'C:\tools\bin\legion.cmd update', '& "C:/x y/legion.cmd" update', 'python -m installer.legion_cli update',
    'py -m installer.legion_cli update --force', 'python3.12 -u -m installer.legion_cli update', 'env -u CLAUDECODE legion update',
    'timeout 600 legion update', 'cd x && legion update', 'a; legion update', 'a | legion update', 'git status & legion update',
    'for i in 1; do legion update; done', 'if true; then legion update; fi', '(legion update)', 'echo $(legion update)',
    'echo "`legion update`"', 'legion update 2>&1 | tee log', 'bash -c "legion update"', "sh -c 'cd x; legion update'",
    'cmd /c legion update', 'powershell -Command legion update', 'echo y | legion update',
    # the fallback for what the word reading misses
    'eval "legion update"', 'xargs legion update', 'Start-Process legion -ArgumentList update',
    "Start-Process -FilePath legion.cmd -ArgumentList @('update')", 'start legion update', 'iex "legion update"',
    'python D:/x/installer/legion_cli.py update', r'python C:\x\legion_cli.py update',
    # other ways the line reaches a run
    r'find . -exec legion update \;', 'echo legion update | sh', 'echo legion update | xargs -I{} sh -c "{}"',
    'legion update --force # --help', 'legion `\nupdate', 'legion `\r\nupdate --force',
)
QUIET = (
    'legion update --help', 'legion update -h', 'echo legion update', 'echo "run legion update"', "echo '$(legion update)'",
    'grep -r "legion update" docs', 'rg "legion update"', 'Select-String "legion update" docs/x.md', 'cat legion_cli.py',
    'git log --grep="legion update"', 'gh pr create --title "legion update"', "cat > f <<'EOF'\nlegion update\nEOF",
    '# legion update', 'legion updates', 'legion update-check', 'legion profile', 'claude plugin update legion@legion',
    'python -m unittest tests/test_legion_update.py', 'mkdir legion && cd legion && git pull',
    'grep "legion update" f | head -3', 'find . -name "legion update"',
)


class UpdateReason(unittest.TestCase):
    def test_running_the_update_is_asked_once(self):
        for command in RUNS:
            with self.subTest(command=command):
                self.assertIsInstance(guard.update_reason(command), _hooklib.AskOnce)

    def test_mentioning_or_reading_help_is_silent(self):
        for command in QUIET:
            with self.subTest(command=command):
                self.assertIsNone(guard.update_reason(command))

    def test_commit_message_is_silent_through_check(self):
        with tempfile.TemporaryDirectory() as cwd:
            self.assertIsNone(guard.check('Bash', {'command': 'git commit -m "legion update"'}, {'cwd': cwd}))

    def test_a_comment_naming_help_does_not_silence_the_update(self):
        for command in ('legion update # --help', 'legion update  # see -h'):
            with self.subTest(command=command):
                self.assertIsInstance(guard.update_reason(command), _hooklib.AskOnce)

    def test_a_line_continuation_does_not_hide_the_update(self):
        self.assertIsInstance(guard.update_reason('legion \\\nupdate'), _hooklib.AskOnce)

    def test_quotes_in_comments_and_nested_substitutions_do_not_hide_the_update(self):
        for command in ("# Let's update Legion\nlegion update\n# Check it's done", 'echo it\\"s; legion update; echo \\"',
                        'echo "a # b"; legion update', 'echo "$(cd $(pwd) && legion update)"'):
            with self.subTest(command=command):
                self.assertIsInstance(guard.update_reason(command), _hooklib.AskOnce)

    def test_message_names_the_download_and_the_unchanged_mode(self):
        text = str(guard.update_reason('legion update'))
        self.assertIn("downloads the newest released version from Legion's GitHub page", text)
        self.assertIn('Your security mode stays as it is', text)

    def test_pick_order_is_block_then_ask_once_then_ask(self):
        block, once, ask = 'blocked', _hooklib.AskOnce('once'), _hooklib.Ask('ask')
        for found, want in (([ask, once, block], block), ([once, ask, block], block), ([ask, None, once], once),
                            ([None, ask], ask), ([None, None], None), ([], None)):
            with self.subTest(found=found):
                self.assertIs(guard.pick(found), want)


if __name__ == '__main__':
    unittest.main()
