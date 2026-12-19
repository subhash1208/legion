"""Windows path spellings that name the same file: NTFS stream suffixes and trailing dots or spaces."""
import json, os, subprocess, sys, tempfile, unittest
from pathlib import Path

HOOK = Path(__file__).resolve().parents[1] / 'hooks' / 'secret-path-guard.py'


def run(tool, **tool_input):
    payload = {'hook_event_name': 'PreToolUse', 'tool_name': tool, 'tool_input': tool_input, 'cwd': os.getcwd()}
    return subprocess.run([sys.executable, '-B', str(HOOK)], input=json.dumps(payload).encode(),
                          capture_output=True, timeout=60,
                          env={**os.environ, 'LEGION_HOME': tempfile.mkdtemp(prefix='legion-ask-test-')})


class WindowsSpellings(unittest.TestCase):
    def test_stream_and_trailing_forms_are_protected(self):
        for path in ('.env::$DATA', 'app\\.env:hidden', 'app/.env.', '.env ', 'a\\server.pem::$DATA',
                     'C:\\Users\\u\\.ssh\\id_ed25519:x', 'gcp-credentials.json::$DATA', 'secrets\\a.txt.'):
            with self.subTest(path=path):
                result = run('Read', file_path=path)
                decided = result.returncode == 2 or b'"ask"' in result.stdout
                self.assertTrue(decided, (result.returncode, result.stdout, result.stderr))

    def test_env_stream_blocks(self):
        self.assertEqual(run('Read', file_path='app\\.env::$DATA').returncode, 2)

    def test_ordinary_files_allowed(self):
        for path in ('notes.md::$DATA', 'C:\\x\\a.py', 'src\\env.d.ts', 'docs\\v1.0.'):
            with self.subTest(path=path):
                result = run('Read', file_path=path)
                self.assertEqual((result.returncode, result.stdout), (0, b''), result.stderr)


if __name__ == '__main__':
    unittest.main()
