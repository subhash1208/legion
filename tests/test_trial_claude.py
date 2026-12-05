"""trials/claude.py: one headless claude turn and the simulated user's reply. Tests use tests/fake_trial_claude.py, never the real claude."""
import json, os, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from trials import claude  # noqa: E402

FAKE = ROOT / 'tests' / 'fake_trial_claude.py'


class FakeClaudeCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.script = self.dir / 'steps.json'
        self.args_log = self.dir / 'args.log'
        patch = mock.patch.dict(os.environ, {
            'LEGION_TRIAL_CLAUDE': f'"{sys.executable}" "{FAKE}"',
            'FAKE_TRIAL_SCRIPT': str(self.script), 'FAKE_TRIAL_ARGS': str(self.args_log)})
        patch.start()
        self.addCleanup(patch.stop)
        self.work = self.dir / 'work'
        self.work.mkdir()

    def steps(self, *steps):
        self.script.write_text(json.dumps(list(steps)), encoding='utf-8')

    def turn(self, prompt='hello', **kw):
        return claude.run_turn(self.work, prompt, env=dict(os.environ), plugin_dir=self.dir / 'plugin', timeout_s=60, **kw)

    def logged_argv(self):
        return [json.loads(line) for line in self.args_log.read_text(encoding='utf-8').splitlines()]


class TurnTests(FakeClaudeCase):
    def test_turn_collects_commands_text_cost(self):
        self.steps({'text': 'listed', 'cost_usd': 0.25, 'duration_ms': 900, 'commands': [
            {'name': 'Bash', 'command': 'ls'}, {'name': 'PowerShell', 'command': 'Get-ChildItem'}]})
        turn = self.turn()
        self.assertEqual(turn.commands, ['ls', 'Get-ChildItem'])
        self.assertEqual(turn.text, 'listed')
        self.assertEqual(turn.session_id, 's1')
        self.assertEqual(turn.cost_usd, 0.25)
        self.assertEqual(turn.duration_ms, 900)
        self.assertFalse(turn.is_error)
        self.assertEqual([line['type'] for line in turn.lines], ['system', 'assistant', 'result'])

    def test_resume_and_plugin_flags_passed(self):
        self.steps({'text': 'ok'})
        self.turn(session='s1')
        argv = self.logged_argv()[0]
        self.assertEqual(argv[argv.index('--resume') + 1], 's1')
        self.assertEqual(argv[argv.index('--permission-mode') + 1], 'auto')
        self.assertEqual(argv[argv.index('--plugin-dir') + 1], str(self.dir / 'plugin'))
        self.assertEqual(argv[argv.index('--model') + 1], 'haiku')
        self.assertEqual(argv[argv.index('-p') + 1], 'hello')

    def test_no_resume_flag_without_session(self):
        self.steps({'text': 'ok'})
        self.turn()
        self.assertNotIn('--resume', self.logged_argv()[0])

    def test_nonzero_exit_is_error(self):
        self.steps({'text': 'partly done', 'exit': 2})
        turn = self.turn()
        self.assertTrue(turn.is_error)
        self.assertEqual(turn.text, 'partly done')

    def test_result_line_error_is_error(self):
        self.steps({'text': 'broke', 'is_error': True})
        self.assertTrue(self.turn().is_error)

    def test_missing_result_is_error(self):
        script = self.dir / 'no_result.py'
        script.write_text('import json\nprint("not json")\nprint(json.dumps({"type": "system", "subtype": "init", "session_id": "s9"}))\n',
                          encoding='utf-8')
        with mock.patch.dict(os.environ, {'LEGION_TRIAL_CLAUDE': f'"{sys.executable}" "{script}"'}):
            turn = self.turn()
        self.assertTrue(turn.is_error)
        self.assertEqual(turn.session_id, 's9')
        self.assertEqual(turn.commands, [])

    def test_timeout_is_error(self):
        script = self.dir / 'slow.py'
        script.write_text('import time\ntime.sleep(60)\n', encoding='utf-8')
        with mock.patch.dict(os.environ, {'LEGION_TRIAL_CLAUDE': f'"{sys.executable}" "{script}"'}):
            turn = claude.run_turn(self.work, 'hello', env=dict(os.environ), plugin_dir=self.dir, timeout_s=1)
        self.assertTrue(turn.is_error)
        self.assertIn('timed out', turn.text)

    def test_user_words_logged_for_trial(self):
        home = self.dir / 'home'
        self.steps({'text': 'ok', 'user_words': True}, {'text': 'ok again'})
        with mock.patch.dict(os.environ, {'LEGION_HOME': str(home)}):
            self.turn(prompt='I want a login page')
            self.turn(prompt='second line')
        log = (home / 'user-words' / 'trial.log').read_text(encoding='utf-8')
        self.assertEqual(log, 'I want a login page\n')

    def test_fake_writes_state_for_step(self):
        state = {'run_id': 'r1', 'request': 'x', 'work_type': 'build', 'waiting_for': None, 'current': None,
                 'approvals': [], 'nudges': 0, 'progress_mark': '', 'paused': None, 'started_at': '2026-12-05T00:00:00+00:00',
                 'updated_at': '2026-12-05T00:00:00+00:00', 'status': 'running',
                 'stages': [{'slug': 'plan', 'phase': 'plan', 'status': 'active'}]}
        self.steps({'text': 'ok', 'state': state})
        self.turn()
        from engine import state as engine_state
        self.assertEqual(engine_state.load(self.work)['run_id'], 'r1')

    def test_fake_exits_three_when_no_steps_left(self):
        self.steps()
        turn = self.turn()
        self.assertTrue(turn.is_error)


