import io, json, tempfile, threading, unittest
from contextlib import redirect_stderr, redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from engine import deploy, state
from installer import legion_cli


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == '/old':
            self.send_response(302)
            self.send_header('Location', '/')
            self.end_headers()
            return
        self.send_response(500 if self.path == '/boom' else 200)
        self.end_headers()

    def log_message(self, *args):
        pass


class Deploy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.base = f'http://127.0.0.1:{cls.server.server_port}'

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        base = Path(tempfile.mkdtemp())
        self.project = base / 'my project'
        self.project.mkdir()
        self.home = base / 'legion home'
        self.config = base / 'claude config'
        self.env = {'CLAUDE_PROJECT_DIR': str(self.project), 'LEGION_HOME': str(self.home),
                    'CLAUDE_CONFIG_DIR': str(self.config)}

    def touch(self, rel, text=''):
        p = self.project / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding='utf-8')

    def cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = legion_cli.main(['deploy', *argv], env=self.env)
        return code, out.getvalue(), err.getvalue()

    def write_run(self, run_id):
        state.save(self.project, {'run_id': run_id, 'request': 'r', 'work_type': 'w', 'waiting_for': None,
                                  'current': None, 'approvals': [], 'nudges': 0, 'progress_mark': '',
                                  'paused': None, 'started_at': '2026-12-05T10:00:00+00:00', 'status': 'done',
                                  'stages': []})

    def test_load_missing_and_broken_read_empty(self):
        self.assertEqual(deploy.load(self.project), {})
        self.touch('.legion/deploy.yaml', ': : [')
        self.assertEqual(deploy.load(self.project), {})

    def test_record_budget_zero_and_currency(self):
        self.assertEqual(self.cli('record', '--budget', '0')[0], 0)
        data = deploy.load(self.project)
        self.assertEqual(data['budget_amount'], 0)
        self.assertEqual(data['budget_currency'], 'USD')
        self.assertEqual(self.cli('record', '--budget', '12.5', '--currency', 'eur')[0], 0)
        data = deploy.load(self.project)
        self.assertEqual(data['budget_amount'], 12.5)
        self.assertEqual(data['budget_currency'], 'EUR')

    def test_record_budget_rejects_bad_values(self):
        self.assertEqual(self.cli('record', '--budget', '3')[0], 0)
        before = deploy.path(self.project).read_text(encoding='utf-8')
        for bad in ('-5', '', 'ten', 'nan', 'inf'):
            code, _, err = self.cli('record', '--budget', bad)
            self.assertEqual(code, 2, bad)
            self.assertIn('The budget must be a number, 0 or more.', err)
        self.assertEqual(deploy.path(self.project).read_text(encoding='utf-8'), before)

    def test_record_url_sets_live_and_clears_decline(self):
        self.assertEqual(self.cli('record', '--declined')[0], 0)
        self.assertEqual(self.cli('record', '--url', 'https://x.example', '--host', 'vercel')[0], 0)
        s = deploy.status(self.project)
        self.assertTrue(s['live'])
        self.assertFalse(s['declined_this_run'])
        self.assertFalse(s['ready_only'])
        self.assertTrue(deploy.load(self.project)['deployed_at'])

    def test_record_rejects_non_http_url(self):
        code, _, err = self.cli('record', '--url', 'ftp://x')
        self.assertEqual(code, 2)
        self.assertFalse(deploy.path(self.project).exists())

    def test_forget_url(self):
        self.cli('record', '--url', 'https://x.example')
        self.assertEqual(self.cli('record', '--forget-url')[0], 0)
        s = deploy.status(self.project)
        self.assertFalse(s['live'])
        self.assertNotIn('deployed_at', deploy.load(self.project))

    def test_declined_is_per_run(self):
        self.write_run('r1')
        self.assertEqual(self.cli('record', '--declined')[0], 0)
        self.assertTrue(deploy.status(self.project)['declined_this_run'])
        self.write_run('r2')
        self.assertFalse(deploy.status(self.project)['declined_this_run'])

    def test_record_needs_a_flag(self):
        self.assertEqual(self.cli('record')[0], 2)

    def test_check_ok_and_redirect(self):
        for path in ('/', '/old'):
            code, out, _ = self.cli('check', self.base + path)
            self.assertEqual(code, 0, path)
            self.assertIn('Smoke check: 200', out)

    def test_check_server_error(self):
        code, out, _ = self.cli('check', self.base + '/boom')
        self.assertEqual(code, 1)
        self.assertIn('Smoke check: failed (500)', out)

    def test_check_unreachable(self):
        code, out, err = self.cli('check', 'http://127.0.0.1:9/')
        self.assertEqual(code, 1)
        self.assertTrue(out.startswith('Smoke check: failed ('), out)
        self.assertNotIn('Traceback', err)

    def test_check_refuses_non_http(self):
        code, out, _ = self.cli('check', 'file:///etc/passwd')
        self.assertEqual(code, 1)
        self.assertIn('only http and https', out)

    def test_reads_env(self):
        self.touch('src/app.py', 'import os\nX = os.environ["X"]\n')
        self.assertTrue(deploy.reads_env(self.project))

    def test_reads_env_ignores_docs(self):
        self.touch('docs/a.py', 'import os\nX = os.environ["X"]\n')
        self.assertFalse(deploy.reads_env(self.project))

    def test_reads_env_none(self):
        self.touch('src/app.py', 'print(1)\n')
        self.assertFalse(deploy.reads_env(self.project))

    def test_status_json_shape(self):
        code, out, _ = self.cli('status', '--json')
        self.assertEqual(code, 0)
        self.assertEqual(set(json.loads(out)), {'budget_amount', 'budget_currency', 'host', 'url', 'deployed_at',
                                                'ready_only', 'live', 'declined_this_run'})

    def test_status_plain_lines(self):
        self.assertIn('Not deployed yet.', self.cli('status')[1])
        self.cli('record', '--url', 'https://x.example', '--host', 'vercel', '--budget', '12.5', '--currency', 'eur')
        out = self.cli('status')[1]
        self.assertIn('Live at https://x.example on vercel.', out)
        self.assertIn('Budget: 12.5 EUR a month.', out)

    def test_legion_cli_dispatches_deploy(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(legion_cli.main(['deploy', 'status', '--json'], env=self.env), 0)
        self.assertFalse(json.loads(out.getvalue())['live'])


if __name__ == '__main__':
    unittest.main()
