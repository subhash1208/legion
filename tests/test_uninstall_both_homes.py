"""B10: uninstall with both ~/.solis and ~/.legion present saves each different memory file before anything is deleted. Temp folders only."""
import unittest

from installer import uninstall_local as local
from uninstall_support import Sandbox

NEW_MEMORY, OLD_MEMORY = b'{"name": "Ava"}\n', b'{"name": "Ben"}\n'


class BothHomes(Sandbox):
    def setUp(self):
        super().setUp()
        self.env = {'CLAUDE_CONFIG_DIR': str(self.claude), 'SOLIS_BIN': str(self.bin)}  # no custom folder: both defaults count
        self.new, self.old = self.home / '.solis', self.home / '.legion'

    def install(self, folder, memory):
        folder.mkdir()
        (folder / 'profile.json').write_text('{}', encoding='utf-8')  # one Solis file makes the folder Solis's
        (folder / 'memory.jsonl').write_bytes(memory)

    def remove(self):
        return local.home_part(self.env, {'settings_failed': False}).remove()

    def test_different_memory_in_both_folders_is_saved_before_delete(self):
        self.install(self.new, NEW_MEMORY)
        self.install(self.old, OLD_MEMORY)
        lines = self.remove()
        self.assertEqual((self.home / 'solis-memory-backup.jsonl').read_bytes(), NEW_MEMORY)
        self.assertEqual((self.home / 'solis-memory-backup-2.jsonl').read_bytes(), OLD_MEMORY)
        self.assertFalse(self.new.exists())
        self.assertFalse(self.old.exists())
        saved = [i for i, l in enumerate(lines) if l.startswith('Saved:')]
        removed = [i for i, l in enumerate(lines) if l.startswith('Removed: Solis')]
        self.assertTrue(saved and removed and max(saved) < min(removed), lines)

    def test_moved_from_legion_record_counts_as_solis_and_is_removed(self):  # M5
        self.install(self.new, NEW_MEMORY)
        (self.new / 'moved-from-legion').write_text('0.9.0\n', encoding='utf-8')
        self.remove()
        self.assertFalse(self.new.exists())

    def test_identical_memory_in_both_folders_is_saved_once(self):
        self.install(self.new, NEW_MEMORY)
        self.install(self.old, NEW_MEMORY)
        self.remove()
        self.assertEqual((self.home / 'solis-memory-backup.jsonl').read_bytes(), NEW_MEMORY)
        self.assertFalse((self.home / 'solis-memory-backup-2.jsonl').exists())
        self.assertFalse(self.old.exists())


if __name__ == '__main__':
    unittest.main()