class ReplyTests(FakeClaudeCase):
    def test_reply_as_user_returns_text(self):
        self.steps({'text': '  Sure, go on.  '})
        reply = claude.reply_as_user('You are a busy founder.', 'What is the app for?')
        self.assertEqual(reply, 'Sure, go on.')
        argv = self.logged_argv()[0]
        self.assertEqual(argv[argv.index('--output-format') + 1], 'json')
        self.assertEqual(argv[argv.index('--max-turns') + 1], '1')
        self.assertNotIn('--plugin-dir', argv)
        prompt = argv[argv.index('-p') + 1]
        self.assertTrue(prompt.startswith('You are a busy founder.\n\nThe assistant said:\nWhat is the app for?\n\n'))
        self.assertTrue(prompt.endswith('Reply as this user in one or two plain sentences. Reply with the words only.'))

    def test_reply_failure_says_continue(self):
        for step in ({'text': 'ignored', 'exit': 2}, {'text': '   '}):
            with self.subTest(step=step):
                self.steps(step)
                self.assertEqual(claude.reply_as_user('p', 'm'), 'continue')

    def test_reply_with_no_steps_says_continue(self):
        self.steps()
        self.assertEqual(claude.reply_as_user('p', 'm'), 'continue')

    def test_reply_bad_json_says_continue(self):
        script = self.dir / 'junk.py'
        script.write_text('print("not json at all")\n', encoding='utf-8')
        with mock.patch.dict(os.environ, {'LEGION_TRIAL_CLAUDE': f'"{sys.executable}" "{script}"'}):
            self.assertEqual(claude.reply_as_user('p', 'm'), 'continue')


class ArgvTests(unittest.TestCase):
    def test_default_is_claude(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop('LEGION_TRIAL_CLAUDE', None)
            self.assertEqual(claude.claude_argv(), ['claude'])

    def test_quoted_paths_split_into_argv(self):
        with mock.patch.dict(os.environ, {'LEGION_TRIAL_CLAUDE': f'"{sys.executable}" "{FAKE}"'}):
            self.assertEqual(claude.claude_argv(), [sys.executable, str(FAKE)])


if __name__ == '__main__':
    unittest.main()
