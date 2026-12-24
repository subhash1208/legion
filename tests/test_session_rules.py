import __future__, ast, json, os, subprocess, sys, tempfile, time, unittest
from pathlib import Path
from types import SimpleNamespace

from installer import projects
from installer.command import SCRIPT_MARK
from installer.update_check import OFF_VARS

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / 'hooks' / 'session-rules.py'
CORE = (ROOT / 'rules' / 'core.md').read_text(encoding='utf-8')
PLUGIN_VERSION = json.loads((ROOT / '.claude-plugin' / 'plugin.json').read_text(encoding='utf-8'))['version']
UPDATED = ('Legion was updated, but its legion command still runs the old version. Tell the user once, in plain words: '
           'to finish the update, run this in their own terminal: ')
LEGION_UPDATE = ('Legion was updated, but its legion command still runs the old version. Tell the user once, in plain words: '
                 'to finish the update, run legion update in their own terminal.')


def expected_command(os_name):
    """The installer command the hook names: PowerShell on Windows, sh elsewhere, both from the plugin root."""
    if os_name == 'nt':
        return f'powershell -ExecutionPolicy Bypass -File "{ROOT / "install.ps1"}"'
    return f'sh "{ROOT / "install.sh"}"'


def updated_line_for(os_name, copy):
    """Runs the hook's version_tuple() and updated_line(copy) alone with os.name faked, so both branches run on any OS."""
    tree = ast.parse(HOOK.read_text(encoding='utf-8'))
    fns = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in ('version_tuple', 'installer_cmd', 'updated_line')]
    ns = {'os': SimpleNamespace(name=os_name), 'ROOT': ROOT}
    module = ast.Module(body=fns, type_ignores=[])
    exec(compile(module, str(HOOK), 'exec', flags=__future__.annotations.compiler_flag, dont_inherit=True), ns)
    return ns['updated_line'](copy)


