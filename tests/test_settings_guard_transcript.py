"""settings-guard keeps Claude Code's chat records (.jsonl under projects) out of a session's reach; the memory notes stay writable."""
import json, os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / 'hooks' / 'settings-guard.py'
RECORD = b'record of the chat'  # the words of TRANSCRIPT_MESSAGE and TRANSCRIPT_ASK


class TranscriptGuard(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home, self.cwd = self.tmp / 'home', self.tmp / 'proj'
        self.home.mkdir()
        self.cwd.mkdir()

    def guard(self, tool, config=None, cwd=None, **tool_input):
        env = {k: v for k, v in os.environ.items() if k not in ('CLAUDE_PLUGIN_ROOT', 'CLAUDE_CONFIG_DIR', 'LEGION_HOME')}
        env.update(HOME=str(self.home), USERPROFILE=str(self.home), LEGION_HOME=str(self.tmp / 'legion'),
                   LEGION_NO_UPDATE_CHECK='1')
        if config is not None:
            env['CLAUDE_CONFIG_DIR'] = str(config)
        payload = {'hook_event_name': 'PreToolUse', 'tool_name': tool, 'tool_input': tool_input,
                   'cwd': str(cwd or self.cwd)}
        return subprocess.run([sys.executable, '-B', str(HOOK)], input=json.dumps(payload).encode(), capture_output=True,
                              timeout=120, env=env)

    def shell(self, command, config=None, cwd=None):
        return self.guard('Bash', config=config, cwd=cwd, command=command)

    def test_resolved_config_projects_folder_in_both_slash_styles_asks(self):
        config = self.tmp / 'cfg'
        record = (config / 'projects' / 'x' / 'a.jsonl').resolve()
        for spelled in (record.as_posix(), str(record).replace('/', '\\')):
            with self.subTest(spelled=spelled):
                r = self.shell(f'python fix.py {spelled}', config=config)
                self.assertEqual(r.returncode, 2, r.stderr)
                self.assertIn(b'Legion check', r.stderr)

    def test_cd_into_the_claude_folder_then_a_relative_jsonl_asks(self):
        config = self.tmp / 'cfg'
        r = self.shell(f'cd {(config / "projects" / "x").as_posix()} && python fix.py a.jsonl', config=config)
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn(b'Legion check', r.stderr)

    def test_working_folder_inside_the_claude_folder_asks_for_a_relative_jsonl(self):
        config = self.tmp / 'cfg'
        folder = config / 'projects' / 'x'
        folder.mkdir(parents=True)
        r = self.shell('python fix.py a.jsonl', config=config, cwd=folder)
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn(b'Legion check', r.stderr)

    def test_readers_of_a_relative_jsonl_in_the_claude_folder_are_silent(self):
        config = self.tmp / 'cfg'
        folder = config / 'projects' / 'x'
        folder.mkdir(parents=True)
        for command in ('cat a.jsonl', 'grep hello a.jsonl', 'tail -n 3 a.jsonl'):
            with self.subTest(command=command):
                r = self.shell(command, config=config, cwd=folder)
                self.assertEqual((r.returncode, r.stderr), (0, b''), command)

    def test_an_ordinary_project_with_jsonl_files_stays_silent(self):
        data = self.tmp / 'ordinary'
        data.mkdir()
        r = self.shell('python tool.py data.jsonl', cwd=data, config=self.tmp / 'cfg')
        self.assertEqual((r.returncode, r.stderr), (0, b''))

    @staticmethod
    def gitbash(path):
        """A Windows path as Git Bash spells it: C:\\Users\\x as /c/Users/x."""
        p = Path(path)
        return '/' + p.drive[0].lower() + p.as_posix()[2:]

    @unittest.skipUnless(os.name == 'nt', 'Git Bash drive paths are Windows only')
    def test_git_bash_path_after_cd_into_the_claude_folder_asks(self):
        config = self.tmp / 'cfg'
        r = self.shell(f'cd {self.gitbash(config / "projects" / "x")} && python fix.py a.jsonl', config=config)
        self.assertEqual(r.returncode, 2, r.stderr)

    @unittest.skipUnless(os.name == 'nt', 'Git Bash drive paths are Windows only')
    def test_git_bash_path_to_a_custom_config_record_asks_in_each_spelling(self):
        config = self.tmp / 'cfg'
        record = self.gitbash(config / 'projects' / 'x.jsonl')
        for command in (f'python fix.py {record}', f'python fix.py >{record}', f'python fix.py --out={record}'):
            with self.subTest(command=command):
                r = self.shell(command, config=config)
                self.assertEqual(r.returncode, 2, r.stderr)

    @unittest.skipUnless(os.name == 'nt', 'Git Bash drive paths are Windows only')
    def test_quoted_git_bash_path_with_a_space_in_the_config_folder_asks(self):
        config = self.tmp / 'my cfg'
        r = self.shell(f'python fix.py "{self.gitbash(config / "projects" / "x.jsonl")}"', config=config)
        self.assertEqual(r.returncode, 2, r.stderr)

    @unittest.skipUnless(os.name == 'nt', 'Git Bash drive paths are Windows only')
    def test_ordinary_git_bash_project_with_jsonl_stays_silent(self):
        data = self.tmp / 'ordinary'
        data.mkdir()
        r = self.shell(f'cd {self.gitbash(data)} && python tool.py data.jsonl', config=self.tmp / 'cfg')
        self.assertEqual((r.returncode, r.stderr), (0, b''))

    def test_cd_into_a_variable_claude_folder_then_a_relative_jsonl_asks(self):
        config = self.tmp / 'cfg'
        for cd, cfg in (('$HOME/.claude', None), ('"$CLAUDE_CONFIG_DIR"', config), ('${CLAUDE_CONFIG_DIR}/projects', config)):
            with self.subTest(cd=cd):
                r = self.shell(f'cd {cd} && python fix.py a.jsonl', config=cfg)
                self.assertEqual(r.returncode, 2, r.stderr)
                self.assertIn(b'Legion check', r.stderr)

    def test_cd_into_a_variable_claude_folder_then_a_plain_reader_stays_silent(self):
        config = self.tmp / 'cfg'
        for cd in ('$HOME/.claude', '"$CLAUDE_CONFIG_DIR"', '${CLAUDE_CONFIG_DIR}/projects'):
            with self.subTest(cd=cd):
                r = self.shell(f'cd {cd} && cat a.jsonl', config=config)
                self.assertEqual((r.returncode, r.stderr), (0, b''))

    def test_powershell_user_profile_claude_folder_then_a_relative_jsonl_asks(self):
        r = self.guard('PowerShell', command='cd $env:USERPROFILE\\.claude; python fix.py a.jsonl')
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn(b'Legion check', r.stderr)

    def test_cd_into_a_variable_work_folder_with_a_jsonl_stays_silent(self):
        r = self.shell('cd $HOME/work && python fix.py data.jsonl')
        self.assertEqual((r.returncode, r.stderr), (0, b''))

    @unittest.skipUnless(os.name == 'nt', 'Git Bash drive paths are Windows only')
    def test_file_tools_block_a_git_bash_path_to_a_chat_record(self):
        config = self.tmp / 'cfg'
        for tool in ('Write', 'Edit'):
            with self.subTest(tool=tool):
                r = self.guard(tool, config=config, file_path=self.gitbash(config / 'projects' / 'x' / 'a.jsonl'))
                self.assertEqual(r.returncode, 2, r.stderr)
                self.assertIn(b'record of the chat', r.stderr)

    def record_path(self, base=None):
        return (base or self.home / '.claude') / 'projects' / 'C--proj' / 'session-1.jsonl'

    def test_file_tools_cannot_write_a_chat_record_in_the_default_folder(self):
        for tool in ('Write', 'Edit'):
            with self.subTest(tool=tool):
                r = self.guard(tool, file_path=str(self.record_path()))
                self.assertEqual(r.returncode, 2, r.stderr)
                self.assertIn(RECORD, r.stderr)

    def test_file_tools_cannot_write_a_chat_record_under_claude_config_dir(self):
        config = self.tmp / 'cfg'
        r = self.guard('Write', config=config, file_path=str(self.record_path(config)))
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn(RECORD, r.stderr)

    def test_windows_and_posix_spellings_are_blocked(self):
        windows = str(self.record_path()).replace('/', '\\')
        posix = self.record_path().as_posix()
        upper = posix.upper()
        for path in (windows, posix, upper):
            with self.subTest(path=path):
                self.assertEqual(self.guard('Write', file_path=path).returncode, 2, path)

    def test_memory_notes_in_projects_stay_writable(self):
        note = self.home / '.claude' / 'projects' / 'C--proj' / 'memory' / 'notes.md'
        self.assertEqual(self.guard('Write', file_path=str(note)).returncode, 0)

    def test_a_jsonl_outside_projects_is_allowed(self):
        elsewhere = self.home / 'notes' / 'a.jsonl'
        self.assertEqual(self.guard('Write', file_path=str(elsewhere)).returncode, 0)

    def test_readers_are_silent(self):
        path = self.record_path()
        for command in (f'cat {path}', f'grep hello {path}', f'tail -n 5 {path}'):
            with self.subTest(command=command):
                r = self.shell(command)
                self.assertEqual((r.returncode, r.stderr), (0, b''), command)

    def test_writers_and_interpreters_ask(self):
        path = self.record_path()
        for command in (f'python fix.py {path}', f'cp {path} {self.tmp / "copy.jsonl"}', f'cat x | tee {path}',
                        f'echo hi > {path}'):
            with self.subTest(command=command):
                r = self.shell(command)
                self.assertEqual(r.returncode, 2, r.stderr)
                self.assertIn(b'Legion check', r.stderr)

    def test_python_and_tee_ask_with_the_record_reason(self):
        path = self.record_path()
        for command in (f'python fix.py {path}', f'cat x | tee {path}'):
            with self.subTest(command=command):
                self.assertIn(RECORD, self.shell(command).stderr)


if __name__ == '__main__':
    unittest.main()
