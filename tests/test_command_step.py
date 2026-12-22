"""Installer step: Legion's code copied to <LEGION_HOME>/app, a `legion` command in ~/.local/bin, agents applied."""
import json, os, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from installer import command  # noqa: E402
from installer.runner import DryRunner  # noqa: E402
from installer.steps import Context, Options, Status  # noqa: E402
from installer.ui import Ui  # noqa: E402


class CommandStep(unittest.TestCase):
    def setUp(self):
        t = Path(tempfile.mkdtemp())
        self.legion, self.bin, self.claude = t / 'legion home', t / 'bin dir', t / 'claude'
        self.legion.mkdir()
        (self.legion / 'python').write_text('C:/Py thon/python.exe\n', encoding='utf-8')
        self.env = {'LEGION_HOME': str(self.legion), 'LEGION_BIN': str(self.bin), 'CLAUDE_CONFIG_DIR': str(self.claude),
                    'PATH': str(self.bin)}

    def go(self, dry=False, env=None):
        ui = Ui(True, False, out=lambda s: None, read=lambda q: '')
        return command.step_command(Context(ui, DryRunner(), env or self.env, Options(assume_yes=True, dry_run=dry)))

    def test_first_run_then_nothing(self):
        o = self.go()
        self.assertEqual(o.status, Status.DONE, o.message)
        self.assertTrue((self.legion / 'app' / 'installer' / 'legion_cli.py').exists())
        self.assertTrue((self.legion / 'app' / 'agent-templates' / 'reviewer.md').exists())
        self.assertTrue((self.legion / 'app' / 'tools' / 'routing.py').exists())
        self.assertFalse(list((self.legion / 'app').rglob('__pycache__')))
        sh = (self.bin / 'legion').read_text(encoding='utf-8')
        self.assertIn("'C:/Py thon/python.exe' -B -c 'import sys; sys.path[0] == ", sh)  # never cwd first (3.9 has no -P)
        self.assertNotIn(' -P -B', sh)
        self.assertIn('PYTHONPATH=', sh)
        if os.name == 'nt':
            cmd = (self.bin / 'legion.cmd').read_text(encoding='utf-8')
            self.assertIn('"C:/Py thon/python.exe" -B -c "import sys; sys.path[0] == ', cmd)
        else:
            self.assertFalse((self.bin / 'legion.cmd').exists())  # .cmd is written on Windows only
        self.assertTrue((self.claude / 'agents' / 'legion-reviewer.md').exists())  # agents exist from the first session
        files = {p: p.stat().st_mtime_ns for p in self.legion.rglob('*') if p.is_file()}
        o2 = self.go()
        self.assertEqual(o2.status, Status.ALREADY, o2.message)
        self.assertEqual(files, {p: p.stat().st_mtime_ns for p in self.legion.rglob('*') if p.is_file()})

    def test_copy_records_the_plugin_version(self):
        self.go()
        version = json.loads((ROOT / '.claude-plugin' / 'plugin.json').read_text(encoding='utf-8'))['version']
        self.assertEqual((self.legion / 'app' / 'VERSION').read_text(encoding='utf-8').strip(), version)

    def test_missing_version_file_copies_again(self):
        self.go()
        (self.legion / 'app' / 'VERSION').unlink()
        self.assertEqual(self.go().status, Status.DONE)
        self.assertTrue((self.legion / 'app' / 'VERSION').exists())

    def test_dry_run_writes_nothing(self):
        o = self.go(dry=True)
        self.assertIn('Would', o.message)
        self.assertFalse((self.legion / 'app').exists())
        self.assertFalse(self.bin.exists())

    def test_not_on_path_says_full_path(self):
        o = self.go(env={**self.env, 'PATH': '/usr/bin'})
        self.assertIn(str(self.bin / 'legion'), o.message)

    def test_no_pin_is_a_problem(self):
        (self.legion / 'python').unlink()
        self.assertEqual(self.go().status, Status.FAILED)

    def test_no_plan_leaves_main_model_alone(self):
        self.claude.mkdir()
        (self.claude / 'settings.json').write_text('{"model": "claude-fable-5-2"}', encoding='utf-8')
        self.go()
        self.assertEqual(json.loads((self.claude / 'settings.json').read_text(encoding='utf-8')), {'model': 'claude-fable-5-2'})

    def test_agent_refresh_line_on_its_own_line(self):
        lines = self.go().message.split('\n')
        self.assertTrue(lines[0].endswith('to see or change your Legion settings.'), lines)
        self.assertTrue(lines[-1].startswith('Legion set up its helper agents'), lines)


class ShimQuoting(unittest.TestCase):
    def test_apostrophe_in_app_path(self):
        sh = command.shims(Path("/home/o'b/app"), '/usr/bin/python3')['legion']
        self.assertIn(r"PYTHONPATH='/home/o'\''b/app'", sh)


if __name__ == '__main__':
    unittest.main()