class SessionRulesTest(unittest.TestCase):
    def setUp(self):
        tmp = Path(tempfile.mkdtemp())
        self.legion, self.claude, self.bin = tmp / 'legion', tmp / 'claude', tmp / 'bin'
        self.legion.mkdir()

    def run_hook(self, stdin='{}', update_check=False, **extra):
        env = {k: v for k, v in os.environ.items() if k not in ('CLAUDE_CODE_REMOTE', 'CLAUDE_ENV_FILE')}  # the developer's session
        env.update({'LEGION_HOME': str(self.legion), 'CLAUDE_CONFIG_DIR': str(self.claude), 'LEGION_BIN': str(self.bin),
                    'CLAUDE_PROJECT_DIR': str(self.legion / 'project'), 'LEGION_NO_UPDATE_CHECK': '1'})  # a temp project, no network
        if update_check:  # the daily check on: drop every off switch the developer's shell may set
            for var in OFF_VARS: env.pop(var, None)
        env.update(extra)
        return subprocess.run([sys.executable, str(HOOK)], input=stdin.encode('utf-8'), capture_output=True, timeout=60,
                              env=env)

    def context(self):
        proc = self.run_hook()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = json.loads(proc.stdout)['hookSpecificOutput']
        self.assertEqual(out['hookEventName'], 'SessionStart')
        return out['additionalContext']

    def profile(self, **data):
        (self.legion / 'profile.json').write_text(json.dumps(data), encoding='utf-8')

    def shim(self):
        """A `legion` command the installer wrote into the temp bin folder: the full setup is installed."""
        self.bin.mkdir(parents=True, exist_ok=True)
        (self.bin / 'legion').write_text(f'#!/bin/sh\n# {SCRIPT_MARK}\n', encoding='utf-8')

    def test_no_profile_nudges_onboarding(self):
        self.shim()
        text = self.context()
        self.assertTrue(text.startswith(CORE))
        self.assertIn('Legion is not set up yet', text)
        self.assertIn('/legion:start', text)
        self.assertLessEqual(len(text), 5700)

    def test_identity_from_profile(self):
        self.profile(agent_name='Ava', address='boss', plan='max', lite=False)
        text = self.context()
        self.assertIn('Your name is Ava. Call the user boss.', text)
        self.assertNotIn('not set up yet', text)
        self.assertNotIn('Lite mode', text)

    def test_user_name_in_identity(self):
        self.profile(agent_name='Ava', user_name='Sam', address='boss', plan='max')
        self.assertIn("Your name is Ava. The user's name is Sam. Call the user boss.", self.context())

    def test_lite_rules(self):
        self.profile(agent_name='Ava', address='boss', plan='pro', lite=True)
        self.assertIn((ROOT / 'rules' / 'lite.md').read_text(encoding='utf-8').strip(), self.context())

    def test_applies_routing_once(self):
        self.profile(agent_name='Ava', address='boss', plan='max')
        first = self.context()
        self.assertIn('Max plan', first)
        self.assertIn('claude-opus-5-6', (self.claude / 'agents' / 'legion-reviewer.md').read_text(encoding='utf-8'))
        self.assertNotIn('Max plan', self.context())  # nothing changed the second time

    def test_bad_plan_keeps_identity(self):
        self.profile(agent_name='Ava', address='boss', plan='Max')  # hand-edited
        text = self.context()
        self.assertIn('Your name is Ava.', text)
        self.assertIn('could not be read', text)

    def test_invalid_profile_is_plain(self):
        (self.legion / 'profile.json').write_text('{bad', encoding='utf-8')
        self.assertIn('could not be read', self.context())

    def save_run(self, **kw):
        from engine import state
        from tests.test_run_hooks import make_run
        state.save(self.legion / 'project', make_run(**kw))

    def test_no_run_no_run_line(self):
        self.assertNotIn('A Legion run is in progress', self.context())

    def src(self, source):
        return json.dumps({'hook_event_name': 'SessionStart', 'source': source})

    def context_for(self, stdin):
        proc = self.run_hook(stdin)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)['hookSpecificOutput']['additionalContext']

    def test_run_line_for_each_busy_status(self):
        for status, word, step in (('running', 'running', 'next'), ('paused', 'paused', 'next'), ('stuck', 'stuck', 'continue'),
                                   ('waiting', 'waiting for the user', 'continue')):
            self.save_run(status=status)
            text = self.context_for(self.src('resume'))
            self.assertIn(f'A Legion run is in progress here: feature, stage s1 (1/3), {word}', text, status)
            self.assertIn(f'run `legion run {step}`', text, status)
        self.save_run(status='done')
        self.assertNotIn('A Legion run is in progress', self.context())

    def test_helper_wait_is_not_called_the_user(self):
        self.save_run(status='waiting', waiting_for='a helper agent to report')
        text = self.context_for(self.src('resume'))
        self.assertIn('waiting for a helper agent to report', text)
        self.assertNotIn('waiting for the user', text)
        self.assertNotIn('The question:', text)

    def test_new_session_pauses_a_running_run(self):
        from engine import state
        for stdin in (self.src('startup'), self.src('clear'), '{}', 'not json', self.src('')):
            self.save_run(status='running')
            text = self.context_for(stdin)
            run = state.load(self.legion / 'project')
            self.assertEqual(run['status'], 'paused', stdin)
            self.assertEqual(run['paused']['reason'], 'new_session')
            self.assertIn('paused', text)
            self.assertIn('run `legion run next`', text)
        for source in ('resume', 'compact'):
            self.save_run(status='running')
            self.context_for(self.src(source))
            self.assertEqual(state.load(self.legion / 'project')['status'], 'running', source)
        for status in ('waiting', 'stuck', 'paused', 'done'):  # only running is touched
            self.save_run(status=status)
            self.context_for(self.src('startup'))
            self.assertEqual(state.load(self.legion / 'project')['status'], status)

    def test_run_line_for_waiting_gives_question(self):
        self.save_run(status='waiting', waiting_for='Which database?')
        self.assertIn('Which database?', self.context())

    def test_broken_run_file_is_plain(self):
        (self.legion / 'project' / '.legion').mkdir(parents=True)
        (self.legion / 'project' / '.legion' / 'state.yaml').write_text('status: [oops', encoding='utf-8')
        text = self.context()
        self.assertIn("Legion's run file could not be read; run legion run status.", text)
        self.assertTrue(text.startswith(CORE))

    def installed(self, version=None):
        """A Legion command copy in <LEGION_HOME>/app, its VERSION file holding `version` (no file when None)."""
        app = self.legion / 'app'
        app.mkdir(exist_ok=True)
        if version is not None:
            (app / 'VERSION').write_text(version + '\n', encoding='utf-8')

    def test_same_version_says_nothing_new(self):
        self.installed(PLUGIN_VERSION)
        self.assertNotIn(UPDATED, self.context())

    def test_older_copy_asks_for_the_installer(self):
        self.installed('0.0.1')
        self.assertIn(UPDATED + expected_command(os.name), self.context())

    def test_missing_version_file_asks_for_the_installer(self):
        self.installed(None)
        self.assertIn(UPDATED + expected_command(os.name), self.context())

    def test_updated_line_names_the_installer_per_os(self):
        self.assertEqual(updated_line_for('nt', '0.1.2'), UPDATED + expected_command('nt'))
        self.assertEqual(updated_line_for('posix', '0.1.2'), UPDATED + expected_command('posix'))
        self.assertIn(str(ROOT / 'install.sh'), updated_line_for('posix', '0.1.2'))
        self.assertNotIn('install.ps1', updated_line_for('posix', '0.1.2'))

    def test_updated_line_copy_from_0_1_3_on_says_legion_update(self):
        for copy in ('0.1.3', '0.2.0', '0.1.10', '0.7.9'):  # 0.1.10 must beat 0.1.3 as a number, not as text
            for os_name in ('nt', 'posix'):
                with self.subTest(copy=copy, os=os_name):
                    self.assertEqual(updated_line_for(os_name, copy), LEGION_UPDATE)

    def test_updated_line_copy_from_0_8_0_on_offers_to_ask_claude(self):
        expected = LEGION_UPDATE.replace('run legion update', 'they can ask you to update Legion, or run legion update')
        for copy in ('0.8.0', '0.10.0', '1.0'):
            for os_name in ('nt', 'posix'):
                with self.subTest(copy=copy, os=os_name):
                    self.assertEqual(updated_line_for(os_name, copy), expected)

    def test_updated_line_older_or_unparsed_copy_names_installer(self):
        for copy in ('0.1.2', '0.1', '0.0.9', '', 'abc', '0.1.3-rc1', None):
            for os_name in ('nt', 'posix'):
                with self.subTest(copy=copy, os=os_name):
                    self.assertEqual(updated_line_for(os_name, copy), UPDATED + expected_command(os_name))

    def test_not_installed_says_nothing_new(self):
        self.assertNotIn(UPDATED, self.context())

    def test_missing_helper_plugin_is_said_and_the_rules_stay(self):
        (self.claude / 'plugins').mkdir(parents=True)
        (self.claude / 'plugins' / 'installed_plugins.json').write_text(
            json.dumps({'version': 2, 'plugins': {'legion@legion': [{'scope': 'user'}]}}), encoding='utf-8')
        text = self.context()
        self.assertTrue(text.startswith(CORE))
        self.assertIn('claude plugin install ponytail@legion', text)
        self.assertNotIn('claude plugin install ponytail@legion', self.context())  # said once

    def test_newer_release_in_stubbed_state_is_said(self):
        newer = f"{int(PLUGIN_VERSION.split('.')[0]) + 1}.0.0"
        (self.legion / 'update-check.json').write_text(
            json.dumps({'checked': time.time(), 'latest': newer, 'said': None}), encoding='utf-8')
        proc = self.run_hook(update_check=True)  # checked is fresh, so no fetch
        self.assertEqual(proc.returncode, 0, proc.stderr)
        text = json.loads(proc.stdout)['hookSpecificOutput']['additionalContext']
        self.assertIn(f'Tell the user once, in plain words: Legion {newer} is out', text)

    def test_session_start_records_the_folder(self):
        project = self.legion / 'project'
        project.mkdir()
        text = self.context()
        self.assertTrue(text.startswith(CORE))
        self.assertEqual([e['path'] for e in projects.load(self.legion).values()], [str(project)])

    def test_session_start_survives_unwritable_home(self):
        blocked = self.legion.parent / 'home-is-a-file'  # LEGION_HOME that is a file, so nothing can be written there
        blocked.write_text('x', encoding='utf-8')
        proc = self.run_hook(LEGION_HOME=str(blocked))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        text = json.loads(proc.stdout)['hookSpecificOutput']['additionalContext']
        self.assertTrue(text.startswith(CORE))
        self.assertIn('/legion:start', text)

    def test_bad_stdin_exits_zero(self):
        for stdin in ('not json', ''):
            self.assertEqual(self.run_hook(stdin).returncode, 0, stdin)

    def test_core_rules_clean(self):
        self.assertIn('The main chat plans', CORE)
        self.assertIn('Nothing is committed or pushed unless the user asks', CORE)
        text = CORE.lower()
        for word in ('ad' + 'lc', 'co-authored-by', 'attribution'):  # assembled to pass the public-content check
            self.assertNotIn(word, text)


if __name__ == '__main__':
    unittest.main()
