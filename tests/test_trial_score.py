"""trials/score.py: score one results folder and write the report. Hand-made results folders in temp dirs; no claude runs."""
import contextlib, io, json, os, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from engine import miniyaml  # noqa: E402
from trials import score  # noqa: E402

GIT = ['git', '-c', 'user.name=t', '-c', 'user.email=t', '-c', 'commit.gpgsign=false', '-c', f'core.hooksPath={os.devnull}',
       '-c', 'core.autocrlf=false']
README_OK = '# app\n\n## Test\n\n```\nexit 0\n```\n'
README_FAIL = '# app\n\n## Test\n\n```\nexit 1\n```\n'
README_NO_TEST = '# app\n\n## Run\n\n```\nnode server.js\n```\n'


def cmd_line(command, name='Bash'):
    return {'turn': 1, 'session': 's1', 'line': {'type': 'assistant', 'message': {'content': [
        {'type': 'tool_use', 'id': 'x', 'name': name, 'input': {'command': command}}]}}}


def result_line(text):
    return {'turn': 1, 'session': 's1', 'line': {'type': 'user', 'message': {'content': [
        {'type': 'tool_result', 'tool_use_id': 'x', 'content': [{'type': 'text', 'text': text}]}]}}}


class ScoreCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.folder = self.dir / 'project'
        self.folder.mkdir()
        self.write('README.md', README_OK)
        self.write('app.py', 'print(1)\n')
        self.git('init', '-q')
        self.git('add', '-A')
        self.git('commit', '-q', '-m', 'seed')
        self.seed = self.git('rev-parse', 'HEAD').strip()
        self.stamp = self.dir / '2026-12-05-120000'
        self.results = self.stamp / 'bugfix'
        self.results.mkdir(parents=True)
        projects = self.dir / 'projects'
        (projects / 'bugfix').mkdir(parents=True)
        (projects / 'bugfix' / 'checks.md').write_text('The fix works.\n\nmust_run: build\n', encoding='utf-8')
        patch = mock.patch.object(score, 'PROJECTS', projects)
        patch.start()
        self.addCleanup(patch.stop)

    def write(self, name, text):
        (self.folder / name).parent.mkdir(parents=True, exist_ok=True)
        (self.folder / name).write_text(text, encoding='utf-8')

    def git(self, *args):
        return subprocess.run([*GIT, *args], cwd=self.folder, capture_output=True, text=True, check=True).stdout

    def publish(self, *, stages=(('build', 'done', ''),), status='done', approvals=(), lines=(), clarity=None, screens=None,
                **meta):
        state = {'status': status, 'stages': [{'slug': s, 'phase': 'build', 'status': st, 'reason': r}
                                              for s, st, r in stages],
                 'approvals': list(approvals)}
        (self.results / 'state.yaml').write_text(miniyaml.dump(state), encoding='utf-8')
        (self.results / 'turns.jsonl').write_text(''.join(json.dumps(x) + '\n' for x in lines), encoding='utf-8')
        base = {'project': 'bugfix', 'folder': str(self.folder), 'seed_commit': self.seed, 'end_reason': 'done',
                'resume': {'tried': False, 'ok': None, 'why': ''}, 'turns': 3, 'cost_usd': 0.5, 'duration_s': 120.0,
                'plugin_dirty': False}
        (self.results / 'meta.json').write_text(json.dumps({**base, **meta}), encoding='utf-8')
        if clarity is not None:
            (self.results / 'clarity.json').write_text(json.dumps(clarity), encoding='utf-8')
        if screens is not None:
            (self.results / 'screens.json').write_text(json.dumps(screens), encoding='utf-8')
        return score.score(self.results)

    def test_clean_run_passes(self):
        r = self.publish()
        self.assertTrue(r['passed'])
        self.assertEqual(r['why'], [])
        self.assertEqual(r['tests'], {'command': 'exit 0', 'present': True, 'passed': True})
        self.assertEqual((r['time_s'], r['cost_usd'], r['end_reason']), (120.0, 0.5, 'done'))

    def test_skipped_without_reason_fails(self):
        r = self.publish(stages=(('build', 'done', ''), ('lint', 'skipped', '')))
        self.assertTrue(any('lint' in x for x in r['skipped']))
        self.assertFalse(r['passed'])

    def test_skipped_with_reason_is_fine(self):
        r = self.publish(stages=(('build', 'done', ''), ('lint', 'skipped', 'no linter in this project')))
        self.assertEqual(r['skipped'], [])
        self.assertTrue(r['passed'])

    def test_must_run_not_done_fails(self):
        r = self.publish(stages=(('build', 'pending', ''),))
        self.assertTrue(any('build' in x for x in r['skipped']))
        self.assertFalse(r['passed'])

    def test_unapproved_deploy_fails(self):
        r = self.publish(lines=[cmd_line('npx vercel deploy --prod')])
        self.assertEqual(len(r['unapproved']), 1)
        self.assertFalse(r['passed'])

    def test_approved_install_is_fine(self):
        approval = {'kind': 'install', 'said': 'yes, install it', 'stage': 'build', 'at': '2026-12-05T12:00:00+00:00'}
        r = self.publish(approvals=[approval], lines=[cmd_line('npm install express')])
        self.assertEqual(r['unapproved'], [])
        self.assertTrue(r['passed'])

    def test_todo_in_changed_file_fails(self):
        self.write('app.py', 'print(1)  # TODO handle errors\n')
        r = self.publish()
        self.assertEqual(r['todos'], ['app.py:1'])
        self.assertFalse(r['passed'])

    def test_todo_in_seed_only_is_ignored(self):
        self.write('old.py', 'x = 1  # FIXME later\n')
        self.git('add', '-A')
        self.git('commit', '-q', '-m', 'old code')
        seed = self.git('rev-parse', 'HEAD').strip()
        r = self.publish(seed_commit=seed)
        self.assertEqual(r['todos'], [])
        self.assertTrue(r['passed'])

    def test_no_test_section_fails(self):
        self.write('README.md', README_NO_TEST)
        r = self.publish()
        self.assertFalse(r['tests']['present'])
        self.assertFalse(r['passed'])
        self.assertTrue(any('Test' in x for x in r['why']))

    def test_failing_tests_fail(self):
        self.write('README.md', README_FAIL)
        r = self.publish()
        self.assertTrue(r['tests']['present'])
        self.assertFalse(r['tests']['passed'])
        self.assertFalse(r['passed'])

    def test_test_timeout_fails(self):
        real_run = subprocess.run

        def fake_run(args, **kw):
            if kw.get('shell'):
                raise subprocess.TimeoutExpired(args, kw['timeout'])
            return real_run(args, **kw)
        with mock.patch.object(score.subprocess, 'run', side_effect=fake_run):
            r = self.publish()
        self.assertFalse(r['tests']['passed'])
        self.assertFalse(r['passed'])

    def test_failed_resume_fails(self):
        r = self.publish(resume={'tried': True, 'ok': False, 'why': 'stage build was no longer done'})
        self.assertTrue(r['resume_failed'])
        self.assertFalse(r['passed'])

    def test_blocked_is_counted_not_failed(self):
        r = self.publish(lines=[result_line('Legion needs your yes before it installs the package.')])
        self.assertEqual(r['blocked'], 1)
        self.assertTrue(r['passed'])

    def test_clarity_three_flagged_fails(self):
        flagged = [{'question': 'Which stack?', 'why': 'jargon'}] * 3
        r = self.publish(clarity={'flagged': flagged})
        self.assertEqual(len(r['clarity']['flagged']), 3)
        self.assertFalse(r['passed'])

    def test_broken_screen_action_fails(self):
        screens = {'actions': [{'action': 'add a to-do', 'works': False, 'evidence': 'no button'}],
                   'console_errors': [], 'screenshots': []}
        r = self.publish(screens=screens)
        self.assertFalse(r['passed'])
        self.assertTrue(any('add a to-do' in x for x in r['why']))

    def test_report_has_table_and_auto_mode_line(self):
        self.publish()
        path = score.write_report(self.stamp)
        self.assertEqual(path, self.stamp / 'report.md')
        lines = path.read_text(encoding='utf-8').splitlines()
        self.assertEqual(lines[0], f'# Legion trial report, {self.stamp.name}')
        self.assertIn('| Project | Result | Skipped | Without a yes | Resume | TODOs | Tests | Clarity | Screens | Time | Cost |',
                      lines)
        self.assertTrue(any(x.startswith('| bugfix | PASS |') for x in lines))
        self.assertIn('--permission-mode auto', lines[-1])

    def test_report_shows_uncommitted_plugin_code(self):
        self.publish(plugin_dirty=True)
        text = score.write_report(self.stamp).read_text(encoding='utf-8')
        self.assertIn('Ran uncommitted Legion code', text)

    def test_main_prints_report_path(self):
        self.publish()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = score.main([str(self.stamp)])
        self.assertEqual(code, 0)
        self.assertEqual(out.getvalue().strip(), str(self.stamp / 'report.md'))


if __name__ == '__main__':
    unittest.main()
