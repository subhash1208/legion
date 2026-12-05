import io, json, os, shutil, socket, ssl, tempfile, threading, unittest, urllib.error
from contextlib import redirect_stderr, redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from engine import deploy, state
from installer import legion_cli

BUDGET_MSG = 'The budget must be a number, 0 or more, up to 1,000,000.'


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == '/old':
            self.send_response(302)
            self.send_header('Location', '/')
            self.end_headers()
            return
        if self.path == '/leave':
            self.send_response(302)
            self.send_header('Location', 'file:///etc/passwd')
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
        self.addCleanup(shutil.rmtree, base, ignore_errors=True)
        self.project = base / 'my project'
        self.project.mkdir()
        self.home = base / 'legion home'
        self.config = base / 'claude config'
        self.env = {'CLAUDE_PROJECT_DIR': str(self.project), 'LEGION_HOME': str(self.home),
                    'CLAUDE_CONFIG_DIR': str(self.config)}
        patcher = mock.patch.dict(os.environ, {'NO_PROXY': '127.0.0.1,localhost', 'no_proxy': '127.0.0.1,localhost'})
        patcher.start()  # the local test server must not go through a configured proxy
        self.addCleanup(patcher.stop)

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

    def test_load_drops_unreadable_budget(self):
        for bad in ('-5', 'nan', 'inf', 'ten', '2000000'):
            self.touch('.legion/deploy.yaml', f'budget_amount: {bad}\nbudget_currency: EUR\n')
            self.assertNotIn('budget_amount', deploy.load(self.project), bad)
        self.touch('.legion/deploy.yaml', 'budget_amount: 1000000\n')
        self.assertEqual(deploy.load(self.project)['budget_amount'], 1000000)

    def test_check_reasons_for_each_failure(self):
        cases = {
            'address not found': socket.gaierror(-2, 'Name or service not known'),
            'could not connect': ConnectionRefusedError(111, 'Connection refused'),
            'timed out': TimeoutError('timed out'),
            'certificate problem': ssl.SSLCertVerificationError(1, 'certificate verify failed'),
        }
        for reason, error in cases.items():
            with mock.patch.object(deploy._OPENER, 'open', side_effect=urllib.error.URLError(error)):
                self.assertEqual(deploy.check_url('https://x.example'), (None, reason))
        with mock.patch.object(deploy._OPENER, 'open', side_effect=urllib.error.URLError(RuntimeError('odd'))):
            self.assertEqual(deploy.check_url('https://x.example'), (None, 'unexpected error'))

    def test_reads_env_skips_files_over_one_megabyte(self):
        self.touch('src/big.py', 'os.environ' + 'x' * (1_000_000 - len('os.environ') + 1))
        self.assertFalse(deploy.reads_env(self.project))

    def test_reads_env_reads_a_file_of_exactly_one_megabyte(self):
        self.touch('src/edge.py', 'os.environ' + 'x' * (1_000_000 - len('os.environ')))
        self.assertEqual((self.project / 'src/edge.py').stat().st_size, 1_000_000)
        self.assertTrue(deploy.reads_env(self.project))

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
        for bad in ('-5', '', 'ten', 'nan', 'inf', '1_000', '1000001'):
            code, _, err = self.cli('record', '--budget', bad)
            self.assertEqual(code, 2, bad)
            self.assertIn(BUDGET_MSG, err)
        self.assertEqual(deploy.path(self.project).read_text(encoding='utf-8'), before)

    def test_currency_alone_keeps_the_budget(self):
        self.cli('record', '--budget', '40')
        self.assertEqual(self.cli('record', '--currency', 'gbp')[0], 0)
        data = deploy.load(self.project)
        self.assertEqual((data['budget_amount'], data['budget_currency']), (40, 'GBP'))

    def test_currency_must_be_three_letters(self):
        code, _, err = self.cli('record', '--currency', 'usd1')
        self.assertEqual(code, 2)
        self.assertIn('three letters', err)

    def test_url_clears_decline_from_this_run(self):
        self.write_run('r1')
        self.cli('record', '--declined')
        self.assertTrue(deploy.status(self.project)['declined_this_run'])
        self.assertEqual(self.cli('record', '--url', 'https://x.example', '--host', 'vercel')[0], 0)
        s = deploy.status(self.project)
        self.assertTrue(s['live'])
        self.assertFalse(s['declined_this_run'])
        self.assertFalse(s['ready_only'])
        self.assertTrue(deploy.load(self.project)['deployed_at'])
        data = deploy.load(self.project)
        self.assertNotIn('declined_at', data)
        self.assertNotIn('declined_run', data)

    def test_budget_alone_clears_decline(self):
        self.write_run('r1')
        self.cli('record', '--declined')
        self.cli('record', '--budget', '5')
        data = deploy.load(self.project)
        self.assertNotIn('declined_at', data)
        self.assertNotIn('declined_run', data)
        self.assertFalse(deploy.status(self.project)['declined_this_run'])

    def test_host_alone_clears_decline(self):
        self.write_run('r1')
        self.cli('record', '--declined')
        self.cli('record', '--host', 'netlify')
        data = deploy.load(self.project)
        self.assertNotIn('declined_at', data)
        self.assertNotIn('declined_run', data)
        self.assertFalse(deploy.status(self.project)['declined_this_run'])

    def test_host_clears_ready_only_and_ready_only_sets_it(self):
        self.cli('record', '--ready-only')
        self.assertTrue(deploy.status(self.project)['ready_only'])
        self.cli('record', '--host', 'vercel')
        self.assertFalse(deploy.status(self.project)['ready_only'])
        self.cli('record', '--ready-only')
        self.assertTrue(deploy.status(self.project)['ready_only'])
        self.cli('record', '--url', 'https://x.example')
        self.assertFalse(deploy.status(self.project)['ready_only'])

    def test_record_rejects_non_http_url(self):
        code, _, _ = self.cli('record', '--url', 'ftp://x')
        self.assertEqual(code, 2)
        self.assertFalse(deploy.path(self.project).exists())

    def test_url_and_forget_url_conflict(self):
        code, _, err = self.cli('record', '--url', 'https://x.example', '--forget-url')
        self.assertEqual(code, 2)
        self.assertIn('cannot be used together', err)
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

    def test_broken_run_state_does_not_crash_decline_or_status(self):
        self.touch('.legion/state.yaml', 'run_id: [\n')
        code, _, err = self.cli('record', '--declined')
        self.assertEqual(code, 0)
        self.assertNotIn('Traceback', err)
        self.assertEqual(deploy.load(self.project)['declined_run'], '')
        code, out, _ = self.cli('status', '--json')
        self.assertEqual(code, 0)
        self.assertFalse(json.loads(out)['declined_this_run'])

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

    def test_check_redirect_to_non_web_address_fails(self):
        code, out, _ = self.cli('check', self.base + '/leave')
        self.assertEqual(code, 1)
        self.assertIn('redirected to a non-web address', out)

    def test_check_unreachable(self):
        code, out, err = self.cli('check', 'http://127.0.0.1:9/')
        self.assertEqual(code, 1)
        self.assertTrue(out.startswith('Smoke check: failed ('), out)
        self.assertNotIn('Traceback', err)

    def test_check_malformed_urls_do_not_traceback(self):
        for url in ('http://exa mple', 'http://[x'):
            code, out, err = self.cli('check', url)
            self.assertEqual(code, 1, url)
            self.assertTrue(out.startswith('Smoke check: failed ('), out)
            self.assertNotIn('Traceback', err)
        self.assertEqual(self.cli('check', 'http://[::1')[1].strip(), 'Smoke check: failed (not a valid address)')

    def test_record_rejects_addresses_and_hosts_that_are_not_real(self):
        for args in (['--url', 'https://'], ['--url', 'https:// x.com'], ['--url', 'http://a.com/x y'],
                     ['--host', 'x' + chr(10) + 'url: y'], ['--host', 'a' * 41], ['--host', '']):
            with self.subTest(args=args):
                code, _, err = self.cli('record', *args)
                self.assertEqual(code, 2, args)
        self.assertEqual(self.cli('record', '--host', 'Fly.io', '--url', 'https://a.example.com/x')[0], 0)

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

    def test_status_plain_budget_defaults_to_usd(self):
        self.touch('.legion/deploy.yaml', 'budget_amount: 7\n')
        self.assertIn('Budget: 7 USD a month.', self.cli('status')[1])

    def test_legion_cli_dispatches_deploy(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(legion_cli.main(['deploy', 'status', '--json'], env=self.env), 0)
        self.assertFalse(json.loads(out.getvalue())['live'])


if __name__ == '__main__':
    unittest.main()
