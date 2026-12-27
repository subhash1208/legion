"""B7: the command step rewrites old legion shims that Solis wrote, and never touches a legion file without a mark. Temp folders only."""
import os, tempfile, unittest
from pathlib import Path

from installer import command
from installer.runner import DryRunner
from installer.steps import Context, Options, Status
from installer.ui import Ui

OLD_MARK = '# legion: Legion settings command'
NEW_MARK = '# solis: Solis settings command'


class OldShims(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.solis, self.bin = self.tmp / 'solis home', self.tmp / 'bin dir'
        self.solis.mkdir()
        self.bin.mkdir()
        (self.solis / 'python').write_text('C:/Py thon/python.exe\n', encoding='utf-8')
        self.env = {'SOLIS_HOME': str(self.solis), 'SOLIS_BIN': str(self.bin), 'CLAUDE_CONFIG_DIR': str(self.tmp / 'claude'),
                    'PATH': str(self.bin)}

    def go(self):
        ui = Ui(True, False, out=lambda s: None, read=lambda q: '')
        return command.step_command(Context(ui, DryRunner(), self.env, Options(assume_yes=True)))

    def test_old_marked_legion_shims_are_rewritten_with_the_new_text(self):
        (self.bin / 'legion').write_text(f'#!/bin/sh\n{OLD_MARK}\nexec old\n', encoding='utf-8')
        if os.name == 'nt':  # only Windows has the .cmd commands
            (self.bin / 'legion.cmd').write_text(f'@echo off\r\nrem {OLD_MARK}\r\n', encoding='utf-8')
        self.assertNotEqual(self.go().status, Status.FAILED)
        self.assertEqual((self.bin / 'legion').read_bytes(), (self.bin / 'solis').read_bytes())
        if os.name == 'nt':
            self.assertEqual((self.bin / 'legion.cmd').read_bytes(), (self.bin / 'solis.cmd').read_bytes())

    def test_legion_shim_with_the_new_mark_is_rewritten_too(self):
        (self.bin / 'legion').write_text(f'#!/bin/sh\n{NEW_MARK}\nexec stale\n', encoding='utf-8')
        self.go()
        self.assertEqual((self.bin / 'legion').read_bytes(), (self.bin / 'solis').read_bytes())

    def test_legion_file_without_a_mark_is_never_touched(self):
        (self.bin / 'legion').write_bytes(b'#!/bin/sh\necho mine\n')
        (self.bin / 'legion.cmd').write_bytes(b'@echo mine\r\n')
        self.go()
        self.assertEqual((self.bin / 'legion').read_bytes(), b'#!/bin/sh\necho mine\n')
        self.assertEqual((self.bin / 'legion.cmd').read_bytes(), b'@echo mine\r\n')

    def test_no_legion_shim_is_created_when_there_was_none(self):
        self.go()
        self.assertFalse((self.bin / 'legion').exists())
        self.assertFalse((self.bin / 'legion.cmd').exists())
        self.assertTrue((self.bin / 'solis').exists())

    def test_solis_scripts_lists_marked_shims_of_all_four_names_in_order(self):
        (self.bin / 'legion').write_text(f'{OLD_MARK}\n', encoding='utf-8')
        (self.bin / 'solis').write_text(f'{NEW_MARK}\n', encoding='utf-8')
        (self.bin / 'legion.cmd').write_text(f'rem {NEW_MARK}\r\n', encoding='utf-8')
        (self.bin / 'solis.cmd').write_text('rem my own\r\n', encoding='utf-8')
        self.assertEqual(command.solis_scripts(self.env), [self.bin / 'solis', self.bin / 'legion', self.bin / 'legion.cmd'])


if __name__ == '__main__':
    unittest.main()
