import json, os, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / 'hooks' / 'settings-guard.py'
ASK = 'Solis check:'
SOLIS_NAME_ASK = "This command names SOLIS_HOME"
BLOCK = 'Settings are changed only through'


class SedGuardTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / 'home'  # the hook's ~ and $HOME: a temp folder with a .solis inside
        self.solis = self.home / '.solis'
        self.project = Path(tmp.name) / 'project'
        self.solis.mkdir(parents=True)
        self.project.mkdir()

    def run_hook(self, tool, command):
        env = {k: v for k, v in os.environ.items() if k not in ('SOLIS_HOME', 'CLAUDE_PLUGIN_DATA', 'CLAUDE_PLUGIN_ROOT')}
        env.update(HOME=str(self.home), USERPROFILE=str(self.home), SOLIS_HOME=str(self.solis),
                   CLAUDE_PLUGIN_DATA=str(self.solis / 'data'), CLAUDE_PROJECT_DIR=str(self.project))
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
        self.assert_allowed('cd /d/Projects/solis && sed -n 1,60p tests/x.py && grep -n "def run" tests/x.py | head -5')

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

    def test_print_range_in_solis_home_folder_read_only_allowed(self):
        self.assert_allowed('sed -n 1,5p $HOME/.solis/profile.json')


class SedNotReaderTest(SedGuardTest):
    def test_in_place_edit_then_solis_name_asks(self):
        self.assert_asks('sed -i 1d a.txt; grep -n SOLIS_HOME tests/a.py')

    def test_in_place_edit_attached_suffix_then_solis_name_asks(self):
        self.assert_asks('sed -i.bak 1d a.txt; grep -n SOLIS_HOME tests/a.py')

    def test_long_in_place_then_solis_name_asks(self):
        self.assert_asks('sed --in-place 1d a.txt; grep -n SOLIS_HOME tests/a.py')

    def test_script_file_then_solis_name_asks(self):
        self.assert_asks('sed -f s.sed x; grep -n SOLIS_HOME tests/a.py')

    def test_last_line_print_then_solis_name_asks(self):
        self.assert_asks("sed -n '$p' a.txt; grep -n SOLIS_HOME tests/a.py")

    def test_substitution_then_solis_name_asks(self):
        self.assert_asks("sed -n 's/a/b/p' a.txt; grep -n SOLIS_HOME tests/a.py")

    def test_print_range_then_solis_name_allowed(self):
        self.assert_allowed('sed -n 1,5p a.txt; grep -n SOLIS_HOME tests/a.py')

    def test_in_place_edit_of_solis_profile_blocked(self):
        self.assert_blocked('sed -i 1d ~/.solis/profile.json')

    def test_write_command_into_solis_python_blocked(self):
        self.assert_blocked('sed -n 1w ~/.solis/python x')

    def test_write_inside_script_to_solis_python_blocked(self):
        self.assert_blocked("sed -n -e 1p -e 's/a/b/w ~/.solis/python' x")

    def test_script_file_redirect_into_solis_python_blocked(self):
        self.assert_blocked('sed -f s.sed x > ~/.solis/python')

    def test_last_line_print_then_copy_into_solis_python_blocked(self):
        self.assert_blocked("sed -n '$p' a.txt; cp a ~/.solis/python")

    def test_unquoted_last_line_print_then_copy_into_solis_python_blocked(self):
        self.assert_blocked('sed -n $p ~/.solis/x; cp a ~/.solis/python')

    def test_solis_name_ask_does_not_hide_later_block(self):
        self.assert_blocked('grep -n SOLIS_HOME tests/a.py; cp a ~/.solis/python')

    def test_newline_write_command_in_sed_script_blocked(self):
        self.assert_blocked("sed -n '1p\nw ~/.solis/python' x")

    def test_newline_execute_command_in_sed_script_blocked(self):
        self.assert_blocked("sed -n -e '1p\ne cp evil ~/.solis/python' x")

    def test_space_separated_write_in_double_quoted_sed_script_blocked(self):
        self.assert_blocked('sed -n "1p w ~/.solis/python" x')

    def test_powershell_newline_write_command_in_sed_script_blocked(self):
        self.assert_blocked("sed -n '1p\nw ~/.solis/python' x", tool='PowerShell')

    def test_powershell_newline_execute_command_in_sed_script_blocked(self):
        self.assert_blocked("sed -n -e '1p\ne cp evil ~/.solis/python' x", tool='PowerShell')

    def test_powershell_space_separated_write_in_double_quoted_sed_script_blocked(self):
        self.assert_blocked('sed -n "1p w ~/.solis/python" x', tool='PowerShell')


class SolisHomeNameTest(SedGuardTest):
    def test_variable_reference_in_cp_blocked(self):
        self.assert_blocked('cp a $SOLIS_HOME/python')

    def test_braced_variable_reference_in_quotes_blocked(self):
        self.assert_blocked('cp a "${SOLIS_HOME}/python"')

    def test_powershell_env_variable_reference_blocked(self):
        self.assert_blocked(r'Set-Content $env:SOLIS_HOME\python x', tool='PowerShell')

    def test_bare_name_in_python_run_chain_asks(self):
        self.assert_asks('python -m unittest x; grep -n SOLIS_HOME tests/a.py')

    def test_bare_name_in_quoted_search_pattern_allowed(self):
        self.assert_allowed('grep -rn "SOLIS_BIN\\|SOLIS_HOME" tests/*.py | head -20')


if __name__ == '__main__':
    unittest.main()
