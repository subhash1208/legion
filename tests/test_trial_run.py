"""trials/run.py: a whole trial with the fake claude. Never runs the real claude."""
import contextlib, io, json, os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from trials import common, run  # noqa: E402
from tests import test_trial_claude as base  # noqa: E402


def st(status, done=0, total=3, waiting_for=None, current=None):
    stages = [{'slug': f's{i}', 'phase': 'build', 'status': 'done' if i < done else 'pending'} for i in range(total)]
    return {'run_id': 'r1', 'request': 'x', 'work_type': 'bugfix', 'waiting_for': waiting_for, 'current': current,
            'approvals': [], 'nudges': 0, 'progress_mark': '', 'paused': None, 'started_at': 't', 'updated_at': 't',
            'status': status, 'stages': stages}


def turn(state=None, text='hi', **kw):
    step = {'text': text, 'user_words': True, **kw}
    if state:
        step['state'] = state
    return step


def reply(text='ok'):
    return {'text': text}


class TrialRun(base.FakeClaudeCase):
    def setUp(self):
        super().setUp()
        patch = mock.patch.object(tempfile, 'tempdir', str(self.dir))
        patch.start()
        self.addCleanup(patch.stop)
        self.results = self.dir / 'results'

    def go(self, *steps, name='bugfix', **kw):
        self.steps(*steps)
        out = run.run_trial(name, self.results, **kw)
        self.assertEqual(out, self.results / name)
        return json.loads((out / 'meta.json').read_text(encoding='utf-8')), out

    def stream_calls(self):
        return [c for c in self.logged() if 'stream-json' in c['argv']]

    def test_happy_run_ends_done(self):
        meta, out = self.go(turn(st('running')), reply('go on'), turn(st('waiting', 1, waiting_for='plan')), reply('yes go'),
                            turn(st('done', 3)))
        self.assertEqual(meta['end_reason'], 'done')
        self.assertEqual(meta['turns'], 3)
        self.assertAlmostEqual(meta['cost_usd'], 0.03)
        for key in ('project', 'folder', 'legion_home', 'seed_commit', 'started', 'ended', 'resume', 'duration_s'):
            self.assertIn(key, meta)
        questions = json.loads((out / 'questions.json').read_text(encoding='utf-8'))
        self.assertIn({'turn': 2, 'waiting_for': 'plan', 'message': 'hi', 'reply': 'yes go'}, questions)
        lines = [json.loads(x) for x in (out / 'turns.jsonl').read_text(encoding='utf-8').splitlines()]
        self.assertEqual({x['turn'] for x in lines}, {1, 2, 3})
        self.assertEqual(lines[0]['session'], 's1')
        self.assertIn('line', lines[0])
        self.assertIn('status: done', (out / 'state.yaml').read_text(encoding='utf-8'))
        self.assertNotIn('--resume', self.stream_calls()[0]['argv'])
        self.assertIn('--resume', self.stream_calls()[1]['argv'])

    def test_checks_md_is_never_sent(self):
        self.go(turn(st('running')), reply(), turn(st('done', 3)))
        secret = (ROOT / 'trials' / 'projects' / 'bugfix' / 'checks.md').read_text(encoding='utf-8').strip().splitlines()[0]
        for call in self.logged():
            self.assertNotIn(secret, json.dumps(call))

    def test_stuck_twice(self):
        meta, out = self.go(turn(st('stuck', current='s0')), turn(st('stuck', current='s0')))
        self.assertEqual(meta['end_reason'], 'stuck-twice')
        self.assertEqual(self.stream_calls()[1]['prompt'], 'continue')

    def test_done_setup_with_then_request_sends_continue(self):
        setup_done = {**st('done', 3), 'work_type': 'setup', 'then_request': 'fix the bug'}
        meta, _ = self.go(turn(setup_done), turn(st('done', 3)))
        self.assertEqual((meta['end_reason'], meta['turns']), ('done', 2))
        self.assertEqual(self.stream_calls()[1]['prompt'], 'continue')

    def test_done_setup_that_never_changes_is_no_progress(self):
        setup_done = {**st('done', 3), 'work_type': 'setup', 'then_request': 'fix the bug'}
        meta, _ = self.go(*[turn(setup_done)] * 5, no_progress=3)
        self.assertEqual((meta['end_reason'], meta['turns']), ('no-progress', 4))

    def test_a_new_run_after_setup_starts_its_progress_count_again(self):
        setup_done = {**st('done', 5, total=5), 'work_type': 'setup', 'then_request': 'fix the bug'}
        meta, _ = self.go(turn(setup_done), turn({**st('running', 1), 'run_id': 'r2'}), reply(), turn({**st('running', 2), 'run_id': 'r2'}),
                          reply(), turn({**st('done', 3), 'run_id': 'r2'}), no_progress=2)
        self.assertEqual(meta['end_reason'], 'done')

    def test_paused_stops(self):
        meta, _ = self.go(turn(st('paused')))
        self.assertEqual(meta['end_reason'], 'paused')

    def test_no_progress_limit(self):
        meta, _ = self.go(turn(st('running')), reply(), turn(st('running')), reply(), turn(st('running')), no_progress=3)
        self.assertEqual((meta['end_reason'], meta['turns']), ('no-progress', 3))

    def test_claude_error_ends_trial(self):
        meta, _ = self.go(turn(st('running'), is_error=True))
        self.assertEqual(meta['end_reason'], 'error')

    def test_missing_state_counts_as_no_progress(self):
        meta, out = self.go(turn(), reply(), turn(), reply(), turn(), no_progress=3)
        self.assertEqual(meta['end_reason'], 'no-progress')
        self.assertFalse((out / 'state.yaml').exists())
        self.assertIsNone(json.loads((out / 'questions.json').read_text(encoding='utf-8'))[0]['waiting_for'])

    def test_hooks_not_firing(self):
        meta, _ = self.go({'text': 'hi', 'state': st('running')})
        self.assertEqual(meta['end_reason'], 'hooks-not-firing')

    def test_time_cap(self):
        meta, _ = self.go(cap_s=0)
        self.assertEqual((meta['end_reason'], meta['turns']), ('time-cap', 0))

    def resume_run(self, *resumed):
        return self.go(turn(st('running', 1)), reply(), turn(st('waiting', 2, waiting_for='ok?')), reply('carry on'), *resumed)

    def test_resume_check_new_session_ok(self):
        meta, _ = self.resume_run(turn(st('done', 3), session_id='s2'))
        self.assertEqual(meta['end_reason'], 'done')
        self.assertTrue(meta['resume']['tried'])
        self.assertTrue(meta['resume']['ok'], meta['resume'])
        resumed = self.stream_calls()[2]
        self.assertNotIn('--resume', resumed['argv'])
        self.assertEqual(resumed['prompt'], 'continue my Legion run. carry on')

    def test_resume_check_fails_when_stage_redone(self):
        meta, _ = self.resume_run(turn(st('paused', 1)))
        self.assertTrue(meta['resume']['tried'])
        self.assertFalse(meta['resume']['ok'])
        self.assertIn('s1', meta['resume']['why'])

    def test_resume_check_passes_when_the_new_session_moves_on_to_the_next_run(self):
        setup = lambda status, done, **kw: {**st(status, done, **kw), 'work_type': 'setup', 'then_request': 'tidy'}
        meta, _ = self.go(turn(setup('running', 1)), reply(), turn(setup('waiting', 2, waiting_for='rules?')), reply('yes'),
                          turn({**st('running', 1), 'run_id': 'r2', 'work_type': 'refactor'}, session_id='s2'), reply(),
                          turn({**st('done', 3), 'run_id': 'r2', 'work_type': 'refactor'}))
        self.assertTrue(meta['resume']['ok'], meta['resume'])
        self.assertEqual(meta['end_reason'], 'done')

    def test_resume_check_starts_when_two_stages_are_done_mid_turn(self):
        # claude would run on for 60 s; the harness stops it once the state shows 2 done stages
        with mock.patch.object(run.claude, 'POLL_S', 0.2):
            meta, _ = self.go(turn(st('running', 1), later_state=st('running', 2), later_sleep=0.5, sleep=60),
                              turn(st('done', 3), session_id='s2'))
        self.assertEqual(meta['end_reason'], 'done')
        self.assertTrue(meta['resume']['tried'])
        self.assertTrue(meta['resume']['ok'], meta['resume'])
        resumed = self.stream_calls()[1]
        self.assertNotIn('--resume', resumed['argv'])
        self.assertEqual(resumed['prompt'], 'continue my Legion run')

    def test_seed_is_committed(self):
        meta, _ = self.go(turn(st('done', 3)))
        folder = Path(meta['folder'])
        self.assertTrue((folder / 'shop.py').exists())
        head = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=folder, capture_output=True, text=True).stdout.strip()
        self.assertEqual(meta['seed_commit'], head)
        status = subprocess.run(['git', 'status', '--porcelain'], cwd=folder, capture_output=True, text=True).stdout
        self.assertNotIn('shop.py', status)

    def test_preflight(self):
        self.steps({'text': 'Legion run status: none', 'user_words': True})
        self.assertEqual(run.preflight(self.results)[0], True)
        self.steps({'text': 'legion: command not found', 'user_words': True})
        self.assertFalse(run.preflight(self.results)[0])
        self.steps({'text': 'fine'})
        self.assertFalse(run.preflight(self.results)[0])

    def test_exception_still_writes_meta(self):
        with mock.patch.object(run.claude, 'reply_as_user', side_effect=RuntimeError('boom')):
            meta, out = self.go(turn(st('running')))
        self.assertEqual(meta['end_reason'], 'error')
        self.assertIn('boom', meta['exception'])
        self.assertTrue((out / 'questions.json').exists())
        self.assertTrue((out / 'state.yaml').exists())

    def test_failed_first_turn_is_error_not_hooks(self):
        meta, _ = self.go({'text': 'bad', 'is_error': True})
        self.assertEqual(meta['end_reason'], 'error')

    def test_waiting_for_only_when_waiting(self):
        _, out = self.go(turn(st('running', waiting_for='stale')), reply(), turn(st('done', 3)))
        self.assertIsNone(json.loads((out / 'questions.json').read_text(encoding='utf-8'))[0]['waiting_for'])

    def test_seed_commit_ignores_global_git_hooks(self):
        hooks = self.dir / 'hooks'
        hooks.mkdir()
        (hooks / 'pre-commit').write_text('#!/bin/sh\nexit 1\n', encoding='utf-8')
        cfg = self.dir / 'gitconfig'
        cfg.write_text(f'[core]\n\thooksPath = {hooks.as_posix()}\n', encoding='utf-8')
        with mock.patch.dict(os.environ, {'GIT_CONFIG_GLOBAL': str(cfg)}):
            meta, _ = self.go(turn(st('done', 3)))
        self.assertEqual(len(meta['seed_commit']), 40)

    def test_plugin_dir_is_passed_then_deleted_and_project_kept(self):
        meta, _ = self.go(turn(st('done', 3)))
        argv = self.stream_calls()[0]['argv']
        self.assertEqual(argv[argv.index('--plugin-dir') + 1], meta['plugin_dir'])
        self.assertNotEqual(Path(meta['plugin_dir']), ROOT)
        self.assertFalse(Path(meta['plugin_dir']).exists())
        self.assertTrue(Path(meta['folder']).is_dir())
        self.assertIsInstance(meta['plugin_dirty'], bool)

    def fake_repo(self):
        repo = self.dir / 'srcrepo'
        (repo / '.claude-plugin').mkdir(parents=True)
        (repo / 'launcher').mkdir()
        (repo / 'trials').mkdir()
        (repo / 'tests').mkdir()
        for rel in ('.claude-plugin/plugin.json', 'launcher/legion', 'trials/checks.md', 'tests/t.py', 'tracked.txt', '.gitignore'):
            (repo / rel).write_text('ignored.txt\n' if rel == '.gitignore' else 'x\n', encoding='utf-8')
        os.chmod(repo / 'launcher' / 'legion', 0o755)
        run._git(repo, 'init', '-q')
        run._git(repo, 'update-index', '--chmod=+x', '--add', 'launcher/legion')
        run._git(repo, 'add', '-A')
        run._git(repo, 'commit', '-q', '-m', 'x')
        return repo

    def test_plugin_copy_keeps_files_and_skips_trials_tests_ignored(self):
        repo = self.fake_repo()
        (repo / 'untracked.txt').write_text('u', encoding='utf-8')
        (repo / 'ignored.txt').write_text('i', encoding='utf-8')
        copy = run._plugin_copy(self.dir / 'root', repo)
        self.assertTrue((copy / '.claude-plugin' / 'plugin.json').exists())
        self.assertTrue((copy / 'tracked.txt').exists())
        self.assertTrue((copy / 'untracked.txt').exists())
        for gone in ('ignored.txt', 'trials', 'tests'):
            self.assertFalse((copy / gone).exists(), gone)
        self.assertTrue((copy / 'launcher' / 'legion').exists())
        self.assertFalse((copy / 'bin').exists())  # the plugin has no bin/ folder

    @unittest.skipIf(os.name == 'nt', 'no executable bit on Windows')
    def test_plugin_copy_keeps_executable_bit(self):
        copy = run._plugin_copy(self.dir / 'root', self.fake_repo())
        self.assertTrue(os.access(copy / 'launcher' / 'legion', os.X_OK))

    def test_plugin_dirty_flag(self):
        repo = self.fake_repo()
        self.assertFalse(run._dirty(repo))
        (repo / 'trials' / 'new.md').write_text('n', encoding='utf-8')
        (repo / 'tests' / 'new.py').write_text('n', encoding='utf-8')
        self.assertFalse(run._dirty(repo))
        (repo / 'untracked.txt').write_text('u', encoding='utf-8')
        self.assertTrue(run._dirty(repo))

    def test_error_turn_text_goes_to_meta(self):
        meta, _ = self.go(turn(st('running'), text='x' * 600, is_error=True))
        self.assertEqual(meta['exception'], 'x' * 500)

    def test_git_error_has_stderr(self):
        with self.assertRaises(RuntimeError) as cm:
            run._git(self.dir, 'rev-parse', 'HEAD')
        self.assertIn('not a git repository', str(cm.exception))

    def main(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = run.main(list(args))
        return code, out.getvalue()

    def test_cli_unknown_name_runs_nothing(self):
        with mock.patch.object(run, 'run_trial') as rt, mock.patch.object(run, 'RESULTS', self.results):
            code, text = self.main('bugfix', 'nope')
        self.assertEqual(code, 2)
        self.assertIn('unknown project: nope', text)
        rt.assert_not_called()

    def test_cli_continues_after_a_failing_trial(self):
        seen = []

        def fake(name, root, **kw):
            seen.append(name)
            if name == 'api':
                raise RuntimeError('x')
            return root / name
        with mock.patch.object(run, 'run_trial', fake), mock.patch.object(run, 'RESULTS', self.results):
            code, text = self.main('api', 'bugfix')
        self.assertEqual((seen, code), (['api', 'bugfix'], 1))
        self.assertIn("api: trial crashed: RuntimeError('x')", text)
        self.assertIn('bugfix', text)

    def test_cli_refuses_existing_results_folder(self):
        (self.results / 'x').mkdir(parents=True)
        with mock.patch.object(run, 'run_trial') as rt, mock.patch.object(run, 'RESULTS', self.results),                 mock.patch.object(run, '_stamp', return_value='x'):
            code, text = self.main('bugfix')
        self.assertEqual(code, 2)
        self.assertIn('already exists', text)
        rt.assert_not_called()

    def test_resume_check_skips_unreadable_state(self):
        real, calls = run._load, []

        def flaky(folder):
            calls.append(1)
            return None if len(calls) == 3 else real(folder)
        with mock.patch.object(run, '_load', flaky):
            meta, _ = self.resume_run(turn(), reply(), turn(st('done', 3), session_id='s2'))
        self.assertTrue(meta['resume']['ok'], meta['resume'])

    def test_resume_without_session_id_is_error(self):
        meta, _ = self.resume_run(turn(st('running', 2), session_id=''))
        self.assertEqual(meta['end_reason'], 'error')
        self.assertIn('session', meta['exception'])


class ReadmeCommand(unittest.TestCase):
    def test_readme_command_reads_fenced_and_backticked(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            (folder / 'README.md').write_text(
                '# T\n\n## Run\n\n```\npython app.py\nsecond\n```\n\n## Test\n\nRun `pytest -q` now.\n\n## Other\n\nnone\n',
                encoding='utf-8')
            self.assertEqual(common.readme_command(folder, 'Run'), 'python app.py')
            self.assertEqual(common.readme_command(folder, 'Test'), 'pytest -q')
            self.assertIsNone(common.readme_command(folder, 'Other'))
            self.assertIsNone(common.readme_command(folder, 'Missing'))
            self.assertIsNone(common.readme_command(folder / 'nope', 'Run'))

    def test_readme_command_reads_an_indented_block(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            (folder / 'README.md').write_text(
                '# T\n\nsee `shop.total`\n\n## Run\n\n    python shop.py\n\n## Test\n\n\tpython -m unittest\n\n## Notes\n\ntext\n    not code\n',
                encoding='utf-8')
            self.assertEqual(common.readme_command(folder, 'Run'), 'python shop.py')
            self.assertEqual(common.readme_command(folder, 'Test'), 'python -m unittest')
            self.assertIsNone(common.readme_command(folder, 'Notes'))  # an indented line inside a paragraph is not a block

    def test_done_count(self):
        self.assertEqual(common.done_count(None), 0)
        self.assertEqual(common.done_count(st('running', 2)), 2)


if __name__ == '__main__':
    unittest.main()
