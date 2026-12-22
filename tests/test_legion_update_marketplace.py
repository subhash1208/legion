"""legion update when Claude Code has no Legion marketplace, or the marketplace list call fails. Temp folders only."""
import io, json, sys, tempfile, unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
sys.path.insert(0, str(Path(__file__).parent))

from installer import legion_cli
from installer.runner import Result
from test_legion_update import LIST, MARKET, MARKETS, UPDATE, Scripted, Tty, on

NOTICE = [
    "Legion's marketplace is not in Claude Code any more, so there is nothing to update.",
    'Install Legion again from a fresh copy (your settings in ~/.legion are kept):',
    '  git clone --depth 1 --branch main https://github.com/subhash1208/legion',
    '  cd legion',
]


class MissingMarketplace(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'legion-0.1.1'
        self.root.mkdir()
        self.home = Path(tmp.name) / 'legion-home'
        self.sent = []

    def call(self, cmd):
        self.sent.append(cmd)
        return 7

    def update(self, marketplaces):
        listing = Result(0, json.dumps([{'id': 'legion@legion', 'installPath': str(self.root)}]), '')
        runner = Scripted({LIST: listing, MARKETS: marketplaces})
        out = io.StringIO()
        with redirect_stdout(out):
            code = legion_cli.update({'LEGION_HOME': str(self.home)}, Tty(), runner=runner, call=self.call)
        return code, out.getvalue().splitlines(), runner

    def test_update_legion_missing_prints_reinstall_steps_and_stops(self):
        for os_name, installer in (('nt', 'powershell -ExecutionPolicy Bypass -File install.ps1'), ('posix', 'sh install.sh')):
            with self.subTest(os=os_name), on(os_name):
                listed = Result(0, json.dumps([{'name': 'other'}]), '')
                code, lines, runner = self.update(listed)
                self.assertEqual(lines, ['Updating the Legion plugin...', *NOTICE, f'  {installer}'])
                self.assertEqual(code, 1)
                self.assertEqual(runner.calls, [(MARKETS, False)])
                self.assertEqual(self.sent, [])

    def test_update_empty_marketplace_list_prints_reinstall_steps(self):
        with on('posix'):
            code, lines, runner = self.update(Result(0, '[]', ''))
        self.assertEqual(lines, ['Updating the Legion plugin...', *NOTICE, '  sh install.sh'])
        self.assertEqual((code, runner.calls, self.sent), (1, [(MARKETS, False)], []))

    def test_update_marketplace_list_failure_falls_through_to_update(self):
        (self.root / 'install.sh').write_text('# dummy installer\n', encoding='utf-8')
        for listing in (Result(1, '', 'boom'), Result(0, 'not json', ''), Result(0, '{"a": 1}', '')):
            with self.subTest(listing=listing), on('posix'):
                self.sent.clear()
                code, lines, runner = self.update(listing)
                self.assertNotIn(NOTICE[0], lines)
                self.assertEqual(runner.calls[:3], [(MARKETS, False), (MARKET, True), (UPDATE, True)])
                self.assertEqual(self.sent, [['sh', str(self.root / 'install.sh')]])
                self.assertEqual(code, 7)


if __name__ == '__main__':
    unittest.main()
