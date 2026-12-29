"""Installer core: plain-words output, runner, paths and the step loop."""
import io, json, os, subprocess, sys, tempfile, unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from installer import main, paths, runner, steps, ui  # noqa: E402
from installer.steps import Outcome, Status, Step  # noqa: E402


def fail_read(prompt):
    raise AssertionError('read must not be called')


class Spy:
    def __init__(self, events):
        self.events = events

    def __enter__(self):
        self.events.append('enter')
        return self

    def __exit__(self, *exc):
        self.events.append('exit')


def fake(key, status, mandatory=True, log=None, message=''):
    def run(ctx):
        if log is not None: log.append(key)
        if isinstance(status, Exception): raise status
        return Outcome(status, message)
    return Step(key, f'Title {key}', f'Why {key}', mandatory, run)


def isolated_env(home: Path) -> dict:
    """Solis, Claude and bin folders all under a temp folder, never the real home."""
    return {'SOLIS_HOME': str(home / 'solis'), 'CLAUDE_CONFIG_DIR': str(home / 'claude'), 'SOLIS_BIN': str(home / 'bin')}


def run_main(step_list, argv=(), env=None):
    buf = io.StringIO()
    saved = main.STEPS
    main.STEPS = step_list
    try:
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(buf):
            code = main.main(list(argv), runner=runner.Runner(), ui=ui.Ui(True, False), env=env or isolated_env(Path(tmp)))
    finally:
        main.STEPS = saved
    return code, buf.getvalue()


class UiTest(unittest.TestCase):
    def test_no_tty_no_yes_declines_without_reading(self):
        self.assertFalse(ui.Ui(False, False, read=fail_read).ask_yes_no('x'))

    def test_assume_yes_accepts(self):
        self.assertTrue(ui.Ui(True, False, read=fail_read).ask_yes_no('x'))

    def test_choose_returns_key_never_preselects(self):
        opts = [('a', 'first'), ('b', 'second')]
        answers = iter(['', '2'])
        u = ui.Ui(False, True, out=lambda s: None, read=lambda p: next(answers))
        self.assertEqual(u.choose('q', opts), 'b')  # empty input re-asked, not defaulted
        self.assertIsNone(ui.Ui(False, False, read=fail_read).choose('q', opts))

    def test_choose_returns_none_on_eof(self):
        def eof(prompt): raise EOFError
        self.assertIsNone(ui.Ui(False, True, out=lambda s: None, read=eof).choose('q', [('a', 'x'), ('b', 'y')]))

    def test_ask_yes_no_returns_default_on_eof(self):
        def eof(prompt): raise EOFError
        self.assertTrue(ui.Ui(False, True, out=lambda s: None, read=eof).ask_yes_no('x', default=True))
        self.assertFalse(ui.Ui(False, True, out=lambda s: None, read=eof).ask_yes_no('x'))

    def test_step_prints_title_and_why(self):
        lines = []
        ui.Ui(True, False, out=lines.append).step(2, 4, 'Add plugins', 'These add skills')
        text = '\n'.join(lines)
        for s in ('Step 2 of 4', 'Add plugins', 'These add skills'): self.assertIn(s, text)


class LineTest(unittest.TestCase):
    def test_line_check_only_already_says_checked(self):
        self.assertEqual(main.line(Outcome(Status.ALREADY, 'In use: Git'), check_only=True), 'Checked. In use: Git')

    def test_line_check_only_done_keeps_done_wording(self):
        self.assertEqual(main.line(Outcome(Status.DONE, 'Installed Git'), check_only=True), 'Done. Installed Git')

    def test_line_default_already_says_already_done(self):
        self.assertEqual(main.line(Outcome(Status.ALREADY, 'x')), 'Already done, nothing changed. x')

    def test_line_check_only_empty_message_has_no_trailing_space(self):
        self.assertEqual(main.line(Outcome(Status.ALREADY), check_only=True), 'Checked.')
        self.assertEqual(main.line(Outcome(Status.ALREADY)), 'Already done, nothing changed.')

    def test_line_check_only_leaves_skipped_and_failed_alone(self):
        self.assertEqual(main.line(Outcome(Status.SKIPPED, 'why'), check_only=True), 'Skipped: why')
        self.assertEqual(main.line(Outcome(Status.FAILED, 'broke'), check_only=True), 'Problem: broke')


