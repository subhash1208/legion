"""A whole bugfix run, start to finish: the CLI, the stage gate, the hooks as real subprocesses."""
import io, json, os, re, subprocess, sys, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from engine import graph, run_cli, state

ROOT = Path(__file__).resolve().parents[1]
HOOKS = ROOT / 'hooks'
LIFECYCLE = ROOT / 'lifecycle'


class RunEndToEnd(unittest.TestCase):
    def setUp(self):
        base = Path(tempfile.mkdtemp())
        self.project = base / 'my project'
        self.project.mkdir()
        self.env = {'CLAUDE_PROJECT_DIR': str(self.project), 'LEGION_HOME': str(base / 'home'),
                    'CLAUDE_CONFIG_DIR': str(base / 'claude')}

    def cli(self, *argv):
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            code = run_cli.main(list(argv), env=self.env)
        return code, out.getvalue()

    def hook(self, name, **payload):
        env = {**os.environ, **self.env}
        r = subprocess.run([sys.executable, '-B', str(HOOKS / name)], input=json.dumps({'cwd': str(self.project), **payload}).encode(),
                           capture_output=True, timeout=60, env=env)
        self.assertNotIn(b'Traceback', r.stderr)
        return r

    def guard(self, tool, **tool_input):
        return self.hook('run-guard.py', hook_event_name='PreToolUse', tool_name=tool, tool_input=tool_input)

    def stop(self):
        r = self.hook('run-stop.py', hook_event_name='Stop')
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout) if r.stdout.strip() else None

    def write_outputs(self, info, placeholder=None):
        """Minimal valid artifacts for the stage, built from its template's headings."""
        for item in info['produces']:
            path = self.project / item['path']
            path.parent.mkdir(parents=True, exist_ok=True)
            template = LIFECYCLE / 'templates' / f'{item["artifact"]}.md'
            if item['path'].endswith('.json'):
                body = '{}'
            else:
                heads = re.findall(r'^## (.*)$', template.read_text(encoding='utf-8'), re.M) if template.exists() else []
                body = '# Notes\n\n' + ''.join(f'## {h}\n\nWritten for the test.\n\n' for h in heads) + 'Done.\n'
            path.write_text(body + (placeholder or ''), encoding='utf-8')

    def test_whole_bugfix_run(self):
        self.assertEqual(self.cli('start', '--work-type', 'bugfix', '--request', 'fix the typo')[0], 0)
        total = len(state.load(self.project)['stages'])
        self.assertGreater(total, 5)

        # While the run is running, a Stop is sent back to work.
        out = self.stop()
        self.assertEqual(out['decision'], 'block')
        self.assertIn('legion run next', out['reason'])

        # The state file cannot be edited through a tool.
        for tool, args in (('Write', {'file_path': str(self.project / '.legion' / 'state.yaml'), 'content': 'x'}),
                           ('Edit', {'file_path': str(self.project / '.legion' / 'state.yaml'), 'old_string': 'a', 'new_string': 'b'}),
                           ('Bash', {'command': 'echo status: done > .legion/state.yaml'})):
            r = self.guard(tool, **args)
            self.assertEqual(r.returncode, 2, (tool, r.stderr))
            self.assertIn('legion run', r.stderr.decode())

        refused, approved, seen = False, False, []
        while True:
            code, text = self.cli('next', '--json')
            try:
                info = json.loads(text)
            except ValueError:
                break
            seen.append(info['stage'])
            if not approved:  # a deploy is blocked until the user's own words are recorded
                deploy = 'vercel deploy --prod'
                r = self.guard('Bash', command=deploy)
                self.assertEqual(r.returncode, 2)
                self.assertIn('This would deploy', r.stderr.decode())
                self.hook('user-words.py', hook_event_name='UserPromptSubmit', prompt='Yes, go ahead and deploy it.')
                code, text = self.cli('approve', 'deploy', '--said', 'never typed this')
                self.assertEqual(code, 1)
                self.assertEqual(self.guard('Bash', command=deploy).returncode, 2)
                self.assertEqual(self.cli('approve', 'deploy', '--said', 'Yes, go ahead and deploy it.')[0], 0)
                r = self.guard('Bash', command=deploy)
                self.assertEqual((r.returncode, r.stdout), (0, b''), r.stderr)
                approved = True
            if info['produces'] and not refused:  # one stage is refused for a placeholder first
                self.write_outputs(info, placeholder='\nTODO fill in\n')
                code, text = self.cli('done', info['stage'])
                self.assertEqual(code, 1)
                self.assertIn('TODO', text)
                self.assertEqual(state.load(self.project)['current'], info['stage'])
                refused = True
            self.write_outputs(info)
            code, text = self.cli('done', info['stage'])
            self.assertEqual(code, 0, text)

        self.assertTrue(refused)
        self.assertEqual(list(self.project.rglob('*.log')), [])  # the user's words live in LEGION_HOME, not the repo
        self.assertTrue(list((Path(self.env['LEGION_HOME']) / 'user-words').glob('*.log')))
        self.assertEqual(seen, graph.plan_for('bugfix', graph.load_stages(LIFECYCLE)))
        run = state.load(self.project)
        self.assertEqual((run['status'], run['current']), ('done', None))
        self.assertTrue(all(s['status'] == 'done' for s in run['stages']))
        self.assertIsNone(self.stop())  # a finished run lets the session stop
        # the stage-scoped approval ended with its stage
        self.assertEqual(self.guard('Bash', command='vercel deploy --prod').returncode, 2)


if __name__ == '__main__':
    unittest.main()
