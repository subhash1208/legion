"""trials/claude.py: one headless claude turn and the simulated user's reply. Tests use tests/fake_trial_claude.py, never the real claude."""
import contextlib, json, os, signal, sys, tempfile, time, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from trials import claude  # noqa: E402

FAKE = ROOT / 'tests' / 'fake_trial_claude.py'


def shape(line):
    """The line type plus the first content block type, e.g. 'assistant:tool_use'."""
    content = (line.get('message') or {}).get('content') or []
    return line['type'] + (':' + content[0]['type'] if content else '')


class FakeClaudeCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.remove_dir, tmp)
        self.dir = Path(tmp.name)
        self.script = self.dir / 'steps.json'
        self.args_log = self.dir / 'args.log'
        self.pids = self.dir / 'pids.txt'
        patch = mock.patch.dict(os.environ, {
            'LEGION_TRIAL_CLAUDE': f'"{sys.executable}" "{FAKE}"', 'FAKE_TRIAL_PIDS': str(self.pids),
            'FAKE_TRIAL_SCRIPT': str(self.script), 'FAKE_TRIAL_ARGS': str(self.args_log)})
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(self.kill_leftovers)  # runs before the folder is removed, so Windows can delete it
        self.work = self.dir / 'work'
        self.work.mkdir()

    def steps(self, *steps):
        self.script.write_text(json.dumps(list(steps)), encoding='utf-8')

    def kill_leftovers(self):
        """Kill the fake and any grandchild a timeout test left running, so their files can be removed."""
        if self.pids.exists():
            for pid in self.pids.read_text(encoding='utf-8').split():
                with contextlib.suppress(OSError):
                    os.kill(int(pid), signal.SIGTERM)

    def remove_dir(self, tmp):
        """Remove the temp folder; on Windows a just-killed process can hold it for a moment, so retry."""
        for attempt in range(40):
            try:
                tmp.cleanup()
                return
            except OSError:
                if attempt == 39:
                    raise
                time.sleep(0.25)

    def turn(self, prompt='hello', timeout_s=60, **kw):
        return claude.run_turn(self.work, prompt, env=dict(os.environ), plugin_dir=self.dir / 'plugin',
                               timeout_s=timeout_s, **kw)

    def logged(self):
        """Each fake call as {'argv': [...], 'prompt': <what arrived on stdin>}."""
        return [json.loads(line) for line in self.args_log.read_text(encoding='utf-8').splitlines()]

    def use_script(self, source):
        """Run the given Python source as the claude command instead of the fake."""
        script = self.dir / 'custom_claude.py'
        script.write_text(source, encoding='utf-8')
        return mock.patch.dict(os.environ, {'LEGION_TRIAL_CLAUDE': f'"{sys.executable}" "{script}"'})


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

    def test_stream_shape_is_like_real_claude(self):
        self.steps({'text': 'done', 'commands': [
            {'name': 'Bash', 'command': 'ls'}, {'name': 'PowerShell', 'command': 'Get-Date'},
            {'name': 'Bash', 'command': 'pwd'}]})
        turn = self.turn()
        self.assertEqual(turn.commands, ['ls', 'Get-Date', 'pwd'])
        self.assertEqual([shape(line) for line in turn.lines], [
            'system', 'assistant:text', 'assistant:tool_use', 'user:tool_result', 'assistant:tool_use',
            'user:tool_result', 'assistant:tool_use', 'user:tool_result', 'result'])

    def test_resume_and_plugin_flags_passed(self):
        self.steps({'text': 'ok'})
        self.turn(session='s1')
        argv = self.logged()[0]['argv']
        self.assertEqual(argv[argv.index('--resume') + 1], 's1')
        self.assertEqual(argv[argv.index('--permission-mode') + 1], 'auto')
        self.assertEqual(argv[argv.index('--plugin-dir') + 1], str(self.dir / 'plugin'))
        self.assertEqual(argv[argv.index('--model') + 1], 'haiku')
        self.assertTrue(argv[argv.index('-p') + 1].startswith('--'), 'the prompt must not be an argument')
        self.assertEqual(self.logged()[0]['prompt'], 'hello')

    def test_no_resume_flag_without_session(self):
        self.steps({'text': 'ok'})
        self.turn()
        self.assertNotIn('--resume', self.logged()[0]['argv'])

    def test_prompt_starting_with_dash_goes_on_stdin(self):
        self.steps({'text': 'ok'})
        self.turn(prompt='- first item\n- second item')
        call = self.logged()[0]
        self.assertEqual(call['prompt'], '- first item\n- second item')
        self.assertNotIn('- first item', call['argv'])

    def test_long_prompt_goes_on_stdin(self):
        prompt = 'x' * 40000
        self.steps({'text': 'ok'})
        self.turn(prompt=prompt)
        call = self.logged()[0]
        self.assertEqual(call['prompt'], prompt)
        self.assertLess(len(' '.join(call['argv'])), 2000)

    def test_nonzero_exit_is_error(self):
        self.steps({'text': 'partly done', 'exit': 2})
        turn = self.turn()
        self.assertTrue(turn.is_error)
        self.assertEqual(turn.text, 'partly done')

    def test_result_line_error_is_error(self):
        self.steps({'text': 'broke', 'is_error': True})
        self.assertTrue(self.turn().is_error)

    def test_missing_result_is_error(self):
        with self.use_script('import json\nprint("not json")\n'
                             'print(json.dumps({"type": "system", "subtype": "init", "session_id": "s9"}))\n'):
            turn = self.turn()
        self.assertTrue(turn.is_error)
        self.assertEqual(turn.session_id, 's9')
        self.assertEqual(turn.commands, [])

    def test_missing_claude_is_error_not_a_crash(self):
        missing = self.dir / 'no-such-claude'
        with mock.patch.dict(os.environ, {'LEGION_TRIAL_CLAUDE': f'"{missing}"'}):
            turn = self.turn()
        self.assertTrue(turn.is_error)
        self.assertTrue(turn.text.startswith('cannot run claude'), turn.text)

    def test_malformed_stream_lines_are_skipped(self):
        lines = [
            {'type': 'assistant', 'message': 'not a dict'},
            {'type': 'assistant', 'message': {'content': 'not a list'}},
            {'type': 'assistant', 'message': {'content': ['a string', {'type': 'tool_use', 'name': 'Bash',
                                                                       'input': 'not a dict'},
                                                           {'type': 'tool_use', 'name': 'Bash',
                                                            'input': {'command': 'ls'}}]}},
            {'type': 'result', 'subtype': 'success', 'is_error': False, 'result': 'done', 'session_id': 's2',
             'total_cost_usd': 'abc', 'duration_ms': [1]},
        ]
        with self.use_script('import json\nfor line in json.loads(%r):\n    print(json.dumps(line))\n'
                             % json.dumps(lines)):
            turn = self.turn()
        self.assertEqual(turn.commands, ['ls'])
        self.assertEqual(turn.text, 'done')
        self.assertEqual(turn.session_id, 's2')
        self.assertEqual((turn.cost_usd, turn.duration_ms), (0.0, 0))
        self.assertFalse(turn.is_error)

    def test_timeout_keeps_partial_output(self):
        self.steps({'text': 'working', 'commands': [{'name': 'Bash', 'command': 'ls'}], 'sleep': 60})
        started = time.monotonic()
        turn = self.turn(timeout_s=2)
        self.assertLess(time.monotonic() - started, 30)
        self.assertTrue(turn.is_error)
        self.assertIn('timed out', turn.text)
        self.assertEqual(turn.commands, ['ls'])
        self.assertEqual(turn.lines[1]['message']['content'][0]['text'], 'working')

    def test_stop_when_kills_claude_and_keeps_output(self):
        self.steps({'text': 'working', 'commands': [{'name': 'Bash', 'command': 'ls'}], 'sleep': 60})
        started = time.monotonic()
        with mock.patch.object(claude, 'POLL_S', 0.2):
            turn = self.turn(timeout_s=60, stop_when=lambda: True)
        self.assertLess(time.monotonic() - started, 30)
        self.assertTrue(turn.stopped)
        self.assertFalse(turn.is_error)
        self.assertNotIn('timed out', turn.text)
        self.assertEqual(turn.commands, ['ls'])

    def test_stop_when_false_or_none_runs_to_the_end(self):
        self.steps({'text': 'a'}, {'text': 'b'})
        for kw in ({}, {'stop_when': lambda: False}):
            turn = self.turn(**kw)
            self.assertFalse(turn.stopped)
            self.assertFalse(turn.is_error)

    def test_timeout_kills_grandchildren_holding_the_pipe(self):
        self.steps({'text': 'working', 'grandchild': 60, 'sleep': 60})
        started = time.monotonic()
        turn = self.turn(timeout_s=2)
        self.assertLess(time.monotonic() - started, 2 + 15)
        self.assertTrue(turn.is_error)

    def test_timeout_bounded_when_tree_survives_the_kill(self):
        self.steps({'text': 'working', 'commands': [{'name': 'Bash', 'command': 'ls'}],
                    'grandchild': 30, 'sleep': 60})
        started = time.monotonic()
        with mock.patch.object(claude, '_kill_tree'):  # simulate a kill that misses the grandchild
            turn = self.turn(timeout_s=2)
        self.assertLess(time.monotonic() - started, 2 + 15)
        self.assertTrue(turn.is_error)
        self.assertIn('timed out', turn.text)
        self.assertEqual(turn.commands, ['ls'])

    def test_missing_taskkill_still_reports_timeout(self):
        self.steps({'text': 'working', 'grandchild': 30, 'sleep': 60})
        started = time.monotonic()
        with mock.patch.object(claude.subprocess, 'run', side_effect=FileNotFoundError('taskkill')):
            turn = self.turn(timeout_s=2)
        self.assertLess(time.monotonic() - started, 2 + 15)
        self.assertTrue(turn.is_error)
        self.assertIn('timed out', turn.text)

    def test_timeout_keeps_cost_from_result_line_already_printed(self):
        with self.use_script('import json, time\n'
                             'print(json.dumps({"type": "result", "subtype": "success", "is_error": False, '
                             '"result": "half done", "session_id": "s4", "total_cost_usd": 0.5, "duration_ms": 700}), flush=True)\n'
                             'time.sleep(60)\n'):
            turn = self.turn(timeout_s=2)
        self.assertTrue(turn.is_error)
        self.assertIn('timed out', turn.text)
        self.assertEqual((turn.cost_usd, turn.duration_ms), (0.5, 700))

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
        call = self.logged()[0]
        argv = call['argv']
        self.assertEqual(argv[argv.index('--output-format') + 1], 'json')
        self.assertEqual(argv[argv.index('--max-turns') + 1], '1')
        self.assertEqual(argv[argv.index('--setting-sources') + 1], 'project')
        self.assertNotIn('--plugin-dir', argv)
        self.assertTrue(argv[argv.index('-p') + 1].startswith('--'), 'the prompt must not be an argument')
        prompt = call['prompt']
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
        with self.use_script('print("not json at all")\n'):
            self.assertEqual(claude.reply_as_user('p', 'm'), 'continue')

    def test_reply_missing_claude_says_continue(self):
        missing = self.dir / 'no-such-claude'
        with mock.patch.dict(os.environ, {'LEGION_TRIAL_CLAUDE': f'"{missing}"'}):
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