class RunnerTest(unittest.TestCase):
    def test_runner_missing_program(self):
        self.assertEqual(runner.Runner().run(['definitely-not-a-program']).code, 127)

    def test_dry_runner_records_and_skips(self):
        d = runner.DryRunner()
        r = d.run(['definitely-not-a-program', 'x'], changes=True)
        self.assertEqual(r.code, 0)
        self.assertEqual(d.planned, [['definitely-not-a-program', 'x']])

    def test_dry_runner_runs_read_only_for_real(self):
        d = runner.DryRunner()
        self.assertEqual(d.run([sys.executable, '-c', 'print(7)']).out.strip(), '7')
        self.assertEqual(d.planned, [])

    def test_runner_busy_wraps_only_the_command(self):
        events = []
        r = runner.Runner(busy=lambda: Spy(events))
        self.assertEqual(r.run([sys.executable, '-c', 'pass']).code, 0)
        self.assertEqual(events, ['enter', 'exit'])

    def test_runner_missing_program_never_enters_busy(self):
        events = []
        runner.Runner(busy=lambda: Spy(events)).run(['definitely-not-a-program'])
        self.assertEqual(events, [])

    def test_runner_busy_exits_on_timeout(self):
        events = []
        with mock.patch('installer.runner.subprocess.run', side_effect=subprocess.TimeoutExpired('x', 1)):
            code = runner.Runner(busy=lambda: Spy(events)).run([sys.executable, '-c', 'pass']).code
        self.assertEqual((code, events), (124, ['enter', 'exit']))

    def test_runner_busy_exits_when_program_cannot_start(self):
        events = []
        with mock.patch('installer.runner.subprocess.run', side_effect=OSError('denied')):
            code = runner.Runner(busy=lambda: Spy(events)).run([sys.executable, '-c', 'pass']).code
        self.assertEqual((code, events), (126, ['enter', 'exit']))

    def test_runner_without_busy_still_runs(self):
        self.assertEqual(runner.Runner().run([sys.executable, '-c', 'print(3)']).out.strip(), '3')

    def test_dry_runner_skips_busy_for_changes(self):
        events = []
        d = runner.DryRunner()
        d.busy = lambda: Spy(events)
        d.run(['definitely-not-a-program', 'x'], changes=True)
        self.assertEqual((events, d.planned), ([], [['definitely-not-a-program', 'x']]))

    def test_paths_honor_env(self):
        with tempfile.TemporaryDirectory() as home, mock.patch.dict(os.environ, {'USERPROFILE': home, 'HOME': home}):
            self.assertEqual(paths.claude_home({'CLAUDE_CONFIG_DIR': '/x'}), Path('/x'))
            self.assertEqual(paths.solis_home({}), Path(home) / '.solis')
            self.assertEqual(paths.solis_home({'SOLIS_HOME': '/y'}), Path('/y'))


class MainTest(unittest.TestCase):
    def test_main_runs_steps_in_order_and_exits_0(self):
        code, out = run_main([fake('a', Status.DONE), fake('b', Status.ALREADY), fake('c', Status.SKIPPED, message='why')])
        self.assertEqual(code, 0)
        positions = [out.index(f'Step {i} of 3') for i in (1, 2, 3)]
        self.assertEqual(positions, sorted(positions))
        self.assertTrue(out.rstrip().endswith('Next: open a new terminal window, type claude and press Enter. Sign in if it asks, then say hi.'))

    def test_closing_is_not_said_after_a_dry_run_or_cloud_run(self):
        for argv in (['--dry-run'], ['--cloud']):
            with self.subTest(argv=argv):
                code, out = run_main([fake('a', Status.DONE)], argv=argv)
                self.assertEqual(code, 0)
                self.assertNotIn('say hi.', out)

    def test_failed_mandatory_step_exits_1_but_runs_the_rest(self):
        log = []
        code, out = run_main([fake('a', Status.DONE, log=log), fake('b', Status.FAILED, log=log, message='broke'),
                              fake('c', Status.DONE, log=log)])
        self.assertEqual(code, 1)
        self.assertEqual(log, ['a', 'b', 'c'])
        self.assertIn('Problem: broke', out)
        self.assertNotIn('say hi', out)

    def test_failed_optional_step_exits_0(self):
        code, _ = run_main([fake('a', Status.FAILED, mandatory=False)])
        self.assertEqual(code, 0)

    def test_step_exception_becomes_problem(self):
        code, out = run_main([fake('a', RuntimeError('boom'))])
        self.assertEqual(code, 1)
        self.assertIn('Problem:', out)
        self.assertIn('boom', out)
        self.assertNotIn('Traceback', out)

    def test_prereqs_failure_stops_everything(self):
        log = []
        code, _ = run_main([fake('prereqs', Status.FAILED, log=log), fake('plugins', Status.DONE, log=log)])
        self.assertEqual(code, 1)
        self.assertEqual(log, ['prereqs'])

    def test_every_step_has_plain_title_and_why(self):
        for s in main.STEPS:
            for text in (s.title, s.why): self.assertTrue(0 < len(text) < 200, s.key)

    def test_main_prereqs_already_prints_checked(self):
        code, out = run_main([fake('prereqs', Status.ALREADY, message='In use: Git 2.55.0')])
        self.assertEqual(code, 0)
        self.assertIn('Checked. In use: Git 2.55.0', out.splitlines())
        self.assertNotIn('Already done', out)

    def test_main_other_steps_already_keep_already_done_wording(self):
        code, out = run_main([fake('plugins', Status.ALREADY, message='all there')])
        self.assertIn('Already done, nothing changed. all there', out.splitlines())
        self.assertNotIn('Checked.', out)

    def test_main_prereqs_failed_prints_problem(self):
        code, out = run_main([fake('prereqs', Status.FAILED, message='no Git')])
        self.assertEqual(code, 1)
        self.assertIn('Problem: no Git', out.splitlines())
        self.assertNotIn('Checked.', out)

    def test_real_step_order(self):
        self.assertEqual([s.key for s in main.STEPS], ['prereqs', 'plugins', 'mcp', 'floor', 'security', 'command'])

    def test_security_flag_parsed(self):
        seen = []
        probe = Step('p', 't', 'w', True, lambda ctx: (seen.append(ctx.options), Outcome(Status.DONE, ''))[1])
        run_main([probe], ['--security', 'sandboxed', '--with', 'superpowers,pstack', '--dry-run'])
        o = seen[0]
        self.assertEqual((o.security, o.with_optional, o.dry_run), ('sandboxed', ('superpowers', 'pstack'), True))
        err = io.StringIO()
        from contextlib import redirect_stderr
        with redirect_stderr(err), self.assertRaises(SystemExit) as cm:
            main.main(['--security', 'nope'], runner=runner.Runner(), ui=ui.Ui(True, False), env={})
        self.assertEqual(cm.exception.code, 2)

    def test_auto_update_flag_parsed(self):
        seen = []
        probe = Step('p', 't', 'w', True, lambda ctx: (seen.append(ctx.options), Outcome(Status.DONE, ''))[1])
        run_main([probe], ['--auto-update'])
        run_main([probe], [])
        self.assertEqual((seen[0].auto_update, seen[1].auto_update), (True, False))

    def test_default_marketplace_source(self):
        data = ROOT / 'installer' / 'data' / 'plugins.json'
        if not data.is_file(): self.skipTest('plugins.json arrives with the plugins step')
        expected = json.loads(data.read_text(encoding='utf-8'))['legion_marketplace_source']
        seen = []
        probe = Step('p', 't', 'w', True, lambda ctx: (seen.append(ctx.options), Outcome(Status.DONE, ''))[1])
        run_main([probe])
        self.assertEqual(seen[0].marketplace_source, expected)
        run_main([probe], ['--marketplace-source', r'C:\dev\solis'])
        self.assertEqual(seen[1].marketplace_source, r'C:\dev\solis')


