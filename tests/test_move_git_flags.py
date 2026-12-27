"""Item 7: every git call in move_project and the Stop hook carries -c core.fsmonitor=false. Checked from the arguments only.
Temp folders only; HOME is patched; git itself is real in the move test."""
import io, json, os, runpy, subprocess, sys, unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from engine import move_project, state
from old_install_support import isolated_home
from test_run_hooks import make_run
from tmpdir import TempDir

ROOT = Path(__file__).resolve().parents[1]
FSMONITOR_OFF = ['git', '-c', 'core.fsmonitor=false']


class Setup(unittest.TestCase):
    def setUp(self):
        tmp = TempDir()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / 'home'
        self.home.mkdir()
        patcher = isolated_home(self.home)
        patcher.start()
        self.addCleanup(patcher.stop)


class MoveGitCalls(Setup):
    def test_move_git_check_runs_with_fsmonitor_off(self):
        repo = self.home / 'repo'
        repo.mkdir()
        subprocess.run(['git', 'init', '-q'], cwd=repo, check=True, capture_output=True)
        proj = repo / 'proj'
        (proj / '.legion' / 'memory').mkdir(parents=True)
        (proj / '.legion' / 'memory' / 'notes.md').write_text('notes', encoding='utf-8')
        with mock.patch.object(move_project.subprocess, 'run', wraps=subprocess.run) as run:
            line = move_project.move(proj, {})
        self.assertTrue(line)
        argvs = [c.args[0] for c in run.call_args_list]
        self.assertTrue(argvs, 'the move made no git call, so nothing was checked')
        for argv in argvs:
            self.assertEqual(argv[:3], FSMONITOR_OFF, argv)


class StopHookGitCalls(Setup):
    def test_stop_hook_ls_files_runs_with_fsmonitor_off(self):
        project = self.home / 'work' / 'proj'
        project.mkdir(parents=True)
        state.save(project, make_run(status='done', work_type='setup', then_request='fix the bug', current=None, stage_status=('done',)))
        calls = []

        def fake_run(argv, *args, **kwargs):
            calls.append(list(argv))
            return subprocess.CompletedProcess(argv, 1, b'', b'')  # git says: not tracked
        payload = json.dumps({'cwd': str(project)}).encode('utf-8')
        out = io.StringIO()
        with mock.patch.dict(os.environ, {'CLAUDE_PROJECT_DIR': str(project)}), mock.patch.object(sys, 'path', list(sys.path)), \
                mock.patch.object(sys, 'stdin', io.TextIOWrapper(io.BytesIO(payload))), \
                mock.patch.object(subprocess, 'run', side_effect=fake_run), redirect_stdout(out):
            with self.assertRaises(SystemExit):
                runpy.run_path(str(ROOT / 'hooks' / 'run-stop.py'), run_name='__main__')
        self.assertEqual(len(calls), 2, calls)  # one per state folder name
        for argv in calls:
            self.assertEqual(argv[:3], FSMONITOR_OFF, argv)
            self.assertIn('ls-files', argv)
        self.assertEqual(json.loads(out.getvalue())['decision'], 'block')


if __name__ == '__main__':
    unittest.main()
