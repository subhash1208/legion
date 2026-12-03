import io, json, os, subprocess, sys, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from engine import run_cli, state

HOOK = Path(__file__).resolve().parents[1] / 'hooks' / 'run-guard.py'


class RunGuard(unittest.TestCase):
    def setUp(self):
        self.project = Path(tempfile.mkdtemp()) / 'my project'
        self.project.mkdir()

    def cli(self, *argv):
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            return run_cli.main(list(argv), env={'CLAUDE_PROJECT_DIR': str(self.project)})

    def run_(self, tool, **tool_input):
        payload = {'hook_event_name': 'PreToolUse', 'tool_name': tool, 'tool_input': tool_input, 'cwd': str(self.project)}
        env = {k: v for k, v in os.environ.items() if k != 'CLAUDE_PROJECT_DIR'}
        return subprocess.run([sys.executable, '-B', str(HOOK)], input=json.dumps(payload).encode(),
                              capture_output=True, timeout=60, env=env)

    def blocked(self, r, text=''):
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn(text, r.stderr.decode())
        self.assertNotIn('Traceback', r.stderr.decode())

    def allowed(self, r):
        self.assertEqual((r.returncode, r.stdout), (0, b''), r.stderr)

    def test_r1_blocked_without_approval_with_message(self):
        r = self.run_('Bash', command='vercel deploy --prod')
        self.blocked(r, 'This would deploy. Ask the user first')
        self.assertIn('legion run approve deploy --said', r.stderr.decode())
        self.blocked(self.run_('PowerShell', command='terraform destroy'), "can't be undone")
        self.blocked(self.run_('mcp__v__buy_domain', domain='a.com'), 'spend money')

    def test_r1_allowed_after_approval(self):
        self.cli('approve', 'deploy', '--said=yes, ship it')
        self.allowed(self.run_('Bash', command='vercel deploy --prod'))
        self.blocked(self.run_('Bash', command='terraform destroy'))  # a different kind
        self.blocked(self.run_('Bash', command='terraform apply && terraform destroy'))  # both parts are checked
        self.allowed(self.run_('Bash', command='terraform plan'))

    def test_approval_in_a_run_ends_with_the_stage(self):
        self.assertEqual(self.cli('start', '--work-type', 'bugfix', '--request', 'x'), 0)
        self.cli('next')
        stage = state.load(self.project)['current']
        self.cli('approve', 'deploy', '--said', 'yes')
        self.assertEqual(state.load(self.project)['approvals'][0]['stage'], stage)
        self.allowed(self.run_('Bash', command='npm publish'))
        run = state.load(self.project)
        run['current'] = 'somewhere-else'
        state.save(self.project, run)
        self.blocked(self.run_('Bash', command='npm publish'))

    def test_broken_state_is_no_approval(self):
        (self.project / '.legion').mkdir()
        (self.project / '.legion' / 'state.yaml').write_text('{{ not yaml', encoding='utf-8')
        self.blocked(self.run_('Bash', command='npm publish'), 'This would deploy')

    def test_r2_file_tools(self):
        for tool, key in (('Write', 'file_path'), ('Edit', 'file_path'), ('MultiEdit', 'file_path'), ('NotebookEdit', 'notebook_path')):
            for path in ('.legion/state.yaml', 'C:\\p\\.legion\\state.yaml', '/a/.LEGION/State.yaml', 'x/.legion/state.yaml.'):
                with self.subTest(tool=tool, path=path):
                    self.blocked(self.run_(tool, **{key: path}), 'legion run')
        self.allowed(self.run_('Write', file_path='.legion/runs/old.yaml'))
        self.allowed(self.run_('Write', file_path='state.yaml'))
        self.allowed(self.run_('Read', file_path='.legion/state.yaml'))

    def test_r3_shell_writes(self):
        for tool, c in (('Bash', 'echo x > .legion/state.yaml'), ('Bash', 'echo x >> ".legion/state.yaml"'),
                        ('Bash', 'cat a | tee .legion/state.yaml'), ('Bash', 'cp a .legion/state.yaml'),
                        ('Bash', 'mv a .legion/state.yaml'), ('Bash', "sed -i 's/a/b/' .legion/state.yaml"),
                        ('PowerShell', 'Set-Content .legion\\state.yaml x'), ('PowerShell', 'Out-File .legion\\state.yaml'),
                        ('Bash', 'cd .legion && echo x > state.yaml'), ('Bash', 'legion run status && echo x > .legion/state.yaml')):
            with self.subTest(c=c):
                self.blocked(self.run_(tool, command=c), 'legion run')

    def test_reading_and_legion_run_allowed(self):
        self.allowed(self.run_('Bash', command='cat .legion/state.yaml'))
        self.allowed(self.run_('Bash', command='cd .legion && cat state.yaml 2>&1'))
        self.allowed(self.run_('Bash', command='legion run done design'))
        self.allowed(self.run_('Bash', command='legion run approve deploy --said "yes, terraform apply it"'))

    def test_compound_with_legion_run_still_classified(self):
        self.blocked(self.run_('Bash', command='legion run status && terraform apply'), 'This would deploy')

    def test_approve_input_checks_and_start_after_approve(self):
        self.assertEqual(self.cli('approve', 'party', '--said', 'yes'), 2)
        self.assertEqual(self.cli('approve', 'deploy', '--said', '  '), 2)
        self.assertEqual(self.cli('approve', 'deploy'), 2)
        self.assertEqual(self.cli('approve', 'spend', '--said', 'ok, 5 dollars'), 0)
        self.assertEqual(self.cli('status'), 0)
        self.assertEqual(self.cli('next'), 1)  # no run yet
        self.assertEqual(self.cli('start', '--work-type', 'bugfix', '--request', 'x'), 0)
        run = state.load(self.project)
        self.assertEqual([a['kind'] for a in run['approvals']], ['spend'])  # the earlier yes is kept
        self.assertEqual(run['status'], 'running')
        self.assertFalse((self.project / '.legion' / 'runs').exists())

    def test_other_tools_untouched(self):
        self.allowed(self.run_('Bash', command='git status'))
        self.allowed(self.run_('mcp__memory__read_graph'))


if __name__ == '__main__':
    unittest.main()
