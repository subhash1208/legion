"""A3: which commands settings-guard reads as running `solis update`. In process; no command is run."""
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
    'solis update', 'solis update --force', 'solis.cmd update', '~/.local/bin/solis update', 'SOLIS.CMD update',
    r'C:\tools\bin\solis.cmd update', '& "C:/x y/solis.cmd" update', 'python -m installer.solis_cli update',
    'py -m installer.solis_cli update --force', 'python3.12 -u -m installer.solis_cli update', 'env -u CLAUDECODE solis update',
    'timeout 600 solis update', 'cd x && solis update', 'a; solis update', 'a | solis update', 'git status & solis update',
    'for i in 1; do solis update; done', 'if true; then solis update; fi', '(solis update)', 'echo $(solis update)',
    'echo "`solis update`"', 'solis update 2>&1 | tee log', 'bash -c "solis update"', "sh -c 'cd x; solis update'",
    'cmd /c solis update', 'powershell -Command solis update', 'echo y | solis update',
    # the fallback for what the word reading misses
    'eval "solis update"', 'xargs solis update', 'Start-Process solis -ArgumentList update',
    "Start-Process -FilePath solis.cmd -ArgumentList @('update')", 'start solis update', 'iex "solis update"',
    'python D:/x/installer/solis_cli.py update', r'python C:\x\solis_cli.py update',
    # other ways the line reaches a run
    r'find . -exec solis update \;', 'echo solis update | sh', 'echo solis update | xargs -I{} sh -c "{}"',
    'solis update --force # --help', 'solis `\nupdate', 'solis `\r\nupdate --force',
)
QUIET = (
    'solis update --help', 'solis update -h', 'echo solis update', 'echo "run solis update"', "echo '$(solis update)'",
    'grep -r "solis update" docs', 'rg "solis update"', 'Select-String "solis update" docs/x.md', 'cat solis_cli.py',
    'git log --grep="solis update"', 'gh pr create --title "solis update"', "cat > f <<'EOF'\nsolis update\nEOF",
    '# solis update', 'solis updates', 'solis update-check', 'solis profile', 'claude plugin update solis@legion',
    'python -m unittest tests/test_solis_update.py', 'mkdir solis && cd legion && git pull',
    'grep "solis update" f | head -3', 'find . -name "solis update"',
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
            self.assertIsNone(guard.check('Bash', {'command': 'git commit -m "solis update"'}, {'cwd': cwd}))

    def test_a_comment_naming_help_does_not_silence_the_update(self):
        for command in ('solis update # --help', 'solis update  # see -h'):
            with self.subTest(command=command):
                self.assertIsInstance(guard.update_reason(command), _hooklib.AskOnce)

    def test_a_line_continuation_does_not_hide_the_update(self):
        self.assertIsInstance(guard.update_reason('solis \\\nupdate'), _hooklib.AskOnce)

    def test_quotes_in_comments_and_nested_substitutions_do_not_hide_the_update(self):
        for command in ("# Let's update Solis\nsolis update\n# Check it's done", 'echo it\\"s; solis update; echo \\"',
                        'echo "a # b"; solis update', 'echo "$(cd $(pwd) && solis update)"'):
            with self.subTest(command=command):
                self.assertIsInstance(guard.update_reason(command), _hooklib.AskOnce)

    def test_message_names_the_download_and_the_unchanged_mode(self):
        text = str(guard.update_reason('solis update'))
        self.assertIn("downloads the newest released version from Solis's GitHub page", text)
        self.assertIn('Your security mode stays as it is', text)

    def test_pick_order_is_block_then_ask_once_then_ask(self):
        block, once, ask = 'blocked', _hooklib.AskOnce('once'), _hooklib.Ask('ask')
        for found, want in (([ask, once, block], block), ([once, ask, block], block), ([ask, None, once], once),
                            ([None, ask], ask), ([None, None], None), ([], None)):
            with self.subTest(found=found):
                self.assertIs(guard.pick(found), want)


if __name__ == '__main__':
    unittest.main()
