"""End to end from an 0.8.1-shaped home: install moves it to ~/.solis, uninstall removes both names. Temp folders, fakes only."""
import io, json, os, tempfile, unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from fake_claude import FakeClaude
from installer import main as installer_main, move_home, paths, uninstall as walk, uninstall_local
from installer.ui import Ui
from old_install_support import LEGION_HOME_FILES, OLD_RULES, LEGION_SHIM, isolated_home, old_home, snapshot
from test_installer_e2e import Fake
from uninstall_support import Tty

ROOT = Path(__file__).resolve().parents[1]
OLD_AGENTS = sorted(p.stem for p in (ROOT / 'agent-templates').glob('*.md'))
ROUTED = '---\nname: legion-{n}\n---\n<!-- legion-routed 0.8.1 -->\n# old {n}\n'
OLD_FILES = {**LEGION_HOME_FILES, 'approvals-asks.json': '{"asks": ["git push"]}\n'}
HELPERS = ['ponytail@legion', 'property-based-testing@legion', 'mutation-testing@legion']
OLD_PLUGINS = ['legion@legion', 'legion-full@legion']
COMMAND_PAIRS = [('legion', 'solis')] + ([('legion.cmd', 'solis.cmd')] if os.name == 'nt' else [])
UPDATE = ['claude', 'plugin', 'update']


def unlink_now(p):
    """Stands in for the detached .cmd delete, which would outlive the test."""
    p.unlink()
    return f'Removed: {p}.'


