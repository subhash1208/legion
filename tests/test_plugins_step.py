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
SCRATCH = tempfile.TemporaryDirectory(prefix='solis-plugins-test-')  # empty; keeps the real home out of reach
atexit.register(SCRATCH.cleanup)
KEEP = 'Keep Solis up to date automatically?'


def fresh_solis() -> str:
    """A new SOLIS_HOME per call, so the install record never carries over between tests."""
    return tempfile.mkdtemp(dir=SCRATCH.name)


def go(fake, answers=(), interactive=False, home=None, solis=None, **opts):
    said, answers = [], list(answers)
    ui = Ui(False, interactive, out=said.append, read=lambda q: answers.pop(0))
    env = {'CLAUDE_CONFIG_DIR': str(home or SCRATCH.name), 'SOLIS_HOME': solis or fresh_solis()}
    return plugins.step_plugins(Context(ui, fake, env, Options(**opts))), said


def go_asking(fake, home, answer='n', solis=None, **opts):
    prompts = []
    ui = Ui(False, True, out=lambda _: None, read=lambda q: (prompts.append(q), answer)[1])
    env = {'CLAUDE_CONFIG_DIR': str(home), 'SOLIS_HOME': solis or fresh_solis()}
    return plugins.step_plugins(Context(ui, fake, env, Options(**opts))), prompts


class PluginsTest(unittest.TestCase):
    def test_plan_is_pure_and_skips_present(self):
        self.assertEqual(plugins.plan({'a@m'}, {'m'}, ['a@m', 'b@n']), (['n'], ['b@n']))
        self.assertEqual(plugins.plan({'a@m', 'c@x'}, set(), ['a@m', 'c@y']), (['m'], []))  # a's marketplace is gone; c is someone else's
        self.assertEqual(plugins.plan({'a@m'}, None, ['a@m', 'b@n']), (['n'], ['b@n']))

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
        self.assertIn(['claude', 'plugin', 'marketplace', 'add', 'subhash1208/legion-marketplace#main', '--scope', 'user'], f.mutations)

    def test_marketplace_source_flag_used_for_solis(self):
        f = FakeClaude()
        go(f, marketplace_source=r'C:\dev\solis')
        adds = [m[4] for m in f.mutations if m[:4] == ['claude', 'plugin', 'marketplace', 'add']]
        self.assertIn(r'C:\dev\solis', adds)
        self.assertFalse([a for a in adds if 'subhash1208/' in a])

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
        self.assertIn(plugins.option('with') + ' superpowers,pstack', o.message)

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

    def test_solis_override_expects_the_override(self):
        f = FakeClaude(marketplaces=['legion'])  # points at subhash1208/legion-marketplace
        o, _ = go(f, marketplace_source=r'C:\dev\solis')
        self.assertIn('already points to', o.message)
        self.assertIn(r'C:\dev\solis', o.message)
        self.assertNotIn('solis@legion', f.plugins)
        f = FakeClaude(marketplaces=['legion'], sources={'legion': 'c:/dev/solis'})
        self.assertNotIn('already points to', go(f, marketplace_source=r'C:\dev\solis')[0].message)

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
        f = FakeClaude(plugins=['solis@legion', 'ponytail@legion'], marketplaces=['legion'])
        go(f)
        for pid in ('solis@legion', 'ponytail@legion'):
            self.assertFalse([m for m in f.mutations if pid in m])

    def test_same_plugin_name_from_any_marketplace_is_left_alone(self):
        f = FakeClaude(plugins=['ponytail@ponytail'], marketplaces=['ponytail'])
        o, _ = go(f)
        self.assertNotIn('ponytail@legion', f.plugins)
        self.assertFalse([m for m in f.mutations if 'ponytail@legion' in m])
        self.assertIn('ponytail: already installed from ponytail; left as it is.', o.message)
        self.assertIn('mutation-testing@legion', f.plugins)

    def test_optional_not_asked_when_same_name_installed(self):
        f = FakeClaude(plugins=['pstack@pstack-claude'], marketplaces=['pstack-claude'])
        prompts, answers = [], ['n', 'n']
        ui = Ui(False, True, out=lambda _: None, read=lambda q: (prompts.append(q), answers.pop(0))[1])
        plugins.step_plugins(Context(ui, f, {'CLAUDE_CONFIG_DIR': SCRATCH.name, 'SOLIS_HOME': fresh_solis()}, Options()))
        self.assertEqual(len([q for q in prompts if 'Also install' in q]), 1)  # only superpowers is asked
        self.assertFalse([q for q in prompts if 'Also install pstack' in q])

    def test_optional_question_says_what_the_extra_is(self):
        prompts, answers = [], ['n', 'n', 'n']  # superpowers, pstack, then the auto-update question
        ui = Ui(False, True, out=lambda _: None, read=lambda q: (prompts.append(q), answers.pop(0))[1])
        plugins.step_plugins(Context(ui, FakeClaude(), {'CLAUDE_CONFIG_DIR': SCRATCH.name, 'SOLIS_HOME': fresh_solis()}, Options()))
        self.assertTrue(any(q.startswith('Also install superpowers? It adds ways of working for Claude: brainstorm, plan, '
                                         'test and debug step by step. (optional)') for q in prompts), prompts)
        self.assertTrue(any(q.startswith('Also install pstack? It adds extra skills for Claude: explain code, compare designs '
                                         'and review changes. (optional)') for q in prompts), prompts)

    def test_every_optional_extra_has_a_plain_description(self):
        self.assertEqual(set(plugins.DATA['optional_about']), set(plugins.DATA['optional']))
        for name, about in plugins.DATA['optional_about'].items():
            with self.subTest(name=name):
                self.assertTrue(about.strip() and about == about.strip() and not about.endswith('.'))


class StepAutoUpdateTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='solis-step-test-')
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
        o, prompts = go_asking(FakeClaude(), self.home, marketplace_source=r'C:\dev\solis')
        self.assertFalse([q for q in prompts if KEEP in q])
        self.assertNotIn('Automatic updates', o.message)


class RecordTest(unittest.TestCase):
    """The install record lists only what this run added, and never a dry run."""
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='solis-record-test-')
        self.addCleanup(tmp.cleanup)
        self.home, self.solis = Path(tmp.name) / 'claude', Path(tmp.name) / 'solis'
        self.record = self.solis / 'installed.json'

    def rec(self):
        return json.loads(self.record.read_text(encoding='utf-8')) if self.record.exists() else {}

    def test_plugins_and_marketplaces_recorded_only_when_added_now(self):
        go(FakeClaude(plugins=['ponytail@legion'], marketplaces=['legion']), home=self.home, solis=str(self.solis))
        self.assertEqual(set(self.rec()['plugins']), MANDATORY - {'ponytail@legion'})
        self.assertEqual(self.rec()['marketplaces'], ['claude-plugins-official'])

    def test_failed_plugin_install_not_recorded(self):
        f = FakeClaude(fail=[('claude', 'plugin', 'install', 'ponytail@legion')])
        go(f, home=self.home, solis=str(self.solis))
        self.assertEqual(set(self.rec()['plugins']), MANDATORY - {'ponytail@legion'})

    def test_failed_marketplace_add_not_recorded(self):
        go(FakeClaude(fail=[('claude', 'plugin', 'marketplace', 'add')]), home=self.home, solis=str(self.solis))
        self.assertNotIn('marketplaces', self.rec())
        self.assertFalse([p for p in self.rec().get('plugins', []) if p.endswith('@legion')])

    def test_dry_run_records_nothing(self):
        go(FakeClaude(), home=self.home, solis=str(self.solis), dry_run=True)
        self.assertFalse(self.record.exists())

    def test_auto_update_recorded_when_solis_marketplace_is_new(self):
        go_asking(FakeClaude(), self.home, solis=str(self.solis), auto_update=True)
        self.assertIs(self.rec()['auto_update'], True)
        self.assertNotIn('backup', self.rec())

    def test_auto_update_on_existing_solis_entry_records_backup_not_flag(self):
        self.home.mkdir()
        (self.home / 'settings.json').write_text(json.dumps({'extraKnownMarketplaces': {'legion': {
            'source': {'source': 'github', 'repo': 'subhash1208/legion-marketplace', 'ref': 'main'}}}}), encoding='utf-8')
        go_asking(FakeClaude(), self.home, solis=str(self.solis), auto_update=True)
        self.assertNotIn('auto_update', self.rec())
        self.assertEqual(self.rec()['backup'], [str(self.home / 'settings.json.solis-backup')])



if __name__ == '__main__':
    unittest.main()