def record_after(argv):
    """Run main with the given flags in an isolated home; returns (exit code, installed.json data or None)."""
    with tempfile.TemporaryDirectory() as home:
        env = isolated_env(Path(home))
        code, _ = run_main([fake('a', Status.DONE)], argv, env=env)
        f = Path(env['SOLIS_HOME']) / 'installed.json'
        return code, json.loads(f.read_text(encoding='utf-8')) if f.exists() else None


class RecordTest(unittest.TestCase):
    def test_main_records_installed_git_and_user_path(self):
        code, data = record_after(['--installed', 'git=winget', '--path-added', 'C:/x'])
        self.assertEqual(code, 0)
        self.assertEqual(data['tools'], {'git': 'winget', 'user_path': ['C:/x']})

    def test_main_records_mise_tools_as_json_true(self):
        _, data = record_after(['--installed', 'mise_tools=yes'])
        self.assertIs(data['tools']['mise_tools'], True)

    def test_main_records_every_setup_flag_with_unexpanded_folders(self):
        argv = ['--installed', 'git=winget', '--installed', 'mise=winget', '--installed', 'mise_tools=yes',
                '--installed', 'claude=npm', '--path-added', '%LOCALAPPDATA%\\mise\\shims',
                '--path-added', '%USERPROFILE%\\.local\\bin', '--profile-added', '/h/.zprofile']
        _, data = record_after(argv)
        self.assertEqual(data['tools'], {'git': 'winget', 'mise': 'winget', 'mise_tools': True, 'claude': 'npm',
                                         'user_path': ['%LOCALAPPDATA%\\mise\\shims', '%USERPROFILE%\\.local\\bin'],
                                         'profile': '/h/.zprofile'})

    def test_main_without_setup_flags_writes_no_record(self):
        self.assertEqual(record_after([]), (0, None))

    def test_main_dry_run_writes_no_record(self):
        self.assertEqual(record_after(['--installed', 'git=winget', '--dry-run']), (0, None))

    def test_main_second_run_keeps_first_recorded_how(self):
        with tempfile.TemporaryDirectory() as home:
            env = isolated_env(Path(home))
            run_main([fake('a', Status.DONE)], ['--installed', 'git=winget'], env=env)
            run_main([fake('a', Status.DONE)], ['--installed', 'git=brew', '--installed', 'mise=brew'], env=env)
            data = json.loads((Path(env['SOLIS_HOME']) / 'installed.json').read_text(encoding='utf-8'))
        self.assertEqual(data['tools'], {'git': 'winget', 'mise': 'brew'})

    def test_help_does_not_mention_setup_flags(self):
        buf = io.StringIO()
        with redirect_stdout(buf), self.assertRaises(SystemExit) as cm:
            main.main(['--help'], runner=runner.Runner(), ui=ui.Ui(True, False), env={})
        self.assertEqual(cm.exception.code, 0)
        for flag in ('--installed', '--path-added', '--profile-added'):
            self.assertNotIn(flag, buf.getvalue())


if __name__ == '__main__':
    unittest.main()
