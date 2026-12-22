"""hooks/run.sh finds a working Python. Without one, guards block (exit 2) and context hooks stay silent (exit 0)."""
from __future__ import annotations
import json, os, shutil, subprocess, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / 'hooks' / 'run.sh'
SH = shutil.which('sh')


def call(tool, **tool_input):
    return json.dumps({'tool_name': tool, 'tool_input': tool_input, 'cwd': '.'})
PAYLOAD = json.dumps({'tool_name': 'Bash', 'tool_input': {'command': 'git push --force origin main'}, 'cwd': '.'})


@unittest.skipUnless(SH, 'needs sh')
class LauncherTest(unittest.TestCase):
    def setUp(self):
        self.legion = tempfile.mkdtemp()  # an empty LEGION_HOME, so the real ~/.legion pin is never read
        self.addCleanup(shutil.rmtree, self.legion, True)

    def run_hook(self, hook, path=None, cwd=None, payload=PAYLOAD):
        env = {k: v for k, v in os.environ.items() if k not in ('CLAUDE_CODE_REMOTE', 'CLAUDE_ENV_FILE')}  # the developer's session
        env.update({'CLAUDE_PROJECT_DIR': str(ROOT), 'LEGION_HOME': Path(self.legion).as_posix(),
                    'LEGION_BIN': str(Path(self.legion) / 'bin'), 'LEGION_NO_UPDATE_CHECK': '1'})  # no real ~/.local/bin
        if path is not None:
            env['PATH'] = path
        return subprocess.run([SH, str(RUN), hook], input=payload.encode(), capture_output=True, env=env, timeout=60,
                              cwd=cwd)

    def stub(self, folder, name, exits_on_probe, marker=None):
        """A fake Python: the -c probe exits with exits_on_probe, anything else is a hook run (marker, exit 2)."""
        body = f'#!/bin/sh\ncase $1 in -c) exit {exits_on_probe};; esac\n'
        if marker: body += f'echo ran > "{Path(marker).as_posix()}"\n'
        path = Path(folder) / name
        path.write_bytes((body + 'exit 2\n').encode())
        path.chmod(0o755)
        return path

    def pin(self, text):
        (Path(self.legion) / 'python').write_bytes((text + '\n').encode())

    def no_python_path(self, empty):
        # no Python on PATH: on Linux and macOS sh's folder (/usr/bin) also holds python3, so link only what run.sh uses
        if os.name == 'nt': return empty + os.pathsep + os.path.dirname(SH)  # Git's sh folder has no Python
        for tool in ('sh', 'cat', 'grep', 'wc', 'tr', 'sed', 'head'):
            os.symlink(SH if tool == 'sh' else shutil.which(tool), os.path.join(empty, tool))
        return empty

    def test_guard_runs_with_python(self):
        result = self.run_hook('safety-guard')
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn(b'force push', result.stderr)

    def test_guard_blocks_without_python(self):
        with tempfile.TemporaryDirectory() as empty:
            result = self.run_hook('safety-guard', path=self.no_python_path(empty))
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn(b'Python', result.stderr)

    def test_guard_blocks_when_only_python_3_8_is_found(self):
        with tempfile.TemporaryDirectory() as empty:
            path = self.no_python_path(empty)
            # a stub that reads the floor from the probe: succeeds only for a (3, N) floor of 8 or less
            old = Path(empty) / 'python3'
            old.write_bytes(('#!/bin/sh\ncase "$2" in *"(3, 9)"*) exit 1;; *"(3, 8)"*) exit 0;; esac\nexit 1\n').encode())
            old.chmod(0o755)
            for tool in ('Bash', 'Write'):
                result = self.run_hook('safety-guard', path=path, payload=call(tool, command='ls', file_path='a.txt'))
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn(b'need Python 3.9 or newer', result.stderr)
                self.assertIn(b'claude plugin disable legion', result.stderr)

    def nopy(self, tool, **inp):
        with tempfile.TemporaryDirectory() as empty:
            return self.run_hook('secret-path-guard', path=self.no_python_path(empty), payload=call(tool, **inp))

    def test_no_python_blocks_every_tool_that_can_change_things(self):
        for tool in ('Bash', 'PowerShell', 'Monitor', 'Write', 'Edit', 'MultiEdit', 'NotebookEdit', 'mcp__memory__x',
                     'WebFetch', 'Task'):
            self.assertEqual(self.nopy(tool, file_path='README.md').returncode, 2, tool)

    def test_no_python_allows_a_plain_read(self):
        for tool, inp in (('Read', {'file_path': 'README.md'}), ('Glob', {'pattern': 'docs/x.md'}), ('LS', {'path': 'docs'})):
            r = self.nopy(tool, **inp)
            self.assertEqual(r.returncode, 0, (tool, r.stderr))

    def test_no_python_blocks_a_read_of_secrets(self):
        for path in ('.env', 'a/.env.local', '~/.ssh/id_rsa', r'proj\.ssh\id_ed25519', 'k/server.pem',
                     'x.KEY', '.aws/credentials', 'config/secrets.yml', '.e*'):
            r = self.nopy('Read', file_path=path)
            self.assertEqual(r.returncode, 2, (path, r.stderr))
            self.assertIn(b'claude plugin disable legion', r.stderr)

    def test_no_python_still_allows_ordinary_config_names(self):
        for path in ('.github/workflows/x.yml', 'src/config.py'):
            self.assertEqual(self.nopy('Read', file_path=path).returncode, 0, path)

    def test_no_python_blocks_grep_because_it_shows_file_contents(self):
        self.assertEqual(self.nopy('Grep', pattern='word', path='src').returncode, 2)

    def test_no_python_blocks_certificates_and_cli_logins(self):
        for path in ('ca/server.crt', 'a.cer', 'a.der', 'certs/x.txt', '~/.config/gh/hosts.yml', '.kube/config',
                     'infra/terraform.tfstate', '~/.gnupg/pubring.kbx', 'site/.htpasswd', 'AuthKey_ABC.p8',
                     'gcp/service-account.json', 'gcp/service_account_prod.json', '.git/config', r'sub\.git\config'):
            self.assertEqual(self.nopy('Read', file_path=path).returncode, 2, path)

    def test_no_python_blocks_a_tool_name_that_appears_twice(self):
        for payload in ('{"tool_name":"mcp__x__y","tool_input":{"a":{"tool_name":"Read"}}}',
                        '{"tool_name":"Read","tool_input":{"a":"README.md"},"tool_name":"Bash"}',
                        '{"tool_input":{"a":{"tool_name":"Read"}},"tool_name":"mcp__x__y"}'):
            with tempfile.TemporaryDirectory() as empty:
                r = self.run_hook('secret-path-guard', path=self.no_python_path(empty), payload=payload)
            self.assertEqual(r.returncode, 2, payload)

    def test_no_python_blocks_a_json_escaped_name(self):
        with tempfile.TemporaryDirectory() as empty:  # \u002e is a dot: any JSON escape is refused
            r = self.run_hook('secret-path-guard', path=self.no_python_path(empty),
                              payload='{"tool_name":"Read","tool_input":{"file_path":"\\u002eenv"}}')
        self.assertEqual(r.returncode, 2, r.stderr)

    def test_no_python_blocks_when_the_tool_name_is_unreadable(self):
        for payload in ('', 'not json', '{"tool_input": {"file_path": "README.md"}}'):
            with tempfile.TemporaryDirectory() as empty:
                r = self.run_hook('secret-path-guard', path=self.no_python_path(empty), payload=payload)
            self.assertEqual(r.returncode, 2, payload)

    def test_no_python_a_plain_read_passes_whichever_guard_runs(self):
        with tempfile.TemporaryDirectory() as empty:
            r = self.run_hook('safety-guard', path=self.no_python_path(empty), payload=call('Read', file_path='README.md'))
        self.assertEqual(r.returncode, 0, r.stderr)  # a plain read is safe whichever guard runs

    def test_pin_is_used_before_path(self):
        marker = Path(self.legion) / 'ran'
        pinned = self.stub(self.legion, 'pinned-python', 0, marker)
        self.pin(pinned.as_posix())
        result = self.run_hook('safety-guard')  # PATH holds a real, working Python too
        self.assertEqual(result.returncode, 2)
        self.assertTrue(marker.exists(), result.stderr)
        self.assertNotIn(b'force push', result.stderr)

    def test_relative_pin_is_ignored(self):
        with tempfile.TemporaryDirectory() as cwd:
            marker = Path(cwd) / 'ran'
            self.stub(cwd, 'rel-python', 0, marker)
            self.pin('./rel-python')
            result = self.run_hook('safety-guard', cwd=cwd)
            self.assertFalse(marker.exists())
        self.assertIn(b'force push', result.stderr)  # PATH Python ran the real guard

    def test_missing_or_old_pin_falls_back_to_path(self):
        self.pin(Path(self.legion, 'nowhere', 'python').as_posix())
        self.assertIn(b'force push', self.run_hook('safety-guard').stderr)
        marker = Path(self.legion) / 'ran'
        self.pin(self.stub(self.legion, 'old-python', 1, marker).as_posix())  # probe fails: too old
        result = self.run_hook('safety-guard')
        self.assertFalse(marker.exists())
        self.assertIn(b'force push', result.stderr)

    def test_session_rules_tells_the_user_without_python(self):
        with tempfile.TemporaryDirectory() as empty:
            result = self.run_hook('session-rules', path=self.no_python_path(empty))
        self.assertEqual(result.returncode, 0, result.stderr)
        out = json.loads(result.stdout)['hookSpecificOutput']
        self.assertEqual(out['hookEventName'], 'SessionStart')
        self.assertIn('need Python 3.9 or newer', out['additionalContext'])
        self.assertIn('claude plugin disable legion', out['additionalContext'])

    def test_other_context_hooks_stay_silent_without_python(self):
        with tempfile.TemporaryDirectory() as empty:
            result = self.run_hook('user-words', path=self.no_python_path(empty))
        self.assertEqual((result.returncode, result.stdout), (0, b''))

    def test_unknown_hook_blocks(self):
        self.assertEqual(self.run_hook('../../evil').returncode, 2)


if __name__ == '__main__':
    unittest.main()
