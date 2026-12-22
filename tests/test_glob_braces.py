"""secret-path-guard: brace globs ({a,b}) are expanded and every name checked; huge expansions ask, quickly."""
import json, os, subprocess, sys, tempfile, time, unittest
from pathlib import Path

HOOK = Path(__file__).resolve().parents[1] / 'hooks' / 'secret-path-guard.py'
BLOCK_GLOBS = ('k8s/{secret,configmap}.yaml', 'app.{secret,public}.yaml', '{api-key,config}.yml', '*.{pem,key}',
               '.{env,npmrc}', 'secrets-{a,{b,c}}.json', '{.env.example,.env}')
ALLOW_GLOBS = ('.env.{example,sample}', '*.{ts,tsx}', '{src,lib}/**/*.ts')


def grep(glob, cwd):
    payload = {'hook_event_name': 'PreToolUse', 'tool_name': 'Grep', 'tool_input': {'pattern': 'x', 'glob': glob},
               'cwd': cwd}
    return subprocess.run([sys.executable, '-B', str(HOOK)], input=json.dumps(payload).encode(), capture_output=True,
                          timeout=60, env={**os.environ, 'CLAUDE_PROJECT_DIR': cwd, 'LEGION_HOME': cwd + '/legion-home'})


def verdict(result):
    if result.returncode == 0 and result.stdout == b'':
        return 'allow'
    if result.returncode == 2 and b'Legion check:' in result.stderr:
        return 'ask'
    return 'block' if result.returncode == 2 else 'error'


class BraceGlobs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = cls.tmp.name

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_brace_globs_naming_a_secret_blocked(self):
        for glob in BLOCK_GLOBS:
            with self.subTest(glob=glob):
                self.assertEqual(verdict(grep(glob, self.dir)), 'block')

    def test_brace_globs_naming_only_ordinary_files_allowed(self):
        for glob in ALLOW_GLOBS:
            with self.subTest(glob=glob):
                self.assertEqual(verdict(grep(glob, self.dir)), 'allow')

    def test_glob_expanding_past_the_name_cap_asks_quickly(self):
        glob = '{a,b}' * 9  # 2**9 = 512 names, over the 256 cap
        start = time.monotonic()
        self.assertEqual(verdict(grep(glob, self.dir)), 'ask')
        self.assertLess(time.monotonic() - start, 10)

    def test_bracket_class_that_can_spell_env_asks(self):
        for glob in ('.e[n{]v', '[{,]x'):
            with self.subTest(glob=glob):
                self.assertEqual(verdict(grep(glob, self.dir)), 'ask')

    def test_glob_tool_names_with_spaces_blocked(self):
        for pattern in ('GitHub CLI/hosts.yml', 'my secret plan.json'):
            with self.subTest(pattern=pattern):
                payload = {'hook_event_name': 'PreToolUse', 'tool_name': 'Glob', 'tool_input': {'pattern': pattern},
                           'cwd': self.dir}
                result = subprocess.run([sys.executable, '-B', str(HOOK)], input=json.dumps(payload).encode(),
                                        capture_output=True, timeout=60,
                                        env={**os.environ, 'CLAUDE_PROJECT_DIR': self.dir, 'LEGION_HOME': self.dir + '/legion-home'})
                self.assertEqual(verdict(result), 'block')

    def test_eight_two_way_groups_at_the_name_cap_answers_quickly(self):
        glob = '{a,b}' * 8  # 256 names, exactly the cap
        start = time.monotonic()
        self.assertEqual(verdict(grep(glob, self.dir)), 'allow')
        self.assertLess(time.monotonic() - start, 10)

    def test_one_group_of_230_alternatives_answers_quickly(self):
        glob = '{' + ','.join(['x'] * 230) + '}'  # 230 names, within every limit
        start = time.monotonic()
        self.assertEqual(verdict(grep(glob, self.dir)), 'allow')
        self.assertLess(time.monotonic() - start, 10)

    def test_glob_with_over_32_brace_groups_asks_quickly(self):
        glob = '{a}' * 33
        start = time.monotonic()
        self.assertEqual(verdict(grep(glob, self.dir)), 'ask')
        self.assertLess(time.monotonic() - start, 10)


if __name__ == '__main__':
    unittest.main()
