"""The `solis` function when the bin folder holds only an old `legion` shim (an install from before the rename)."""
import shutil, tempfile, unittest
from pathlib import Path

from installer.command import SCRIPT_MARKS
from tests.test_launcher_env import ROOT, launcher_env_for, line_for, line_for_script


class LegionOnlyShim(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.target, self.bin = self.tmp / 'env.sh', self.tmp / 'bin'
        self.bin.mkdir()

    def env(self, **extra):
        return {'CLAUDE_ENV_FILE': str(self.target), 'SOLIS_BIN': str(self.bin), 'PATH': str(self.tmp / 'empty'), **extra}

    def shim(self, name):
        mark = SCRIPT_MARKS[1] if name == 'legion' else SCRIPT_MARKS[0]
        for ext in ('', '.cmd'):
            (self.bin / (name + ext)).write_text(f'#!/bin/sh\n# {mark}\n', encoding='utf-8')
        return self.bin / name

    def test_legion_shim_only_points_the_function_at_the_plugin_launcher(self):
        self.shim('legion')
        self.assertTrue(launcher_env_for(ROOT, self.env()))
        self.assertEqual(self.target.read_bytes().decode('utf-8'), line_for(ROOT) + '\n')

    def test_solis_shim_wins_over_a_legion_shim(self):
        shim = self.shim('solis')
        self.shim('legion')
        self.assertTrue(launcher_env_for(ROOT, self.env()))
        self.assertEqual(self.target.read_bytes().decode('utf-8'), line_for_script(shim) + '\n')


if __name__ == '__main__':
    unittest.main()
