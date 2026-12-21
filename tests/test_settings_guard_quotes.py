import json, os, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / 'hooks' / 'settings-guard.py'
ASK = 'Legion check:'


class QuoteGuardTest(unittest.TestCase):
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

    def assert_allowed(self, tool, command):
        result = self.run_hook(tool, command)
        self.assertEqual(result.returncode, 0, result.stderr.decode('utf-8', 'replace'))

    def assert_blocked(self, tool, command):
        result = self.run_hook(tool, command)
        err = result.stderr.decode('utf-8', 'replace')
        self.assertEqual(result.returncode, 2, err)
        self.assertIn('BLOCKED', err)
        self.assertNotIn(ASK, err)


class QuotedBashAllowedTest(QuoteGuardTest):
    def test_mask_quoted_glob_and_pipe_chars_in_double_quotes_allowed(self):
        self.assert_allowed('Bash', 'python x | grep -E "(a|.*)"')

    def test_mask_quoted_glob_and_pipe_chars_in_single_quotes_allowed(self):
        self.assert_allowed('Bash', "python x | grep -E '(a|.*)'")

    def test_pin_cd_quoted_drive_path_pipeline_allowed(self):
        self.assert_allowed('Bash', 'cd "D:/Work/app" && python -m unittest tests.test_busy -v 2>&1 | '
                                    'grep -E "^(FAIL|ERROR|test_|.*\\.\\.\\. )" | head -80')

    def test_read_only_quoted_legion_home_name_in_grep_allowed(self):
        self.assert_allowed('Bash', 'grep -rn "LEGION_BIN\\|LEGION_HOME" tests/*.py | head -20')

    def test_read_only_plain_home_variable_allowed(self):
        self.assert_allowed('Bash', 'ls $HOME/.legion/installed.json')

    def test_read_only_braced_home_variable_in_quotes_allowed(self):
        self.assert_allowed('Bash', 'cat "${HOME}/.legion/profile.json"')

    def test_read_only_separator_inside_quotes_is_not_a_command_break_allowed(self):
        self.assert_allowed('Bash', r'cat "a; cp x ~/.legion/python"')

    def test_read_only_hash_inside_word_is_not_a_comment_allowed(self):
        self.assert_allowed('Bash', 'cat a#b ~/.legion/python')


class QuotedBashBlockedTest(QuoteGuardTest):
    def test_glob_outside_quotes_under_home_reaches_legion_blocked(self):
        self.assert_blocked('Bash', 'cp a ~/.le*/python')

    def test_glob_after_quoted_home_variable_reaches_legion_blocked(self):
        self.assert_blocked('Bash', 'cp a "$HOME"/.le*/python')

    def test_glob_from_command_substitution_reaches_legion_blocked(self):
        self.assert_blocked('Bash', 'cp a $(echo ~)/.le*/python')

    def test_escaped_double_quote_hides_no_command_blocked(self):
        self.assert_blocked('Bash', r'echo a\"; rm ~/.legion/python; echo \"')

    def test_escaped_single_quote_hides_no_command_blocked(self):
        self.assert_blocked('Bash', r"echo a\'; rm ~/.legion/python; echo \'")

    def test_redirect_to_home_variable_legion_blocked(self):
        self.assert_blocked('Bash', 'cat x > $HOME/.legion/python')

    def test_variable_in_command_position_before_legion_write_blocked(self):
        self.assert_blocked('Bash', '$X/cat a; cp a ~/.legion/python')

    def test_unclosed_quote_does_not_hide_legion_write_blocked(self):
        self.assert_blocked('Bash', 'cat a; cp x ~/.legion/python; echo "')


class QuotedPowerShellBlockedTest(QuoteGuardTest):
    def test_glob_in_double_quotes_reaches_legion_blocked(self):
        self.assert_blocked('PowerShell', 'Set-Content "~/.le*/python" x')

    def test_wildcard_name_in_quoted_home_variable_blocked(self):
        self.assert_blocked('PowerShell', 'Copy-Item a "$HOME/.l?gion/python"')

    def test_glob_in_single_quotes_reaches_legion_blocked(self):
        self.assert_blocked('PowerShell', "Set-Content '~/.le*/python' x")

    def test_star_glob_over_home_children_reaches_legion_blocked(self):
        self.assert_blocked('PowerShell', 'Set-Content "~/*/python" x')

    def test_literal_legion_name_in_single_quotes_blocked(self):
        self.assert_blocked('PowerShell', "Set-Content '~/.legion/python' x")


class ReviewerBypassBlockedTest(QuoteGuardTest):
    def test_bash_newline_comment_hides_cp_into_legion_blocked(self):
        self.assert_blocked('Bash', "cat a #'\ncp evil ~/.legion/python\ncat b #'")

    def test_monitor_newline_comment_hides_cp_into_legion_blocked(self):
        self.assert_blocked('Monitor', "cat a #'\ncp evil ~/.legion/python\ncat b #'")

    def test_bash_escaped_single_quote_glob_rm_blocked(self):
        self.assert_blocked('Bash', r"rm \' ~/.le*/python \'")

    def test_monitor_escaped_single_quote_glob_rm_blocked(self):
        self.assert_blocked('Monitor', r"rm \' ~/.le*/python \'")

    def test_bash_escaped_double_quote_glob_rm_blocked(self):
        self.assert_blocked('Bash', r'rm \" ~/.le*/python \"')

    def test_bash_escaped_single_quote_glob_cp_blocked(self):
        self.assert_blocked('Bash', r"cp evil \' ~/.l?gion/python \'")

    def test_bash_newline_comment_hides_glob_cp_blocked(self):
        self.assert_blocked('Bash', "cp x y #'\ncp evil ~/.le*/python #'")

    def test_bash_newline_inside_comment_hides_glob_cp_blocked(self):
        self.assert_blocked('Bash', "echo #'\ncp evil ~/.le*/python\n#'")

    def test_powershell_newline_comment_hides_remove_item_blocked(self):
        self.assert_blocked('PowerShell', "cat a #'\nRemove-Item ~/.legion/security.json\ncat b #'")

    def test_powershell_curly_double_quotes_hide_set_content_blocked(self):
        self.assert_blocked('PowerShell', 'cat "a”; Set-Content ~/.legion/security.json x; “b"')

    def test_powershell_curly_single_quotes_hide_remove_item_blocked(self):
        self.assert_blocked('PowerShell', "cat 'a’; Remove-Item ~/.legion/security.json; ‘b'")

    def test_powershell_carriage_return_separator_hides_remove_item_blocked(self):
        self.assert_blocked('PowerShell', 'cat a\rRemove-Item ~/.legion/python')


if __name__ == '__main__':
    unittest.main()
