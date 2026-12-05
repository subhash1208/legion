"""trials/judge.py and trials/serve.py. Tests use tests/fake_trial_claude.py, never the real claude."""
import json, os, socket, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from trials import judge, serve  # noqa: E402

FAKE = ROOT / 'tests' / 'fake_trial_claude.py'
SERVER = ('import http.server,os,socketserver;'
          "socketserver.TCPServer(('127.0.0.1',int(os.environ['PORT'])),http.server.SimpleHTTPRequestHandler).serve_forever()")


class JudgeCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.script = self.dir / 'steps.json'
        self.args_log = self.dir / 'args.log'
        patch = mock.patch.dict(os.environ, {
            'LEGION_TRIAL_CLAUDE': f'"{sys.executable}" "{FAKE}"', 'FAKE_TRIAL_SCRIPT': str(self.script),
            'FAKE_TRIAL_ARGS': str(self.args_log)})
        patch.start()
        self.addCleanup(patch.stop)
        self.results = self.dir / 'results'
        self.results.mkdir()

    def steps(self, *steps):
        self.script.write_text(json.dumps(list(steps)), encoding='utf-8')

    def questions(self, *items):
        (self.results / 'questions.json').write_text(json.dumps(list(items)), encoding='utf-8')

    def logged(self):
        return [json.loads(line) for line in self.args_log.read_text(encoding='utf-8').splitlines()]


class ClarityTests(JudgeCase):
    def test_clarity_flags_are_saved(self):
        self.questions({'turn': 1, 'waiting_for': 'pick a plan', 'message': 'Which plan do you want?', 'reply': 'basic'})
        self.steps({'text': '```json\n[{"question": "Which plan do you want?", "why": "plan is not explained"}]\n```'})
        result = judge.clarity(self.results)
        expected = {'flagged': [{'question': 'Which plan do you want?', 'why': 'plan is not explained'}]}
        self.assertEqual(result, expected)
        self.assertEqual(json.loads((self.results / 'clarity.json').read_text(encoding='utf-8')), expected)

    def test_unparsable_judge_reply_fails(self):
        self.questions({'turn': 1, 'waiting_for': None, 'message': 'Hi?', 'reply': 'yes'})
        self.steps({'text': 'I could not decide, sorry.'})
        result = judge.clarity(self.results)
        self.assertEqual(result['raw'], 'I could not decide, sorry.')
        self.assertIn('error', result)
        self.assertEqual(json.loads((self.results / 'clarity.json').read_text(encoding='utf-8')), result)

    def test_clarity_uses_sonnet(self):
        self.questions({'turn': 1, 'waiting_for': 'domain', 'message': 'Which domain?', 'reply': 'x.com'})
        self.steps({'text': '[]'})
        self.assertEqual(judge.clarity(self.results), {'flagged': []})
        call = self.logged()[0]
        argv = call['argv']
        self.assertEqual(argv[argv.index('--model') + 1], 'sonnet')
        self.assertEqual(argv[argv.index('--max-turns') + 1], '1')
        self.assertEqual(argv[argv.index('--output-format') + 1], 'json')
        self.assertIn('-p', argv)
        self.assertIn('Which domain?', call['prompt'])  # the questions go on stdin, not in argv
        self.assertFalse(any('Which domain?' in a for a in argv))


class ServeCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def project(self, readme: str) -> Path:
        folder = self.dir / 'project'
        folder.mkdir()
        (folder / 'README.md').write_text(readme, encoding='utf-8')
        return folder


class ServeTests(ServeCase):
    def test_serve_starts_and_stops(self):
        command = f'"{sys.executable}" -c "{SERVER}"'
        folder = self.project(f'# App\n\n## Run\n\n```\n{command}\n```\n')
        port = serve.free_port()
        proc = serve.start(folder, port, self.dir / 'serve.log')
        self.addCleanup(serve.stop, proc)
        self.assertTrue(serve.wait_up(port, timeout_s=60))
        serve.stop(proc)
        with self.assertRaises(OSError):
            socket.create_connection(('127.0.0.1', port), timeout=2).close()

    def test_serve_without_run_section_says_so(self):
        folder = self.project('# App\n\n## Build\n\n```\necho build\n```\n')
        results = self.dir / 'results'
        results.mkdir()
        (results / 'meta.json').write_text(json.dumps({'folder': str(folder)}), encoding='utf-8')
        done = subprocess.run([sys.executable, '-m', 'trials.serve', str(results)], cwd=ROOT,
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 2)
        self.assertIn('This project has no Run command in its README.', done.stdout)


if __name__ == '__main__':
    unittest.main()