class OldInstall(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home = self.root / 'home'
        self.home.mkdir()
        patcher = isolated_home(self.home)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.legion, self.solis = self.home / '.legion', self.home / '.solis'
        self.claude, self.bin = self.home / '.claude', self.home / 'bin'
        self.env = {'CLAUDE_CONFIG_DIR': str(self.claude), 'SOLIS_BIN': str(self.bin), 'PATH': ''}

    def build_old(self):
        """Writes ~/.legion, ~/.claude and ~/bin as 0.8.1 left them."""
        old_home(self.legion, OLD_FILES)
        mcp = self.legion / 'mcp' / 'node_modules' / '@modelcontextprotocol' / 'server-memory' / 'dist'
        mcp.mkdir(parents=True)
        (mcp / 'index.js').write_text('// 0.8.1\n', encoding='utf-8')
        self.claude.mkdir(parents=True)
        rules = {'permissions': {'allow': ['Read(~/docs/**)'], 'deny': [*OLD_RULES, 'Bash(my own rule)']},
                 'extraKnownMarketplaces': {'legion': {'source': {'source': 'github', 'repo': 'subhash1208/legion'}}}}
        (self.claude / 'settings.json').write_text(json.dumps(rules), encoding='utf-8')
        (self.claude / 'settings.json.legion-backup').write_text('{"backup": true}', encoding='utf-8')
        agents = self.claude / 'agents'
        agents.mkdir()
        for n in OLD_AGENTS: (agents / f'legion-{n}.md').write_text(ROUTED.format(n=n), encoding='utf-8')
        (agents / 'legion-mine.md').write_text('# my own agent, no mark\n', encoding='utf-8')
        self.bin.mkdir()
        (self.bin / 'legion').write_text(LEGION_SHIM, encoding='utf-8')
        (self.bin / 'legion.cmd').write_text('@echo off\r\nrem legion: Legion settings command\r\n', encoding='utf-8')
        (self.home / 'notes.txt').write_text('my own file\n', encoding='utf-8')

    def fake(self):
        server = str(self.legion / 'mcp' / 'node_modules' / '@modelcontextprotocol' / 'server-memory' / 'dist' / 'index.js')
        return Fake(plugins=[*OLD_PLUGINS, *HELPERS], marketplaces=['legion', 'claude-plugins-official'], mcps=['memory'],
                    commands={'memory': f'node {server}'})

    def install(self, fake, *args):
        out = []
        ui = Ui(True, False, out=out.append, read=lambda q: '')
        with mock.patch.object(installer_main, 'DryRunner', lambda: fake):
            code = installer_main.main(['--yes', *args], runner=fake, ui=ui, env=self.env)
        return code, ''.join(out)

    def uninstall(self, fake):
        with mock.patch.object(uninstall_local, '_delete_script', unlink_now), redirect_stdout(io.StringIO()):
            return walk.uninstall(self.env, Tty(), all_=True, dry_run=False, run=fake, ask=lambda q: '',
                                  confirm=lambda q: True, call=lambda argv: 0)


class InstallFromOldHome(OldInstall):
    def test_install_moves_settings_and_leaves_the_old_folder_as_it_was(self):
        self.build_old()
        before = snapshot(self.legion)
        code, out = self.install(self.fake(), '--security', 'manual')
        self.assertEqual(code, 0)
        self.assertIn('Copied your settings from ~/.legion to ~/.solis', out)
        after = snapshot(self.legion)  # the receipt is written before the move, so installed.json may change
        self.assertEqual({k: v for k, v in after.items() if k != 'installed.json'}, {k: v for k, v in before.items() if k != 'installed.json'})
        self.assertTrue(paths.is_own(self.solis))
        for name in ('profile.json', 'approvals-asks.json', 'memory.jsonl'):
            self.assertEqual((self.solis / name).read_bytes(), (self.legion / name).read_bytes(), name)
        self.assertEqual(json.loads((self.solis / 'security.json').read_text(encoding='utf-8'))['mode'], 'manual')
        self.assertFalse((self.home / '.solis.new-from-legion').exists())

    def test_plugins_are_updated_and_none_is_removed(self):
        self.build_old()
        fake = self.fake()
        self.install(fake)
        self.assertIn('solis@legion', fake.plugins)
        for old in OLD_PLUGINS: self.assertIn(old, fake.plugins)
        self.assertEqual([m for m in fake.mutations if m[:3] == UPDATE], [[*UPDATE, p] for p in OLD_PLUGINS])
        self.assertEqual([m for m in fake.mutations if m[:3] == ['claude', 'plugin', 'uninstall']], [])

    def test_agents_and_commands_follow_the_new_folder(self):
        self.build_old()
        self.install(self.fake())
        names = sorted(p.name for p in (self.claude / 'agents').iterdir())
        self.assertEqual(names, sorted([*(f'solis-{n}.md' for n in OLD_AGENTS), 'legion-mine.md']))
        for old, new in COMMAND_PAIRS:
            self.assertEqual((self.bin / old).read_bytes(), (self.bin / new).read_bytes(), old)
        self.assertIn((self.solis / 'app').as_posix(), (self.bin / 'solis').read_text(encoding='utf-8'))

    def test_helper_tool_is_registered_again_from_the_new_folder(self):
        self.build_old()
        fake = self.fake()
        self.install(fake)
        self.assertIn('memory', fake.mcps)
        self.assertIn(str(self.solis / 'mcp'), fake.commands['memory'])
        self.assertNotIn(str(self.legion), fake.commands['memory'])

    def test_user_settings_and_files_are_kept_and_no_second_backup_is_made(self):
        self.build_old()
        self.install(self.fake())
        settings = json.loads((self.claude / 'settings.json').read_text(encoding='utf-8'))
        self.assertIn('Bash(my own rule)', settings['permissions']['deny'])
        self.assertEqual(settings['permissions']['allow'], ['Read(~/docs/**)'])
        self.assertFalse((self.claude / 'settings.json.solis-backup').exists())
        self.assertEqual((self.claude / 'settings.json.legion-backup').read_text(encoding='utf-8'), '{"backup": true}')
        self.assertEqual((self.home / 'notes.txt').read_text(encoding='utf-8'), 'my own file\n')

    def test_second_run_changes_no_file_and_duplicates_nothing(self):
        self.build_old()
        fake = self.fake()
        self.install(fake)
        before, plugins, mcps = snapshot(self.home), list(fake.plugins), list(fake.mcps)
        fake.mutations.clear()
        code, _ = self.install(fake)
        self.assertEqual(code, 0)
        self.assertEqual(snapshot(self.home), before)
        self.assertEqual((fake.plugins, fake.mcps), (plugins, mcps))
        self.assertEqual(len(set(fake.plugins)), len(fake.plugins))
        self.assertEqual([m for m in fake.mutations if m[:3] != UPDATE], [])

    def test_failed_copy_goes_on_with_the_old_folder_and_a_later_run_finishes_the_move(self):
        self.build_old()
        with mock.patch.object(move_home.shutil, 'copytree', side_effect=OSError('disk full')):
            code, out = self.install(self.fake())
        self.assertEqual(code, 0)
        self.assertIn('Could not copy your settings to ~/.solis (disk full), so Solis keeps using ~/.legion.', out)
        self.assertFalse(self.solis.exists())
        code, out = self.install(self.fake())
        self.assertEqual(code, 0)
        self.assertIn('Copied your settings from ~/.legion to ~/.solis', out)
        self.assertTrue(paths.is_own(self.solis))
        self.assertEqual((self.solis / 'approvals-asks.json').read_bytes(), (self.legion / 'approvals-asks.json').read_bytes())


class UninstallAll(OldInstall):
    def test_uninstall_everything_leaves_no_marked_file_and_keeps_the_users_own(self):
        self.build_old()
        self.install(self.fake())
        fake = self.fake()
        self.uninstall(fake)
        self.assertFalse(self.solis.exists())
        self.assertFalse(self.legion.exists())
        for name in ('solis', 'legion', 'solis.cmd', 'legion.cmd'):
            self.assertFalse((self.bin / name).exists(), name)
        self.assertEqual([p.name for p in (self.claude / 'agents').iterdir()], ['legion-mine.md'])
        self.assertEqual([p for p in fake.plugins if p.endswith('@legion')], [])
        self.assertNotIn('legion', fake.marketplaces)
        self.assertEqual([m for m in ('memory', 'sequential-thinking') if m in fake.mcps], [])
        settings = (self.claude / 'settings.json').read_text(encoding='utf-8')
        self.assertNotIn('~/.legion', settings)
        self.assertIn('Bash(my own rule)', settings)
        self.assertIn('Read(~/docs/**)', settings)
        self.assertFalse((self.claude / 'settings.json.legion-backup').exists())
        self.assertEqual((self.home / 'solis-memory-backup.jsonl').read_bytes(), OLD_FILES['memory.jsonl'].encode('utf-8'))
        self.assertEqual((self.home / 'notes.txt').read_text(encoding='utf-8'), 'my own file\n')


if __name__ == '__main__':
    unittest.main()
