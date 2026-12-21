"""Plugins step: marketplaces and plugins through a fake claude."""
import atexit, json, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))

from fake_claude import FakeClaude  # noqa: E402
from installer import plugins  # noqa: E402
from installer.runner import DryRunner  # noqa: E402
from installer.steps import Context, Options, Status  # noqa: E402
from installer.ui import Ui  # noqa: E402

MANDATORY = set(plugins.DATA['mandatory'])
SUPERPOWERS, PSTACK = 'superpowers@claude-plugins-official', 'pstack@legion'
SCRATCH = tempfile.TemporaryDirectory(prefix='legion-plugins-test-')  # empty; keeps the real home out of reach
atexit.register(SCRATCH.cleanup)
KEEP = 'Keep Legion up to date automatically?'


def fresh_legion() -> str:
    """A new LEGION_HOME per call, so the install record never carries over between tests."""
    return tempfile.mkdtemp(dir=SCRATCH.name)


def go(fake, answers=(), interactive=False, home=None, legion=None, **opts):
    said, answers = [], list(answers)
    ui = Ui(False, interactive, out=said.append, read=lambda q: answers.pop(0))
    env = {'CLAUDE_CONFIG_DIR': str(home or SCRATCH.name), 'LEGION_HOME': legion or fresh_legion()}
    return plugins.step_plugins(Context(ui, fake, env, Options(**opts))), said


def go_asking(fake, home, answer='n', legion=None, **opts):
    prompts = []
    ui = Ui(False, True, out=lambda _: None, read=lambda q: (prompts.append(q), answer)[1])
    env = {'CLAUDE_CONFIG_DIR': str(home), 'LEGION_HOME': legion or fresh_legion()}
    return plugins.step_plugins(Context(ui, fake, env, Options(**opts))), prompts


