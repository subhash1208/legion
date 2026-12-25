"""G1: legion update follows the renamed plugin once the marketplace offers solis. Fake runner and call; temp folders only."""
import io, json, os, subprocess, unittest

from installer.runner import Result
from test_legion_update import LIST, MARKET, MARKETS, UPDATE, Scripted, Update, on
from test_legion_update_inside import markets as released

INSTALL = ('claude', 'plugin', 'install', 'solis@legion', '--scope', 'user')
NEW = ('claude', 'plugin', 'update', 'solis@legion')
SENTENCE = ("The update did not finish and Legion's safety checks may be off, so run this in your own terminal: "
            'legion update --force\n')
OLD_CALLS = [(MARKETS, False), (MARKET, True), (UPDATE, True), (LIST + ('--json',), False)]
NEW_CALLS = [(MARKETS, False), (MARKET, True), (INSTALL, True), (NEW, True), (LIST + ('--json',), False)]


class Solis(unittest.TestCase):
    """Borrows Update's temp folders and fake installer without running its tests again."""
    script, plugin, installed, update = Update.script, Update.plugin, Update.installed, Update.update

    def setUp(self):
        Update.setUp(self)
        self.market = self.root.parent / 'market'
        (self.market / '.claude-plugin').mkdir(parents=True)
        self.new_root = self.root
        self.old_root = self.root.parent / 'old'
        self.old_root.mkdir()
        (self.old_root / 'install.sh').write_text('old', encoding='utf-8')
        self.script('install.sh')
        self.exit_code = 0

    def call(self, cmd, **kwargs):
        self.sent.append((cmd, kwargs))
        return self.exit_code

    def offer(self, text=None):
        text = json.dumps({'plugins': [{'name': 'legion'}, {'name': 'solis'}]}) if text is None else text
        (self.market / '.claude-plugin' / 'marketplace.json').write_text(text, encoding='utf-8')

    def listing(self, old=True, new=True, **old_extra):
        rows = [{'id': 'legion@legion', 'installPath': str(self.old_root), **old_extra}] if old else []
        rows += [{'id': 'solis@legion', 'installPath': str(self.new_root)}] if new else []
        return Result(0, json.dumps(rows), '')

    def go(self, replies=None, **kwargs):
        location = Result(0, json.dumps([{'name': 'legion', 'installLocation': str(self.market)}]), '')
        with on('posix'):
            return self.update({MARKETS: location, LIST: self.listing(), **(replies or {})}, **kwargs)

    def new_installer(self):
        return [(['sh', str(self.new_root / 'install.sh')], {})]

    def assert_old_flow(self):
        self.sent.clear()
        code, out, runner = self.go({LIST: Result(0, json.dumps([{'id': 'legion@legion', 'installPath': str(self.old_root)}]), '')})
        self.assertEqual((code, runner.calls), (0, OLD_CALLS))
        self.assertEqual(self.sent, [(['sh', str(self.old_root / 'install.sh')], {})])
        self.assertNotIn('solis', out)

    def assert_failed(self, result):
        code, out, _ = result
        self.assertEqual(code, 1, out)
        self.assertTrue(out.endswith(SENTENCE), out)
        self.assertEqual(out.count('safety checks may be off'), 1)

    def test_not_offered_is_exactly_the_old_update(self):
        for text in ('{"plugins": [{"name": "legion"}]}', '{"plugins": []}', '{"plugins": [{"name": "solis-x"}, {"name": "Solis"}]}',
                     '{}', '[]', 'null', '"solis"', '{"plugins": null}', '{"plugins": "solis"}', '{"plugins": {"solis": {}}}',
                     '{"plugins": ["solis"]}', '{"plugins": [{}]}', '{bad', ''):
            with self.subTest(text=text):
                self.offer(text)
                self.assert_old_flow()

    def test_missing_or_unreadable_marketplace_file_counts_as_not_offered(self):
        path = self.market / '.claude-plugin' / 'marketplace.json'
        self.assert_old_flow()  # no file
        path.write_bytes(b'\xff\xfe\x00')
        self.assert_old_flow()
        path.unlink()
        path.mkdir()
        self.assert_old_flow()

    def test_no_install_location_counts_as_not_offered(self):
        self.offer()
        self.addCleanup(os.chdir, os.getcwd())  # cleanups run last-first, so this leaves the folder before it is deleted
        os.chdir(self.market)  # a marketplace.json under the current folder must not be read
        self.market = ''
        self.assert_old_flow()

    def test_offered_installs_then_updates_and_runs_the_new_installer_whatever_the_old_plugin_is(self):
        self.offer()
        for name, listed in (('old on', self.listing(enabled=True)), ('old off', self.listing(enabled=False)),
                             ('old gone', self.listing(old=False))):
            with self.subTest(name):
                self.sent.clear()
                code, out, runner = self.go({LIST: listed})
                self.assertEqual((code, runner.calls), (0, NEW_CALLS))  # no uninstall or disable of the old plugin
                self.assertEqual(self.sent, self.new_installer())
                self.assertNotIn('safety checks may be off', out)

    def test_solis_already_installed_goes_the_same_way(self):
        self.offer()
        code, _, runner = self.go({INSTALL: Result(0, 'already installed', '')})
        self.assertEqual((code, runner.calls, self.sent), (0, NEW_CALLS, self.new_installer()))

    def test_offer_is_read_after_the_marketplace_update(self):
        test = self

        class Publishes(Scripted):
            def run(self, argv, **kwargs):
                if tuple(argv) == MARKET: test.offer()
                return super().run(argv, **kwargs)
        import test_legion_update as base
        original, base.Scripted = base.Scripted, Publishes
        self.addCleanup(setattr, base, 'Scripted', original)
        self.assertEqual(self.go()[2].calls, NEW_CALLS)

    def test_marketplace_update_failure_keeps_the_old_message_only(self):
        self.offer()
        code, out, runner = self.go({MARKET: Result(1, '', 'offline')})
        self.assertEqual((code, runner.calls), (1, OLD_CALLS[:2]))
        self.assertIn('Could not update the Legion plugin: offline', out)
        self.assertNotIn('safety checks', out)

    def test_install_failure_stops_and_says_checks_may_be_off(self):
        self.offer()
        result = self.go({INSTALL: Result(1, '', 'no such plugin')})
        self.assert_failed(result)
        self.assertIn('no such plugin', result[1])
        self.assertEqual((result[2].calls, self.sent), (NEW_CALLS[:3], []))

    def test_update_failure_stops_and_says_checks_may_be_off(self):
        self.offer()
        result = self.go({NEW: Result(1, '', 'boom')})
        self.assert_failed(result)
        self.assertEqual((result[2].calls, self.sent), (NEW_CALLS[:4], []))

    def test_plugin_not_listed_says_checks_may_be_off_and_never_runs_the_old_installer(self):
        self.offer()
        self.assert_failed(self.go({LIST: self.listing(new=False)}))
        self.assertEqual(self.sent, [])

    def test_plugin_copy_without_installer_says_checks_may_be_off(self):
        self.offer()
        (self.root / 'install.sh').unlink()
        self.assert_failed(self.go())
        self.assertEqual(self.sent, [])

    def test_installer_failure_exits_1_with_the_sentence(self):
        self.offer()
        for exit_code in (1, 3, -9):
            with self.subTest(exit_code=exit_code):
                self.exit_code = exit_code
                self.assert_failed(self.go())

    def test_up_to_date_is_success_without_the_sentence(self):
        self.offer()
        self.plugin('0.9.0')
        self.installed('0.9.0')
        code, out, _ = self.go()
        self.assertEqual((code, self.sent), (0, []))
        self.assertNotIn('safety checks may be off', out)
        self.go(force=True)
        self.assertEqual(self.sent, self.new_installer())

    def inside(self, listed):
        self.installed('0.8.1')
        self.plugin('0.9.0')
        (self.home / 'security.json').write_text('{"mode": "manual"}', encoding='utf-8')
        return self.go({MARKETS: listed}, env={'CLAUDECODE': '1', 'LEGION_HOME': str(self.home)}, stdin=io.StringIO())

    def test_inside_claude_the_new_installer_gets_no_stdin(self):
        self.offer()
        entry = json.loads(released().out)[0]
        for repo in ('subhash1208/legion', 'subhash1208/legion-solis'):
            with self.subTest(repo=repo):
                self.sent.clear()
                code, _, runner = self.inside(Result(0, json.dumps([{**entry, 'repo': repo, 'installLocation': str(self.market)}]), ''))
                self.assertEqual((code, runner.calls[-5:]), (0, NEW_CALLS))
                self.assertEqual(self.sent, [(['sh', str(self.root / 'install.sh')], {'stdin': subprocess.DEVNULL})])

    def test_inside_claude_every_blocker_still_applies_when_solis_is_offered(self):
        self.offer()
        entry = {**json.loads(released().out)[0], 'installLocation': str(self.market)}
        for change in ({'repo': 'someone/legion-solis'}, {'repo': 'subhash1208/legion-solis-x'}, {'ref': 'develop'}, {'ref': ''},
                       {'repo': 'subhash1208/legion-solis', 'ref': 'develop'}):
            with self.subTest(change=change):
                code, out, runner = self.inside(Result(0, json.dumps([{**entry, **change}]), ''))
                self.assertEqual(code, 1)
                self.assertIn('could not be confirmed', out)
                self.assertEqual([a for a, changes in runner.calls if changes], [])
        self.assertEqual(self.sent, [])

    def test_outside_claude_without_a_terminal_still_refused(self):
        self.offer()
        code, _, runner = self.go(env={'LEGION_HOME': str(self.home)}, stdin=io.StringIO())
        self.assertEqual((code, runner.calls, self.sent), (1, [], []))


if __name__ == '__main__':
    unittest.main()
