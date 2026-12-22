"""Installer step: the not-on-PATH message names the fix (for the user and for Claude), and the shims quote the Python path for sh."""
import os, shlex, sys, tempfile, unittest, shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from installer import command  # noqa: E402
from installer.runner import DryRunner  # noqa: E402
from installer.steps import Context, Options, Status  # noqa: E402
from installer.ui import Ui  # noqa: E402


class PathMessage(unittest.TestCase):
    def setUp(self):
        t = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, t, True)
        self.legion, self.bin, self.claude = t / 'legion', t / 'bin dir', t / 'claude'
        self.legion.mkdir()
        (self.legion / 'python').write_text(Path(sys.executable).as_posix() + '\n', encoding='utf-8')

    def message(self, path):
        env = {'LEGION_HOME': str(self.legion), 'LEGION_BIN': str(self.bin), 'CLAUDE_CONFIG_DIR': str(self.claude), 'PATH': path}
        ui = Ui(True, False, out=lambda s: None, read=lambda q: '')
        outcome = command.step_command(Context(ui, DryRunner(), env, Options(assume_yes=True, dry_run=False)))
        self.assertEqual(outcome.status, Status.DONE, outcome.message)
        return outcome.message

    def test_folder_missing_from_path_names_the_fix_for_the_user_and_claude(self):
        text = self.message(os.path.dirname(sys.executable))
        self.assertIn(f'Run {self.bin / "legion"} in a terminal.', text)
        self.assertIn('That folder is not on your PATH', text)  # the user's own terminal is what the fix is for
        if os.name == 'nt':
            self.assertIn('add it to your user Path in Windows Settings', text)
        else:
            self.assertIn(f'add `export PATH="{self.bin}:$PATH"` to your shell profile', text)

    def test_folder_on_path_says_type_legion(self):
        text = self.message(os.pathsep.join([str(self.bin), os.path.dirname(sys.executable)]))
        self.assertIn('Type `legion` in a new terminal', text)
        self.assertNotIn('needs it there too', text)


class ShimQuoting(unittest.TestCase):
    def exec_words(self, app, python):
        text = command.shims(Path(app), python)['legion']
        line = next(ln for ln in text.splitlines() if ' exec ' in ln)
        try:
            return shlex.split(line)  # the sh reading of the shim's exec line
        except ValueError as exc:
            self.fail(f'the shim line does not parse for sh ({exc}): {line[:120]}')

    def test_app_folder_with_an_apostrophe_reaches_pythonpath_intact(self):
        words = self.exec_words("/home/o'b/app", '/usr/bin/python3')
        self.assertEqual(words[0], "PYTHONPATH=/home/o'b/app")

    def test_python_path_with_an_apostrophe_reaches_exec_intact(self):  # the sh quote for ' is '\'' ; the code writes '''
        words = self.exec_words('/x/app', "/opt/it's/python3")
        self.assertEqual(words[2], "/opt/it's/python3")


if __name__ == '__main__':
    unittest.main()
