"""B6: an MCP helper still running from the old ~/.legion folder is registered again from the new folder. Temp folders only."""
import tempfile, unittest
from pathlib import Path

from fake_claude import FakeClaude
from installer import mcp
from installer.steps import Context, Options, Status
from installer.ui import Ui
from old_install_support import isolated_home


class MovedServers(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / 'home'
        self.home.mkdir()
        self.old = self.home / '.legion'
        self.solis = self.home / '.solis'
        patcher = isolated_home(self.home)
        patcher.start()
        self.addCleanup(patcher.stop)

    def old_path(self):
        return str(self.old).replace('\\', '/')

    def go(self, fake, solis=None):
        ui = Ui(False, False, out=lambda s: None, read=lambda q: '')
        env = {'SOLIS_HOME': str(solis or self.solis), 'CLAUDE_CONFIG_DIR': str(self.home / 'claude')}
        return mcp.step_mcp(Context(ui, fake, env, Options()))

    def test_server_running_from_the_old_folder_is_removed_and_added_again(self):
        fake = FakeClaude(mcps=['memory'], commands={'memory': f'node {self.old_path()}/app/mcp/memory/index.js'})
        o = self.go(fake)
        self.assertEqual(o.status, Status.DONE, o.message)
        self.assertEqual([m[:4] for m in fake.mutations if m[:3] == ['claude', 'mcp', 'remove']], [['claude', 'mcp', 'remove', 'memory']])
        self.assertEqual(fake.commands['memory'].count(self.old_path()), 0)
        self.assertIn('Added: memory, sequential-thinking.', o.message)
        self.assertIn('Moved to the new folder: memory', o.message)

    def test_failed_remove_keeps_the_old_registration_and_reports_it(self):
        fake = FakeClaude(mcps=['memory'], commands={'memory': f'node {self.old_path()}/x.js'}, fail=[('claude', 'mcp', 'remove')])
        o = self.go(fake)
        self.assertEqual(o.status, Status.FAILED)
        self.assertIn('memory: could not remove its old registration', o.message)
        self.assertIn('memory', fake.mcps)
        self.assertEqual([m for m in fake.mutations if m[:3] == ['claude', 'mcp', 'add'] and 'memory' in m], [])

    def test_server_already_in_the_folder_in_use_is_left_as_it_is(self):
        fake = FakeClaude(mcps=['memory', 'sequential-thinking'], commands={'memory': f'node {self.solis}/x.js'})
        o = self.go(fake)
        self.assertIn('Already set up, left as it is: memory', o.message)
        self.assertEqual([m for m in fake.mutations if m[:3] == ['claude', 'mcp', 'remove']], [])

    def test_old_folder_is_the_folder_in_use_so_nothing_moves(self):
        fake = FakeClaude(mcps=['memory', 'sequential-thinking'], commands={'memory': f'node {self.old_path()}/x.js'})
        o = self.go(fake, solis=self.old)
        self.assertIn('Already set up, left as it is: memory', o.message)
        self.assertEqual([m for m in fake.mutations if m[:3] == ['claude', 'mcp', 'remove']], [])


if __name__ == '__main__':
    unittest.main()
