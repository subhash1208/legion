"""`solis run start` waits for a finished setup or --without-setup: a refusal changes nothing, and a no is not remembered."""
import io, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from engine import graph, run_cli, setup, state

LIFE = Path(__file__).resolve().parents[1] / 'lifecycle'
WORK_TYPES = sorted(name for name in graph.load_work_types(LIFE) if name != 'setup')
REFUSAL = ('not set up', '--without-setup')


class SetupGate(unittest.TestCase):
    def setUp(self):
        base = Path(tempfile.mkdtemp())
        self.project = base / 'my project'
        self.project.mkdir()
        self.env = {'CLAUDE_PROJECT_DIR': str(self.project), 'SOLIS_HOME': str(base / 'home')}

    def cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = run_cli.main(list(argv), env=self.env)
        return code, out.getvalue() + err.getvalue()

    def start(self, wt, *extra):
        return self.cli('start', '--work-type', wt, '--request', 'fix the login', *extra)

    def touch(self, rel, text=''):
        p = self.project / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding='utf-8')

    def snapshot(self):
        root = state.folder(self.project)
        if not root.exists():
            return {}
        return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob('*') if p.is_file()}

    def finish_run(self):
        run = state.load(self.project)
        for s in run['stages']:
            s['status'] = 'done'
        run['current'] = None
        state.save(self.project, run)
        self.assertEqual(self.cli('next')[0], 0)
        self.assertEqual(state.load(self.project)['status'], 'done')

    def assert_refused(self, wt, *extra):
        before = self.snapshot()
        code, out = self.start(wt, *extra)
        self.assertEqual(code, 2, out)
        for text in REFUSAL:
            self.assertIn(text, out)
        self.assertNotIn('Traceback', out)
        self.assertEqual(self.snapshot(), before)

    def test_empty_folder_refuses_every_work_type(self):
        for wt in WORK_TYPES:
            with self.subTest(work_type=wt):
                self.assert_refused(wt)
        self.assertIsNone(state.load(self.project))

    def test_folder_with_code_refuses_every_work_type(self):
        self.touch('app.py', 'print(1)\n')
        for wt in WORK_TYPES:
            with self.subTest(work_type=wt):
                self.assert_refused(wt)
        self.assertIsNone(state.load(self.project))

    def test_flag_starts_every_work_type_and_sets_nothing_up(self):
        for wt in WORK_TYPES:
            with self.subTest(work_type=wt):
                code, out = self.start(wt, '--without-setup', '--replace')
                self.assertEqual(code, 0, out)
                self.assertEqual(state.load(self.project)['work_type'], wt)
        self.assertIsNone(setup.load(self.project).get('set_up_at'))

    def test_flag_with_setup_work_type_is_refused(self):
        code, out = self.start('setup', '--without-setup')
        self.assertEqual(code, 2, out)
        self.assertIsNone(state.load(self.project))
        self.assertEqual(self.snapshot(), {})

    def test_setup_itself_starts_without_the_flag(self):
        code, out = self.start('setup')
        self.assertEqual(code, 0, out)
        self.assertEqual(state.load(self.project)['work_type'], 'setup')

    def test_finished_setup_lets_every_work_type_start_without_the_flag(self):
        setup.record_done(self.project, 'brownfield', 'run-1')
        for wt in WORK_TYPES:
            with self.subTest(work_type=wt):
                code, out = self.start(wt, '--replace')
                self.assertEqual(code, 0, out)

    def test_no_is_not_remembered(self):
        self.assertEqual(self.start('bugfix', '--without-setup')[0], 0)
        self.finish_run()
        self.assert_refused('bugfix')
        record = setup.load(self.project)
        self.assertIsNone(record.get('set_up_at'))
        self.assertNotIn('offered', record)

    def test_declined_record_counts_as_not_set_up(self):
        self.touch('.solis/setup.yaml', 'schema: 1\noffered: declined\n')
        self.assert_refused('bugfix')
        self.assert_refused('bugfix', '--replace')

    def test_replace_without_setup_keeps_the_old_finished_run(self):
        self.assertEqual(self.start('bugfix', '--without-setup')[0], 0)
        self.finish_run()
        old = state.load(self.project)
        self.assert_refused('poc', '--replace')
        self.assertEqual(state.load(self.project), old)
        self.assertFalse((state.folder(self.project) / 'runs').exists())

    def test_unknown_work_type_is_named_before_the_setup_gate(self):
        code, out = self.start('nope')
        self.assertEqual(code, 2)
        self.assertIn('I do not know the work type "nope"', out)
        self.assertNotIn('not set up', out)

    def test_busy_run_is_named_before_the_setup_gate(self):
        self.assertEqual(self.start('bugfix', '--without-setup')[0], 0)
        code, out = self.start('bugfix')
        self.assertEqual(code, 1)
        self.assertIn('A run is already running', out)
        self.assertNotIn('not set up', out)

    def test_start_help_names_the_flag(self):
        code, out = self.cli('start', '--help')
        self.assertEqual(code, 0)
        self.assertIn('--without-setup', out)


if __name__ == '__main__':
    unittest.main()
