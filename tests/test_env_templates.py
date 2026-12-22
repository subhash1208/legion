"""secret-path-guard: .env templates (.example, .sample, .template) stay readable and writable; real .env files stay blocked."""
import json, os, subprocess, sys, tempfile, unittest
from pathlib import Path

HOOK = Path(__file__).resolve().parents[1] / 'hooks' / 'secret-path-guard.py'
LIVE_KEY = 'sk-' + 'a' * 32  # built by concatenation so this file holds no key-shaped literal
TEMPLATES = ('.env.example', '.env.sample', 'x/.env.template', 'app/.env.production.example', 'APP/.ENV.Example')
REAL = ('.env', '.env.local', '.env.example.local', '.env.example/../.env', 'x\\.env.example\\..\\.env',
        '.env:.example', 'app/.env.template.local')


def run(tool, tool_input, cwd):
    payload = {'hook_event_name': 'PreToolUse', 'tool_name': tool, 'tool_input': tool_input, 'cwd': cwd}
    return subprocess.run([sys.executable, '-B', str(HOOK)], input=json.dumps(payload).encode(), capture_output=True,
                          timeout=60, env={**os.environ, 'CLAUDE_PROJECT_DIR': cwd, 'LEGION_HOME': cwd + '/legion-home'})


def allowed(result):
    return result.returncode == 0 and result.stdout == b''


def blocked(result):
    return result.returncode == 2 and b'Legion check:' not in result.stderr and result.stdout == b'' and result.stderr.strip()


class EnvTemplates(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = cls.tmp.name

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_read_and_write_templates_allowed(self):
        for name in TEMPLATES:
            with self.subTest(name=name):
                self.assertTrue(allowed(run('Read', {'file_path': name}, self.dir)))
                self.assertTrue(allowed(run('Write', {'file_path': name, 'content': 'API_KEY=<your key>\n'}, self.dir)))

    def test_real_env_files_blocked_for_read_and_write(self):
        for name in REAL:
            with self.subTest(name=name):
                self.assertTrue(blocked(run('Read', {'file_path': name}, self.dir)))
                self.assertTrue(blocked(run('Write', {'file_path': name, 'content': 'A=1\n'}, self.dir)))

    def test_shell_read_of_template_allowed(self):
        for command in ('cat .env.example', 'type .env.sample', 'head -n 5 .env.template', 'cat .env.production.example'):
            with self.subTest(command=command):
                self.assertTrue(allowed(run('Bash', {'command': command}, self.dir)))
        self.assertTrue(allowed(run('PowerShell', {'command': 'Get-Content .env.template'}, self.dir)))

    def test_shell_read_naming_a_real_env_blocked(self):
        for command in ('cat .env.example .env', 'cat .env', 'cat .env.example; cat .env', 'cat .env.example.local',
                        'cat .env.example/../.env', 'type .env:.example', 'cat .env.example | tail -n1 .env',
                        'cat .env.example"".local'):
            with self.subTest(command=command):
                self.assertTrue(blocked(run('Bash', {'command': command}, self.dir)))

    def test_grep_glob_naming_a_real_env_blocked(self):
        for glob in ('.env.local,.env.example', '.env.production .env.example', '.env .env.example', '*.txt .env.local',
                     '{.env,.env.example}'):
            with self.subTest(glob=glob):
                self.assertTrue(blocked(run('Grep', {'pattern': 'x', 'glob': glob}, self.dir)))

    def test_grep_and_glob_naming_a_template_allowed(self):
        self.assertTrue(allowed(run('Grep', {'pattern': 'x', 'glob': '.env.example'}, self.dir)))
        self.assertTrue(allowed(run('Grep', {'pattern': 'x', 'glob': '.env.example,.env.sample'}, self.dir)))
        self.assertTrue(allowed(run('Grep', {'pattern': 'x', 'glob': '*.{ts,tsx}'}, self.dir)))
        self.assertTrue(allowed(run('Glob', {'pattern': '.env.example'}, self.dir)))

    def test_grep_brace_glob_naming_a_secret_file_blocked(self):
        for glob in ('secrets-{dev,prod}.json', 'service-account-{dev,prod}.json', 'credentials-{dev,prod}.json'):
            with self.subTest(glob=glob):
                self.assertTrue(blocked(run('Grep', {'pattern': 'x', 'glob': glob}, self.dir)))

    def test_grep_include_naming_a_real_env_blocked(self):
        self.assertTrue(blocked(run('Grep', {'pattern': 'x', 'include': '.env.local'}, self.dir)))
        self.assertTrue(allowed(run('Grep', {'pattern': 'x', 'include': '.env.example'}, self.dir)))

    def test_powershell_backtick_name_blocked(self):
        self.assertTrue(blocked(run('PowerShell', {'command': 'Get-Content .env.example`.local'}, self.dir)))

    def test_live_key_in_template_still_blocked(self):
        for name in ('.env.example', '.env.sample'):
            with self.subTest(name=name):
                self.assertTrue(blocked(run('Write', {'file_path': name, 'content': 'API_KEY=' + LIVE_KEY + '\n'}, self.dir)))
        self.assertTrue(blocked(run('Edit', {'file_path': '.env.example', 'new_string': 'K=' + LIVE_KEY}, self.dir)))
        self.assertTrue(blocked(run('Bash', {'command': 'echo K=' + LIVE_KEY + ' > .env.example'}, self.dir)))


if __name__ == '__main__':
    unittest.main()
