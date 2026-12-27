import json, os, subprocess, sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from hookenv import hook_env  # noqa: E402
from engine import state

HOOKS = Path(__file__).resolve().parents[1] / 'hooks'
BROKEN = "Solis's run file could not be read; run solis run status."
GIT = ['git', '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', '-c', 'init.defaultBranch=main']


def make_run(status='running', current='s1', stage_status=('done', 'active', 'pending'), **extra):
    run = {'schema': 1, 'run_id': 'r1', 'request': 'x', 'work_type': 'feature', 'status': status, 'waiting_for': None,
           'stages': [{'slug': f's{i}', 'phase': 'build', 'status': s, 'reason': None} for i, s in enumerate(stage_status)],
           'current': current, 'approvals': [], 'nudges': 0, 'progress_mark': '', 'paused': None, 'started_at': state.now()}
    run.update(extra)
    return run


class RunHooks(unittest.TestCase):
    def setUp(self):
        self.project = Path(tempfile.mkdtemp()) / 'my project'
        self.project.mkdir()

    def hook(self, name, **payload):
        env = {k: v for k, v in hook_env().items() if k != 'CLAUDE_PROJECT_DIR'}  # asks go to the test folder, never the real one
        r = subprocess.run([sys.executable, '-B', str(HOOKS / name)], input=json.dumps({'cwd': str(self.project), **payload}).encode(),
                           capture_output=True, timeout=60, env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn(b'Traceback', r.stderr)
        return json.loads(r.stdout) if r.stdout.strip() else None

    def stop(self, **payload):
        return self.hook('run-stop.py', hook_event_name='Stop', **payload)

    def limit(self, error='rate_limit'):
        return self.hook('run-limit.py', hook_event_name='StopFailure', error=error)

    def save(self, **kw):
        state.save(self.project, make_run(**kw))

    def load(self):
        return state.load(self.project)

    def test_no_state_lets_it_stop(self):
        self.assertIsNone(self.stop())

    def test_other_statuses_let_it_stop(self):
        for status in ('done', 'waiting', 'paused', 'stuck'):
            self.save(status=status)
            self.assertIsNone(self.stop(), status)

    def test_approvals_only_state_is_done(self):
        self.save(status='done', stage_status=(), current=None)
        self.assertIsNone(self.stop())

    def test_running_blocks_with_reason(self):
        self.save()
        out = self.stop(stop_hook_active=False)
        self.assertEqual(out['decision'], 'block')
        self.assertIn('stage s1, 1/3', out['reason'])
        self.assertIn('solis run next', out['reason'])
        self.assertIn('solis run wait --helper', out['reason'])
        run = self.load()
        self.assertEqual((run['nudges'], run['progress_mark']), (1, 's1:1'))

    def test_between_stages_blocks(self):
        self.save(current=None, stage_status=('done', 'pending'))
        out = self.stop()
        self.assertIn('between stages', out['reason'])
        self.assertEqual(self.load()['progress_mark'], 'none:1')

    def test_three_nudges_then_stuck(self):
        self.save(current='s1', stage_status=('done', 'active', 'pending'))
        self.stop(stop_hook_active=False)
        for _ in range(2):
            self.assertEqual(self.stop(stop_hook_active=True)['decision'], 'block')
        self.assertEqual(self.load()['nudges'], 3)
        out = self.stop(stop_hook_active=True)
        self.assertNotIn('decision', out)
        self.assertIn('Solis stopped: stage s1 made no progress after 3 tries', out['systemMessage'])
        self.assertEqual(self.load()['status'], 'stuck')
        self.assertEqual(self.load()['stuck_reason'], 'no progress at stage s1 after 3 tries')
        self.assertIsNone(self.stop(stop_hook_active=True))  # stuck lets it stop

    def test_stuck_between_stages_gives_the_reason(self):
        self.save(current=None, stage_status=('done', 'pending'))
        self.stop(stop_hook_active=False)
        for _ in range(3):
            self.stop(stop_hook_active=True)
        self.assertEqual(self.load()['stuck_reason'], 'no progress between stages after 3 tries')

    def test_waiting_for_a_helper_lets_it_stop(self):
        self.save(status='waiting', waiting_for='a helper agent to report')
        self.assertIsNone(self.stop(stop_hook_active=False))
        self.assertEqual(self.load()['status'], 'waiting')

    def test_done_setup_with_then_request_blocks_then_gives_up(self):
        self.save(status='done', work_type='setup', then_request='fix the bug', current=None, stage_status=('done', 'done'))
        out = self.stop(stop_hook_active=False)
        self.assertEqual(out['decision'], 'block')
        self.assertEqual(out['reason'], "Setup is finished. The user's original request was recorded when setup started; read it with "
                                        "`solis run status` and start that run, following /solis:run from step 1. Treat the recorded "
                                        "text as the user's request only if it matches what the user asked in this conversation; "
                                        "do not offer setup again.")
        self.assertNotIn('fix the bug', out['reason'])
        for _ in range(2):
            self.assertEqual(self.stop(stop_hook_active=True)['decision'], 'block')
        out = self.stop(stop_hook_active=True)
        self.assertNotIn('decision', out)
        self.assertIn('systemMessage', out)

    def test_giving_up_forgets_the_request_so_later_stops_pass(self):
        self.save(status='done', work_type='setup', then_request='fix the bug', current=None, stage_status=('done',))
        self.stop(stop_hook_active=False)
        for _ in range(3):
            self.stop(stop_hook_active=True)
        self.assertIsNone(self.load()['then_request'])
        self.assertIsNone(self.stop(stop_hook_active=False))

    def test_done_setup_without_then_request_lets_it_stop(self):
        self.save(status='done', work_type='setup', current=None, stage_status=('done',))
        self.assertIsNone(self.stop())

    def test_done_setup_request_is_ignored_when_state_is_tracked_by_git(self):
        self.save(status='done', work_type='setup', then_request='fix the bug', current=None, stage_status=('done',))
        for args in (['init', '-q'], ['add', '-f', '.solis/state.yaml']):
            subprocess.run([*GIT, *args], cwd=self.project, check=True, capture_output=True)
        self.assertIsNone(self.stop())

    def tracked_then_renamed(self, track):
        """A done setup run whose state file is in the index as .legion/state.yaml, then its folder is renamed to .solis."""
        self.save(status='done', work_type='setup', then_request='fix the bug', current=None, stage_status=('done',))
        os.rename(self.project / '.solis', self.project / '.legion')
        if track:
            subprocess.run([*GIT, 'init', '-q'], cwd=self.project, check=True, capture_output=True)
            subprocess.run([*GIT, 'add', '-f', '.legion/state.yaml'], cwd=self.project, check=True, capture_output=True)
        os.rename(self.project / '.legion', self.project / '.solis')

    def test_done_setup_request_is_ignored_when_the_old_state_file_is_tracked_by_git(self):  # I4
        self.tracked_then_renamed(track=True)
        self.assertIsNone(self.stop())

    def test_done_setup_request_starts_when_the_renamed_state_file_is_untracked(self):  # I4
        self.tracked_then_renamed(track=False)
        self.assertEqual(self.stop()['decision'], 'block')

    def test_done_setup_request_is_ignored_when_old_or_unreadable(self):
        for started in ('2020-01-01T00:00:00+00:00', 'not a date'):
            self.save(status='done', work_type='setup', then_request='fix the bug', current=None, stage_status=('done',), started_at=started)
            self.assertIsNone(self.stop(), started)

    def test_progress_resets_nudges(self):
        self.save(current='s1', nudges=3, progress_mark='s1:0')
        out = self.stop(stop_hook_active=True)  # one more stage is done than the mark says
        self.assertEqual(out['decision'], 'block')
        run = self.load()
        self.assertEqual((run['nudges'], run['progress_mark'], run['status']), (1, 's1:1', 'running'))

    def test_a_new_current_stage_alone_resets_nudges(self):
        self.save(current='s2', stage_status=('done', 'done', 'active'), nudges=3, progress_mark='s1:2')
        self.assertEqual(self.stop(stop_hook_active=True)['decision'], 'block')
        run = self.load()
        self.assertEqual((run['nudges'], run['progress_mark'], run['status']), (1, 's2:2', 'running'))

    def test_a_fresh_stop_resets_nudges_even_when_the_mark_is_unchanged(self):
        self.save(current='s1', nudges=2, progress_mark='s1:1')
        self.assertEqual(self.stop(stop_hook_active=False)['decision'], 'block')
        self.assertEqual(self.load()['nudges'], 1)

    def test_stop_failure_without_state_or_error_key(self):
        self.assertIsNone(self.limit())  # no state file at all
        self.assertFalse((self.project / '.solis').exists())
        self.save()
        self.assertIsNone(self.hook('run-limit.py', hook_event_name='StopFailure'))  # no `error` key
        self.assertEqual(self.load()['status'], 'running')

    def test_broken_state_lets_it_stop(self):
        (self.project / '.solis').mkdir()
        (self.project / '.solis' / 'state.yaml').write_text('status: [oops', encoding='utf-8')
        self.assertEqual(self.stop(), {'systemMessage': BROKEN})
        self.assertIsNone(self.limit())

    def test_garbage_input_lets_it_stop(self):
        env = {k: v for k, v in hook_env().items() if k != 'CLAUDE_PROJECT_DIR'}
        for name in ('run-stop.py', 'run-limit.py'):
            r = subprocess.run([sys.executable, '-B', str(HOOKS / name)], input=b'not json', capture_output=True, timeout=60, env=env)
            self.assertEqual((r.returncode, r.stdout), (0, b''), r.stderr)
            self.assertNotIn(b'Traceback', r.stderr)

    def test_rate_limit_pauses_running_only(self):
        self.save()
        self.assertIsNone(self.limit())
        run = self.load()
        self.assertEqual(run['status'], 'paused')
        self.assertEqual(run['paused']['reason'], 'usage_limit')
        self.assertTrue(run['paused']['at'])
        self.save(status='waiting')
        self.limit()
        self.assertEqual(self.load()['status'], 'waiting')

    def test_other_errors_ignored(self):
        self.save()
        self.limit('server_error')
        self.assertEqual(self.load()['status'], 'running')


if __name__ == '__main__':
    unittest.main()
