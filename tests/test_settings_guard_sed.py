import json, os, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / 'hooks' / 'settings-guard.py'
ASK = 'Legion check:'
LEGION_NAME_ASK = "This command names LEGION_HOME"
BLOCK = 'Settings are changed only through'


class SedGuardTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / 'home'  # the hook's ~ and $HOME: a temp folder with a .legion inside
        self.legion = self.home / '.legion'
        self.project = Path(tmp.name) / 'project'
        self.legion.mkdir(parents=True)
        self.project.mkdir()

    def run_hook(self, tool, command):
        env = {k: v for k, v in os.environ.items() if k not in ('LEGION_HOME', 'CLAUDE_PLUGIN_DATA', 'CLAUDE_PLUGIN_ROOT')}
        env.update(HOME=str(self.home), USERPROFILE=str(self.home), LEGION_HOME=str(self.legion),
                   CLAUDE_PLUGIN_DATA=str(self.legion / 'data'), CLAUDE_PROJECT_DIR=str(self.project))
        payload = {'tool_name': tool, 'tool_input': {'command': command}, 'cwd': str(self.project),
                   'session_id': 'test-session'}
        return subprocess.run([sys.executable, '-B', str(HOOK)], input=json.dumps(payload).encode('utf-8'),
                              capture_output=True, env=env, timeout=60)

    def assert_allowed(self, command, tool='Bash'):
        result = self.run_hook(tool, command)
        self.assertEqual(result.returncode, 0, result.stderr.decode('utf-8', 'replace'))

    def assert_asks(self, command, tool='Bash'):
        result = self.run_hook(tool, command)
        err = result.stderr.decode('utf-8', 'replace')
        self.assertEqual(result.returncode, 2, err)
        self.assertIn(ASK, err)
        self.assertNotIn(BLOCK, err)

    def assert_blocked(self, command, tool='Bash'):
        result = self.run_hook(tool, command)
        err = result.stderr.decode('utf-8', 'replace')
        self.assertEqual(result.returncode, 2, err)
        self.assertIn(BLOCK, err)
        self.assertNotIn(ASK, err)


class SedPrintAllowedTest(SedGuardTest):
    def test_cd_then_sed_print_then_grep_chain_allowed(self):
        self.assert_allowed('cd /d/Projects/legion && sed -n 1,60p tests/x.py && grep -n "def run" tests/x.py | head -5')

    def test_quoted_sed_range_then_unquoted_range_allowed(self):
        self.assert_allowed("sed -n '150,262p' a.txt; sed -n 150,200p b.txt")

    def test_single_line_print_allowed(self):
        self.assert_allowed('sed -n 5p a.txt')

    def test_extended_flag_before_print_allowed(self):
        self.assert_allowed('sed -E -n 1,5p a.txt')

    def test_plain_print_without_quiet_flag_allowed(self):
        self.assert_allowed('sed 5p a.txt')

    def test_long_quiet_flag_print_allowed(self):
        self.assert_allowed('sed --quiet 1,5p a.txt')

    def test_quoted_last_line_print_alone_allowed(self):
        self.assert_allowed("sed -n '$p' a.txt")  # not a reader, yet nothing protected: no reason to stop it

    def test_print_range_in_legion_home_folder_read_only_allowed(self):
        self.assert_allowed('sed -n 1,5p $HOME/.legion/profile.json')


class SedNotReaderTest(SedGuardTest):
    def test_in_place_edit_then_legion_name_asks(self):
        self.assert_asks('sed -i 1d a.txt; grep -n LEGION_HOME tests/a.py')

    def test_in_place_edit_attached_suffix_then_legion_name_asks(self):
        self.assert_asks('sed -i.bak 1d a.txt; grep -n LEGION_HOME tests/a.py')

    def test_long_in_place_then_legion_name_asks(self):
        self.assert_asks('sed --in-place 1d a.txt; grep -n LEGION_HOME tests/a.py')

    def test_script_file_then_legion_name_asks(self):
        self.assert_asks('sed -f s.sed x; grep -n LEGION_HOME tests/a.py')

    def test_last_line_print_then_legion_name_asks(self):
        self.assert_asks("sed -n '$p' a.txt; grep -n LEGION_HOME tests/a.py")

    def test_substitution_then_legion_name_asks(self):
        self.assert_asks("sed -n 's/a/b/p' a.txt; grep -n LEGION_HOME tests/a.py")

    def test_print_range_then_legion_name_allowed(self):
        self.assert_allowed('sed -n 1,5p a.txt; grep -n LEGION_HOME tests/a.py')

    def test_in_place_edit_of_legion_profile_blocked(self):
        self.assert_blocked('sed -i 1d ~/.legion/profile.json')

    def test_write_command_into_legion_python_blocked(self):
        self.assert_blocked('sed -n 1w ~/.legion/python x')

    def test_write_inside_script_to_legion_python_blocked(self):
        self.assert_blocked("sed -n -e 1p -e 's/a/b/w ~/.legion/python' x")

    def test_script_file_redirect_into_legion_python_blocked(self):
        self.assert_blocked('sed -f s.sed x > ~/.legion/python')

    def test_last_line_print_then_copy_into_legion_python_blocked(self):
        self.assert_blocked("sed -n '$p' a.txt; cp a ~/.legion/python")

    def test_unquoted_last_line_print_then_copy_into_legion_python_blocked(self):
        self.assert_blocked('sed -n $p ~/.legion/x; cp a ~/.legion/python')

    def test_legion_name_ask_does_not_hide_later_block(self):
        self.assert_blocked('grep -n LEGION_HOME tests/a.py; cp a ~/.legion/python')

    def test_newline_write_command_in_sed_script_blocked(self):
        self.assert_blocked("sed -n '1p\nw ~/.legion/python' x")

    def test_newline_execute_command_in_sed_script_blocked(self):
        self.assert_blocked("sed -n -e '1p\ne cp evil ~/.legion/python' x")

    def test_space_separated_write_in_double_quoted_sed_script_blocked(self):
        self.assert_blocked('sed -n "1p w ~/.legion/python" x')

    def test_powershell_newline_write_command_in_sed_script_blocked(self):
        self.assert_blocked("sed -n '1p\nw ~/.legion/python' x", tool='PowerShell')

    def test_powershell_newline_execute_command_in_sed_script_blocked(self):
        self.assert_blocked("sed -n -e '1p\ne cp evil ~/.legion/python' x", tool='PowerShell')

    def test_powershell_space_separated_write_in_double_quoted_sed_script_blocked(self):
        self.assert_blocked('sed -n "1p w ~/.legion/python" x', tool='PowerShell')


class LegionHomeNameTest(SedGuardTest):
    def test_variable_reference_in_cp_blocked(self):
        self.assert_blocked('cp a $LEGION_HOME/python')

    def test_braced_variable_reference_in_quotes_blocked(self):
        self.assert_blocked('cp a "${LEGION_HOME}/python"')

    def test_powershell_env_variable_reference_blocked(self):
        self.assert_blocked(r'Set-Content $env:LEGION_HOME\python x', tool='PowerShell')

    def test_bare_name_in_python_run_chain_asks(self):
        self.assert_asks('python -m unittest x; grep -n LEGION_HOME tests/a.py')

    def test_bare_name_in_quoted_search_pattern_allowed(self):
        self.assert_allowed('grep -rn "LEGION_BIN\\|LEGION_HOME" tests/*.py | head -20')


if __name__ == '__main__':
    unittest.main()
