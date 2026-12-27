"""Claude Code's address for Solis's marketplace moves to the present one: nothing is removed, and a failure leaves the old one working.

RealisticClaude behaves like claude 2.1.358 did in throwaway homes on 2026-12-27."""
import copy, json, tempfile, unittest
from pathlib import Path
from unittest import mock

from fake_claude import FakeClaude
from installer import floor, marketplace, plugins
from installer.runner import Result
from installer.steps import Context, Options, Status
from installer.ui import Ui

OLD, CODE, LIST = 'subhash1208/legion', 'subhash1208/legion-solis', 'subhash1208/legion-marketplace'
WANT = LIST + '#main'
ADD = ['claude', 'plugin', 'marketplace', 'add', WANT, '--scope', 'user']
MOVED, FAILED = 'your plugins now update from it: ' + WANT, 'the next solis update tries again'
OFFLINE = ('claude', 'plugin', 'marketplace', 'add')
ODD_ENTRIES = ({}, {'autoUpdate': True}, [], 'x', None, {'source': 'x'}, {'source': {}})


def saved(repo, ref='main', **more):
    form = {'source': 'git', 'url': repo} if repo.startswith('https://') else {'source': 'github', 'repo': repo}
    return {'source': {**form, **({'ref': ref} if ref else {})}, **more}


class RealisticClaude(FakeClaude):
    """Refuses an address the saved entry does not name, saves an entry on adding, and ignores a marketplace its entry does not match."""
    settings = known = None
    saves_entry, lists_branch, during_add = True, True, staticmethod(lambda: None)

    def entry(self):
        try: return json.loads(self.settings.read_text(encoding='utf-8')).get('extraKnownMarketplaces', {}).get('legion')
        except (OSError, ValueError, AttributeError): return None

    def working(self):
        """Whether Claude Code loads the marketplace and its plugins."""
        entry, own = self.entry(), saved(self.sources['legion'], self.refs.get('legion'))
        return 'legion' in self.marketplaces and (entry is None or isinstance(entry, dict) and entry.get('source') == own['source'])

    def run(self, argv, *, changes=False, timeout=600, env=None):
        if list(argv[:4]) == ['claude', 'plugin', 'marketplace', 'list']:
            data = [m for m in json.loads(super().run(argv).out) if m['name'] != 'legion' or self.working()]
            return Result(0, json.dumps([{k: v for k, v in m.items() if k != 'ref' or self.lists_branch} for m in data]), '')
        if list(argv[:4]) != ['claude', 'plugin', 'marketplace', 'add'] or 'legion' not in argv[4]:
            return super().run(argv, changes=changes, timeout=timeout, env=env)
        entry, (repo, _, ref) = self.entry(), argv[4].partition('#')
        if entry is not None and (not isinstance(entry, dict) or entry.get('source') != saved(repo, ref)['source']):
            self.mutations.append(list(argv))
            return Result(1, '', "Cannot add marketplace: its source doesn't match its entry")
        r = super().run(argv, changes=changes, timeout=timeout, env=env)
        if r.code == 0:
            data = json.loads(self.settings.read_text(encoding='utf-8')) if self.settings.exists() else {}
            if self.saves_entry: data.setdefault('extraKnownMarketplaces', {}).setdefault('legion', saved(repo, ref))
            self.settings.write_text(json.dumps(data), encoding='utf-8')
            self.known.write_text(json.dumps({'legion': saved(repo, ref)}), encoding='utf-8')  # a choice kept there is lost
        self.during_add()
        return r