class PluginsTest(unittest.TestCase):
    def test_plan_is_pure_and_skips_present(self):
        self.assertEqual(plugins.plan({'a@m'}, {'m'}, ['a@m', 'b@n']), (['n'], ['b@n']))

    def test_fresh_machine_installs_all_mandatory(self):
        f = FakeClaude()
        o, _ = go(f)
        self.assertEqual(o.status, Status.DONE)
        self.assertEqual(set(f.plugins), MANDATORY)
        self.assertEqual(set(f.marketplaces), {'legion', 'claude-plugins-official'})
        self.assertEqual(f.refs, {'legion': 'main'})

    def test_second_run_makes_no_changes(self):
        f = FakeClaude()
        go(f)
        n = len(f.mutations)
        o, _ = go(f)
        self.assertEqual(len(f.mutations), n)
        self.assertEqual(o.status, Status.ALREADY)

    def test_one_failure_does_not_stop_the_others(self):
        f = FakeClaude(fail=[('claude', 'plugin', 'install', 'ponytail@legion')])
        o, _ = go(f)
        self.assertEqual(set(f.plugins), MANDATORY - {'ponytail@legion'})
        self.assertEqual(o.status, Status.FAILED)
        self.assertIn('ponytail', o.message)
        self.assertIn('Run the installer again', o.message)

    def test_default_source_is_public_repo(self):
        f = FakeClaude()
        go(f)
        self.assertIn(['claude', 'plugin', 'marketplace', 'add', 'subhash1208/legion#main', '--scope', 'user'], f.mutations)

    def test_marketplace_source_flag_used_for_legion(self):
        f = FakeClaude()
        go(f, marketplace_source=r'C:\dev\legion')
        adds = [m[4] for m in f.mutations if m[:4] == ['claude', 'plugin', 'marketplace', 'add']]
        self.assertIn(r'C:\dev\legion', adds)
        self.assertNotIn('subhash1208/legion', adds)

    def test_optional_only_with_flag_or_yes_answer(self):
        f = FakeClaude()
        go(f, answers=['n', 'n', 'n'], interactive=True)
        self.assertFalse({SUPERPOWERS, PSTACK} & set(f.plugins))
        go(f, with_optional=('superpowers',))
        self.assertIn(SUPERPOWERS, f.plugins)
        self.assertNotIn(PSTACK, f.plugins)
        go(f, answers=['y', 'n'], interactive=True)
        self.assertIn(PSTACK, f.plugins)

    def test_optional_not_asked_without_tty(self):
        f = FakeClaude()
        o, _ = go(f)
        self.assertFalse({SUPERPOWERS, PSTACK} & set(f.plugins))
        self.assertIn('--with superpowers,pstack', o.message)

    def test_existing_user_plugin_untouched(self):
        f = FakeClaude(plugins=['context7@claude-plugins-official'], marketplaces=['claude-plugins-official'])
        go(f)
        self.assertFalse([m for m in f.mutations if 'context7@claude-plugins-official' in m])

    def test_existing_marketplace_with_other_source_is_not_used(self):
        f = FakeClaude(marketplaces=['legion'], sources={'legion': 'evil/legion'})
        o, _ = go(f)
        self.assertEqual(o.status, Status.FAILED)
        self.assertNotIn('Problem:', o.message)  # the installer adds that label once
        for part in ('evil/legion', 'subhash1208/legion', 'claude plugin marketplace remove legion'):
            self.assertIn(part, o.message)
        self.assertNotIn('ponytail@legion', f.plugins)
        self.assertIn('context7@claude-plugins-official', f.plugins)  # other marketplaces continue

    def test_same_source_spelled_differently_is_fine(self):
        f = FakeClaude(marketplaces=['legion'], sources={'legion': 'https://github.com/Subhash1208/Legion.git'})
        o, _ = go(f)
        self.assertEqual(o.status, Status.DONE)
        self.assertIn('ponytail@legion', f.plugins)

    def test_legion_override_expects_the_override(self):
        f = FakeClaude(marketplaces=['legion'])  # points at subhash1208/legion
        o, _ = go(f, marketplace_source=r'C:\dev\legion')
        self.assertIn('already points to', o.message)
        self.assertIn(r'C:\dev\legion', o.message)
        self.assertNotIn('legion@legion', f.plugins)
        f = FakeClaude(marketplaces=['legion'], sources={'legion': 'c:/dev/legion'})
        self.assertNotIn('already points to', go(f, marketplace_source=r'C:\dev\legion')[0].message)

    def test_unknown_optional_name_is_a_problem(self):
        f = FakeClaude()
        o, _ = go(f, with_optional=('nope',))
        self.assertIn('Unknown extra: nope', o.message)
        self.assertNotEqual(o.status, Status.FAILED)

    def test_dry_run_changes_nothing(self):
        class ReadsFromFake(DryRunner):  # reads come from a fake claude, never from the real machine's plugins
            def __init__(self, fake):
                super().__init__()
                self.fake = fake

            def run(self, argv, *, changes=False, timeout=600, env=None):
                return super().run(argv, changes=True) if changes else self.fake.run(argv, timeout=timeout, env=env)

        d = ReadsFromFake(FakeClaude())
        o, _ = go(d)
        self.assertTrue(d.planned)
        self.assertEqual(o.status, Status.DONE)

    def test_installed_version_not_downgraded_or_reinstalled(self):
        f = FakeClaude(plugins=['legion@legion', 'ponytail@legion'], marketplaces=['legion'])
        go(f)
        for pid in ('legion@legion', 'ponytail@legion'):
            self.assertFalse([m for m in f.mutations if pid in m])

    def test_same_plugin_name_from_any_marketplace_is_left_alone(self):
        f = FakeClaude(plugins=['ponytail@ponytail'], marketplaces=['ponytail'])
        o, _ = go(f)
        self.assertNotIn('ponytail@legion', f.plugins)
        self.assertFalse([m for m in f.mutations if 'ponytail@legion' in m])
        self.assertIn('ponytail: you also have it from ponytail. Legion adds its own copy, so it loads twice. '
                      'To keep one, run: claude plugin uninstall ponytail@ponytail', o.message)
        self.assertNotIn('left as it is', o.message)
        self.assertIn('mutation-testing@legion', f.plugins)

    def test_non_bundled_same_name_keeps_left_alone_note(self):
        f = FakeClaude(plugins=['context7@other'], marketplaces=['other'])
        o, _ = go(f)
        self.assertIn('context7: already installed from other; left as it is.', o.message)

    def test_optional_not_asked_when_same_name_installed(self):
        f = FakeClaude(plugins=['pstack@pstack-claude'], marketplaces=['pstack-claude'])
        prompts, answers = [], ['n', 'n']
        ui = Ui(False, True, out=lambda _: None, read=lambda q: (prompts.append(q), answers.pop(0))[1])
        plugins.step_plugins(Context(ui, f, {'CLAUDE_CONFIG_DIR': SCRATCH.name, 'LEGION_HOME': fresh_legion()}, Options()))
        self.assertEqual(len([q for q in prompts if 'Also install' in q]), 1)  # only superpowers is asked
        self.assertFalse([q for q in prompts if 'Also install pstack' in q])

    def test_bundled_names_match_plugin_json(self):
        self.assertEqual(plugins.BUNDLED, {'ponytail', 'property-based-testing', 'mutation-testing'})


class StepAutoUpdateTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='legion-step-test-')
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.settings = self.home / 'settings.json'

    def test_success_asks_and_notes_when_declined(self):
        o, prompts = go_asking(FakeClaude(), self.home)
        self.assertEqual(o.status, Status.DONE)
        self.assertTrue([q for q in prompts if KEEP in q])
        self.assertIn('Automatic updates are off', o.message)
        self.assertFalse(self.settings.exists())

    def test_success_with_flag_turns_on_without_asking(self):
        o, prompts = go_asking(FakeClaude(), self.home, auto_update=True)
        self.assertFalse([q for q in prompts if KEEP in q])
        self.assertIn('Automatic updates are on', o.message)
        self.assertIs(json.loads(self.settings.read_text(encoding='utf-8'))['extraKnownMarketplaces']['legion']['autoUpdate'], True)

    def test_already_installed_still_offers(self):
        f = FakeClaude()
        go(f, home=self.home)
        o, prompts = go_asking(f, self.home)
        self.assertEqual(o.status, Status.ALREADY)
        self.assertTrue([q for q in prompts if KEEP in q])

    def test_failed_install_does_not_ask_or_write(self):
        f = FakeClaude(fail=[('claude', 'plugin', 'install', 'ponytail@legion')])
        o, prompts = go_asking(f, self.home)
        self.assertEqual(o.status, Status.FAILED)
        self.assertFalse([q for q in prompts if KEEP in q])
        self.assertFalse(self.settings.exists())

    def test_local_marketplace_source_is_not_offered(self):
        o, prompts = go_asking(FakeClaude(), self.home, marketplace_source=r'C:\dev\legion')
        self.assertFalse([q for q in prompts if KEEP in q])
        self.assertNotIn('Automatic updates', o.message)


class RecordTest(unittest.TestCase):
    """The install record lists only what this run added, and never a dry run."""
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='legion-record-test-')
        self.addCleanup(tmp.cleanup)
        self.home, self.legion = Path(tmp.name) / 'claude', Path(tmp.name) / 'legion'
        self.record = self.legion / 'installed.json'

    def rec(self):
        return json.loads(self.record.read_text(encoding='utf-8')) if self.record.exists() else {}

    def test_plugins_and_marketplaces_recorded_only_when_added_now(self):
        go(FakeClaude(plugins=['ponytail@legion'], marketplaces=['legion']), home=self.home, legion=str(self.legion))
        self.assertEqual(set(self.rec()['plugins']), MANDATORY - {'ponytail@legion'})
        self.assertEqual(self.rec()['marketplaces'], ['claude-plugins-official'])

    def test_failed_plugin_install_not_recorded(self):
        f = FakeClaude(fail=[('claude', 'plugin', 'install', 'ponytail@legion')])
        go(f, home=self.home, legion=str(self.legion))
        self.assertEqual(set(self.rec()['plugins']), MANDATORY - {'ponytail@legion'})

    def test_failed_marketplace_add_not_recorded(self):
        go(FakeClaude(fail=[('claude', 'plugin', 'marketplace', 'add')]), home=self.home, legion=str(self.legion))
        self.assertNotIn('marketplaces', self.rec())
        self.assertFalse([p for p in self.rec().get('plugins', []) if p.endswith('@legion')])

    def test_dry_run_records_nothing(self):
        go(FakeClaude(), home=self.home, legion=str(self.legion), dry_run=True)
        self.assertFalse(self.record.exists())

    def test_auto_update_recorded_when_legion_marketplace_is_new(self):
        go_asking(FakeClaude(), self.home, legion=str(self.legion), auto_update=True)
        self.assertIs(self.rec()['auto_update'], True)
        self.assertNotIn('backup', self.rec())

    def test_auto_update_on_existing_legion_entry_records_backup_not_flag(self):
        self.home.mkdir()
        (self.home / 'settings.json').write_text(json.dumps({'extraKnownMarketplaces': {'legion': {'source': {'source': 'github'}}}}), encoding='utf-8')
        go_asking(FakeClaude(), self.home, legion=str(self.legion), auto_update=True)
        self.assertNotIn('auto_update', self.rec())
        self.assertEqual(self.rec()['backup'], [str(self.home / 'settings.json.legion-backup')])



if __name__ == '__main__':
    unittest.main()