class MoveAddress(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.claude, self.solis = Path(tmp.name) / 'claude', Path(tmp.name) / 'solis'
        (self.claude / 'plugins').mkdir(parents=True)
        self.settings, self.known = self.claude / 'settings.json', self.claude / 'plugins' / 'known_marketplaces.json'

    def computer(self, repo=OLD, ref='main', entry=..., *, fail=(), installed=True, listed=True):
        """A computer whose marketplace points at repo. entry: what settings hold, by default the matching one, None for nothing."""
        entry = saved(repo, ref) if entry is ... else entry
        self.before = {'model': 'opus', 'extraKnownMarketplaces': {'other': {'source': 'x'}, **({'legion': entry} if entry is not None else {})}}
        self.settings.write_text(json.dumps(self.before), encoding='utf-8')
        self.known.write_text(json.dumps({'legion': saved(repo, ref)} if listed else {}), encoding='utf-8')
        fake = RealisticClaude(plugins=plugins.DATA['mandatory'] if installed else (), fail=fail,
                               marketplaces=[*(['legion'] if listed else []), 'claude-plugins-official'],
                               sources={'legion': repo}, refs={'legion': ref} if ref else {})
        fake.settings, fake.known = self.settings, self.known
        return fake

    def step(self, fake, **options):
        ui = Ui(False, False, out=lambda _: None, read=lambda q: self.fail('prompted: ' + q))
        options.setdefault('marketplace_source', plugins.DATA['legion_marketplace_source'])
        env = {'CLAUDE_CONFIG_DIR': str(self.claude), 'SOLIS_HOME': str(self.solis)}
        return plugins.step_plugins(Context(ui, fake, env, Options(**options)))

    def after(self):
        return json.loads(self.settings.read_text(encoding='utf-8'))

    def entry(self):
        return self.after()['extraKnownMarketplaces'].get('legion')

    def adds(self, fake):
        return [m for m in fake.mutations if 'marketplace' in m]

    def test_every_older_address_moves_and_no_plugin_is_touched(self):
        for repo, ref in ((OLD, 'main'), (OLD, None), (CODE, 'main'), (CODE, None), (LIST, None)):
            with self.subTest(repo=repo, ref=ref):
                fake = self.computer(repo, ref)
                outcome = self.step(fake)
                self.assertEqual(outcome.status, Status.DONE)
                self.assertIn(MOVED, outcome.message)
                self.assertEqual(self.adds(fake), [ADD])
                self.assertFalse([m for m in fake.mutations if 'uninstall' in m or 'remove' in m or 'install' in m])
                self.assertEqual(self.after(), {'model': 'opus', 'extraKnownMarketplaces': {'other': {'source': 'x'}, 'legion': saved(LIST)}})
                self.assertTrue(fake.working())

    def test_an_address_saved_as_a_url_moves_too(self):
        url = 'https://github.com/Subhash1208/Legion.git'
        for ref in ('main', None):
            with self.subTest(ref=ref):
                fake = self.computer(url, ref, saved(url, ref, autoUpdate=True))
                self.assertIn(MOVED, self.step(fake).message)
                self.assertEqual(self.entry(), saved(LIST, autoUpdate=True))
                self.assertTrue(fake.working())

    def test_claude_that_lists_no_branch(self):
        fake = self.computer()
        fake.lists_branch = False
        self.known.write_text(json.dumps({'legion': saved(OLD)}), encoding='utf-8')
        self.assertIn(MOVED, self.step(fake).message)
        self.assertTrue(fake.working())
        self.assertEqual(self.step(fake).status, Status.ALREADY)  # moved once, not at every run
        for known in ('{"legion": []}', '{"legion": {"source": "x"}}', 'not json'):  # the branch cannot be known: adding again is safe
            with self.subTest(known=known):
                fake = self.computer(entry=saved(OLD, autoUpdate=True))
                fake.lists_branch, fake.during_add = False, lambda: self.known.write_text(known, encoding='utf-8')
                self.assertIn(MOVED, self.step(fake).message)
                self.assertEqual(self.entry(), saved(LIST, autoUpdate=True))
        fake = self.computer(OLD, 'develop', None)
        fake.lists_branch = False
        self.known.write_text(json.dumps({'legion': saved(OLD, 'develop')}), encoding='utf-8')
        self.step(fake)
        self.assertEqual(self.adds(fake), [])  # a chosen branch stays

    def test_automatic_updates_stay_as_they_were(self):
        for more in ({'autoUpdate': True}, {'autoUpdate': False}, {}, {'autoUpdate': True, 'later': 1}):
            with self.subTest(more=more):
                self.step(self.computer(entry=saved(OLD, **more)))
                self.assertEqual(self.entry(), saved(LIST, **more))

    def test_automatic_updates_chosen_in_the_plugin_menu_stay_on(self):
        for entry in (None, saved(OLD)):
            with self.subTest(entry=entry):
                fake = self.computer(entry=entry)
                self.known.write_text(json.dumps({'legion': {'autoUpdate': True}}), encoding='utf-8')
                self.assertIn(MOVED, self.step(fake).message)
                self.assertEqual(self.entry(), saved(LIST, autoUpdate=True))
                self.assertTrue(fake.working())

    def test_plugin_menu_choice_counts_only_without_a_word_in_settings(self):
        fake = self.computer(entry=saved(OLD, autoUpdate=False))
        self.known.write_text(json.dumps({'legion': {'autoUpdate': True}}), encoding='utf-8')
        self.step(fake)
        self.assertEqual(self.entry(), saved(LIST, autoUpdate=False))

    def test_claude_saving_no_entry_never_leaves_one_without_an_address(self):
        for more in ({'autoUpdate': True}, {}):
            with self.subTest(more=more):
                fake = self.computer(entry=saved(OLD, **more))
                fake.saves_entry = False
                self.step(fake)
                self.assertEqual(self.entry(), saved(LIST, **more))
                self.assertTrue(fake.working())

    def test_old_entry_written_back_by_another_chat_does_not_win(self):
        fake = self.computer(entry=saved(OLD, autoUpdate=True))
        fake.during_add = lambda: self.settings.write_text(json.dumps(self.before), encoding='utf-8')
        self.step(fake)
        self.assertEqual(self.entry(), saved(LIST, autoUpdate=True))
        self.assertTrue(fake.working())

    def test_other_settings_changed_during_the_move_are_kept(self):
        def change():
            self.settings.write_text(json.dumps({**self.after(), 'model': 'sonnet', 'new': 1}), encoding='utf-8')
        for fail in ((), [OFFLINE]):
            with self.subTest(fail=fail):
                fake = self.computer(entry=saved(OLD, autoUpdate=True), fail=fail)
                fake.during_add = change
                self.step(fake)
                self.assertEqual((self.after()['model'], self.after()['new']), ('sonnet', 1))
                self.assertTrue(fake.working())

    def test_second_run_changes_nothing(self):
        fake = self.computer(entry=saved(OLD, autoUpdate=True))
        self.step(fake)
        text, count = self.settings.read_bytes(), len(fake.mutations)
        self.assertEqual(self.step(fake).status, Status.ALREADY)
        self.assertEqual((self.settings.read_bytes(), len(fake.mutations)), (text, count))

    def test_unreachable_new_address_leaves_everything_as_it_was_and_says_why(self):
        for entry in (saved(OLD, autoUpdate=True), saved(OLD), None):
            with self.subTest(entry=entry):
                fake = self.computer(entry=entry, fail=[OFFLINE])
                outcome = self.step(fake)
                self.assertEqual(outcome.status, Status.SKIPPED)
                self.assertTrue(outcome.message.startswith("Solis's marketplace has a new address"))
                self.assertIn(FAILED, outcome.message)
                self.assertIn('(failed on purpose)', outcome.message)
                self.assertEqual(self.after(), self.before)
                self.assertTrue(fake.working())
                fake.fail = set()
                self.assertIn(MOVED, self.step(fake).message)

    def test_reason_is_the_line_that_says_what_went_wrong(self):
        offline = "fatal: unable to access 'https://github.com/o/r.git/': Could not resolve host: github.com"
        refused = 'Failed to add marketplace: Cannot add marketplace "legion": its source does not match'
        for output, want in ((f"Adding marketplace\u2026\n\u2718 Failed to add marketplace: Cloning into 'x'...\n{offline}\n\nPlease make sure\nand the repository exists.\n", offline),
                             (f'Adding marketplace\u2026\n\u2718 {refused}\n', refused), ('one\ntwo\n', 'two'), ('\n', '')):
            with self.subTest(want=want):
                self.assertEqual(marketplace.reason(output), want)

    def test_turning_on_automatic_updates_after_a_failed_move_names_the_address_in_use(self):
        for repo, ref in ((OLD, 'main'), (OLD, None)):
            with self.subTest(ref=ref):
                fake = self.computer(repo, ref, None, fail=[OFFLINE])
                self.assertIn('Automatic updates are on', self.step(fake, auto_update=True).message)
                self.assertEqual(self.entry(), saved(repo, ref, autoUpdate=True))
                self.assertTrue(fake.working())

    def test_turning_on_automatic_updates_elsewhere_names_that_address(self):
        for repo, ref in ((OLD, 'develop'), ('me/legion', None), ('https://github.com/me/legion.git', 'main')):
            with self.subTest(repo=repo):
                fake = self.computer(repo, ref, None)
                self.step(fake, auto_update=True)
                self.assertEqual(self.entry(), saved(repo, ref, autoUpdate=True))
                self.assertTrue(fake.working())

    def test_missing_plugins_are_still_installed_after_a_failed_move(self):
        fake = self.computer(fail=[OFFLINE], installed=False)
        self.assertEqual(self.step(fake).status, Status.DONE)
        self.assertEqual(set(fake.plugins), set(plugins.DATA['mandatory']))

    def test_exit_code_and_truth_differ(self):
        fake = self.computer(entry=saved(OLD, autoUpdate=True))  # it moved, then reported a failure
        real = RealisticClaude.run

        def failing(argv, **k):
            r = real(fake, argv, **k)
            return Result(1, '', 'late trouble') if list(argv) == ADD else r
        fake.run = failing
        self.assertIn(MOVED, self.step(fake).message)
        self.assertEqual(self.entry(), saved(LIST, autoUpdate=True))
        fake = self.computer(entry=saved(OLD, autoUpdate=True))  # it reported success, but did not move
        fake.run = lambda argv, **k: Result(0, '', '') if list(argv) == ADD else RealisticClaude.run(fake, argv, **k)
        self.assertIn(FAILED, self.step(fake).message)
        self.assertEqual(self.after(), self.before)

    def test_stopping_before_or_after_the_switch_leaves_a_working_pair(self):
        def stop(): raise KeyboardInterrupt
        for fail, want in (([OFFLINE], saved(OLD, autoUpdate=True)), ((), saved(LIST, autoUpdate=True))):
            with self.subTest(want=want):
                fake = self.computer(entry=saved(OLD, autoUpdate=True), fail=fail)
                fake.during_add = stop
                with self.assertRaises(KeyboardInterrupt): self.step(fake)
                self.assertEqual(self.entry(), want)
                self.assertTrue(fake.working())

    def test_stopping_right_after_the_entry_was_taken_out_puts_it_back(self):
        real = marketplace.save_settings

        def save_then_stop(ctx, path, merged):
            real(ctx, path, merged)
            if 'legion' not in merged['extraKnownMarketplaces']: raise KeyboardInterrupt
        with mock.patch.object(marketplace, 'save_settings', side_effect=save_then_stop), self.assertRaises(KeyboardInterrupt):
            self.step(self.computer())
        self.assertEqual(self.after(), self.before)

    def test_unreadable_settings_are_left_alone(self):
        for data in (b'{bad', b'[1, 2]', b'\xff{'):
            with self.subTest(data=data):
                fake = self.computer()
                self.settings.write_bytes(data)
                outcome = self.step(fake)
                self.assertIn(FAILED, outcome.message)
                self.assertIn('settings.json could not be read', outcome.message)
                self.assertEqual((self.adds(fake), self.settings.read_bytes()), ([], data))

    def test_odd_marketplace_settings_never_crash_the_step(self):
        for odd in ([], 'x', None):
            with self.subTest(odd=odd):
                fake = self.computer(fail=[OFFLINE])
                self.settings.write_text(json.dumps({'extraKnownMarketplaces': odd}), encoding='utf-8')
                self.assertIn(FAILED, self.step(fake).message)
                self.assertEqual(self.after(), {'extraKnownMarketplaces': odd})

    def test_entries_that_name_no_address_are_repaired(self):
        for odd in ODD_ENTRIES:
            for fail in ((), [OFFLINE]):
                with self.subTest(odd=odd, fail=fail):
                    fake = self.computer(entry=saved(OLD), fail=fail)
                    self.before['extraKnownMarketplaces']['legion'] = copy.deepcopy(odd)
                    self.settings.write_text(json.dumps(self.before), encoding='utf-8')
                    self.step(fake)
                    if fail and not isinstance(odd, dict): self.assertEqual(self.after(), self.before)  # nothing in it to keep or to repair
                    else:
                        self.assertEqual(self.entry()['source'], saved(OLD if fail else LIST)['source'])
                        self.assertTrue(fake.working())

    def test_settings_that_cannot_be_written_mean_no_try(self):
        fake = self.computer()
        with mock.patch.object(floor, 'write_json_atomic', side_effect=OSError('disk full')):
            outcome = self.step(fake)
        self.assertIn('(disk full)', outcome.message)
        self.assertEqual((outcome.status, self.adds(fake)), (Status.SKIPPED, []))
        self.assertEqual(self.after(), self.before)

    def test_entry_that_cannot_be_put_back_gives_a_fitting_warning(self):
        real = floor.write_json_atomic
        for auto, fail, words in ((True, (), f'run the installer with {marketplace.option("auto-update")}'), (True, [OFFLINE], f'run the installer with {marketplace.option("auto-update")}'),
                                  (False, [OFFLINE], 'Solis works without it')):
            with self.subTest(auto=auto, fail=fail):
                calls = []

                def second_fails(path, *a, **k):
                    if Path(path) == self.settings:
                        calls.append(path)
                        if len(calls) == 2: raise OSError('disk full')
                    return real(path, *a, **k)
                fake = self.computer(entry=saved(OLD, **({'autoUpdate': True} if auto else {})), fail=fail)
                with mock.patch.object(floor, 'write_json_atomic', side_effect=second_fails):
                    outcome = self.step(fake)
                self.assertEqual(outcome.status, Status.DONE)  # settings.json did change
                self.assertIn(words, outcome.message)
                self.assertTrue(fake.working())

    def test_dry_run_only_says_it(self):
        fake = self.computer()
        self.assertIn(f"Would move Solis's marketplace to its new address, {WANT}.", self.step(fake, dry_run=True).message)
        self.assertEqual(self.after(), self.before)

    def test_other_branches_forks_and_overrides_stay(self):
        cases = [(OLD, 'develop', {}), (CODE, 'develop', {}), ('me/legion', 'main', {}), ('me/legion', None, {}),
                 (OLD, 'main', {'marketplace_source': 'C:/dev/solis'}), (OLD, 'main', {'marketplace_source': OLD + '#main'})]
        for repo, ref, options in cases:
            with self.subTest(repo=repo, ref=ref, options=options):
                fake = self.computer(repo, ref)
                self.step(fake, **options)
                self.assertEqual((self.adds(fake), self.after()), ([], self.before))

    MISMATCHES = ((OLD, saved(LIST)), (LIST, saved(OLD)), (OLD, saved(OLD, None)), (OLD, saved(LIST, autoUpdate=True)),
                  (LIST, saved('https://github.com/' + LIST + '.git')), ('https://github.com/' + LIST + '.git', saved(LIST)),
                  (OLD, saved('https://github.com/' + OLD + '.git')))

    def test_installed_plugins_without_a_working_marketplace_get_it_back(self):
        for repo, entry in (*self.MISMATCHES, (LIST, saved(LIST, autoUpdate=True))):
            with self.subTest(repo=repo, entry=entry):
                gone = entry == saved(LIST, autoUpdate=True) and repo == LIST
                fake = self.computer(repo, 'main', entry, listed=not gone)
                self.assertFalse(fake.working())
                outcome = self.step(fake)
                self.assertEqual(outcome.status, Status.DONE)
                self.assertIn('Put back the marketplace "legion"', outcome.message)
                self.assertTrue(fake.working())
                self.assertEqual(self.entry(), {**entry, **saved(LIST)})

    def test_a_repair_that_fails_still_makes_the_old_address_work(self):
        for repo, entry in self.MISMATCHES:
            with self.subTest(repo=repo, entry=entry):
                fake = self.computer(repo, 'main', entry, fail=[OFFLINE])
                outcome = self.step(fake)
                self.assertTrue(fake.working())
                self.assertEqual((self.entry() or {}).get('autoUpdate'), entry.get('autoUpdate'))
                self.assertIn('Why the marketplace "legion" could not be added: failed on purpose.' if repo == OLD else '', outcome.message)

    def test_missing_official_marketplace_is_put_back_or_says_why_not(self):
        fake = self.computer(LIST)
        fake.marketplaces.remove('claude-plugins-official')
        self.assertIn('Put back the marketplace "claude-plugins-official"', self.step(fake).message)
        fake.marketplaces.remove('claude-plugins-official')
        fake.fail = {OFFLINE}
        outcome = self.step(fake)
        self.assertEqual(outcome.status, Status.FAILED)
        self.assertIn('Why the marketplace "claude-plugins-official" could not be added: failed on purpose.', outcome.message)

    def test_options_are_named_as_the_setup_script_of_this_system_spells_them(self):
        for system, names in (('nt', ['-AutoUpdate', '-MarketplaceSource', '-With']), ('posix', ['--auto-update', '--marketplace-source', '--with'])):
            with self.subTest(system=system), mock.patch.object(marketplace, 'os', mock.Mock()) as fake_os:
                fake_os.name = system
                self.assertEqual([marketplace.option(n) for n in ('auto-update', 'marketplace-source', 'with')], names)
        script = (Path(plugins.__file__).resolve().parents[1] / 'install.ps1').read_text(encoding='utf-8')
        for name in ('AutoUpdate', 'MarketplaceSource', 'With'): self.assertIn(f']${name}', script)

    def test_saved_fork_branch_or_unknown_kind_is_never_overwritten_and_the_ways_on_are_named(self):
        flag = marketplace.option('marketplace-source')
        for entry, words in ((saved('me/legion'), f'{flag} me/legion#main. Otherwise remove "legion"'),
                             (saved(OLD, 'develop'), f'{flag} {OLD}#develop. Otherwise remove "legion"'),
                             ({'source': {'source': 'npm', 'package': 'x'}}, "npm. To use Solis's own, remove \"legion\"")):
            for installed in (True, False):
                with self.subTest(entry=entry, installed=installed):
                    fake = self.computer(entry=entry, installed=installed, listed=installed)
                    outcome = self.step(fake)
                    self.assertEqual(outcome.status, Status.FAILED)
                    self.assertIn(words, outcome.message)
                    self.assertEqual((self.adds(fake), self.after()), ([], self.before))

    def test_fresh_install_that_fails_puts_an_older_saved_entry_back(self):
        fake = self.computer(entry=saved(OLD, None, autoUpdate=True), installed=False, listed=False, fail=[OFFLINE])
        self.assertEqual(self.step(fake).status, Status.FAILED)
        self.assertEqual(self.after(), self.before)

    def test_reason_never_holds_what_the_terminal_cannot_print(self):
        with mock.patch.object(marketplace.sys, 'stdout', mock.Mock(encoding='cp1252')):
            self.assertEqual(marketplace.reason('fatal: \ufffd \u4e2d caf\u00e9'), 'fatal: ? ? caf\u00e9')

    def test_fresh_install_over_an_older_saved_entry(self):
        fake = self.computer(entry=saved(OLD, None, autoUpdate=True), installed=False, listed=False)
        self.assertEqual(self.step(fake).status, Status.DONE)
        self.assertEqual(self.entry(), saved(LIST, autoUpdate=True))

    def test_unreadable_marketplace_list_changes_nothing(self):
        for entry in (saved(OLD), None):
            with self.subTest(entry=entry):
                fake = self.computer(entry=entry)
                real = fake.run
                fake.run = lambda argv, **k: (Result(1, '', 'busy') if list(argv[:4]) == ['claude', 'plugin', 'marketplace', 'list']
                                              else real(argv, **k))
                outcome = self.step(fake, auto_update=True)  # the address in use is not known, so none is written down
                self.assertEqual((outcome.status, self.adds(fake), self.after()), (Status.ALREADY, [], self.before))


if __name__ == '__main__':
    unittest.main()
