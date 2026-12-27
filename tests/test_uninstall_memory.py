"""solis uninstall and Claude's memory: the part says so, and memory.jsonl is copied out before Solis's folder is deleted."""
import sys, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tests'))

from uninstall_support import Sandbox  # noqa: E402
from fake_claude import FakeClaude  # noqa: E402
from installer import uninstall_local as local  # noqa: E402

MEMORY = b'{"type": "entity", "name": "Ava"}\n'
REMEMBERS = ', including what Claude remembers'


class MemoryBackup(Sandbox):
    def part(self):
        return local.home_part(self.env, {'settings_failed': False})

    def memory_install(self):
        self.make_solis()
        (self.solis / 'memory.jsonl').write_bytes(MEMORY)

    def test_label_mentions_memory_only_when_the_file_exists(self):
        self.make_solis()
        self.assertNotIn(REMEMBERS, self.part().label)
        (self.solis / 'memory.jsonl').write_bytes(MEMORY)
        self.assertIn(REMEMBERS, self.part().label)

    def test_memory_copied_above_solis_folder_before_delete(self):
        self.memory_install()
        lines = self.part().remove()
        dst = self.tmp / 'solis-memory-backup.jsonl'
        self.assertEqual(dst.read_bytes(), MEMORY)
        self.assertFalse(self.solis.exists())
        removed = next(l for l in lines if l.startswith('Removed'))
        self.assertLess(lines.index(f'Saved: what Claude remembers, copied to {dst}.'), lines.index(removed))

    def test_existing_backups_are_never_overwritten(self):
        self.memory_install()
        (self.tmp / 'solis-memory-backup.jsonl').write_bytes(b'older\n')
        (self.tmp / 'solis-memory-backup-2.jsonl').write_bytes(b'older two\n')
        lines = self.part().remove()
        self.assertEqual((self.tmp / 'solis-memory-backup.jsonl').read_bytes(), b'older\n')
        self.assertEqual((self.tmp / 'solis-memory-backup-2.jsonl').read_bytes(), b'older two\n')
        self.assertEqual((self.tmp / 'solis-memory-backup-3.jsonl').read_bytes(), MEMORY)
        self.assertIn(f"Saved: what Claude remembers, copied to {self.tmp / 'solis-memory-backup-3.jsonl'}.", lines)

    def test_failed_copy_keeps_folder_and_says_could_not(self):
        self.memory_install()
        with mock.patch.object(local.shutil, 'copyfileobj', side_effect=OSError('disk full')):
            lines = self.part().remove()
        self.assertEqual((self.solis / 'memory.jsonl').read_bytes(), MEMORY)
        self.assertEqual(len(lines), 1, lines)
        self.assertTrue(lines[0].startswith('Could not: copy what Claude remembers to ') and "Solis's folder is kept." in lines[0], lines)

    def test_failed_copy_leaves_no_partial_backup(self):
        self.memory_install()
        with mock.patch.object(local.shutil, 'copyfileobj', side_effect=OSError('disk full')):
            self.part().remove()
        self.assertEqual([p.name for p in self.tmp.glob('solis-memory-backup*')], [])

    def test_failed_copy_deletes_neither_folder_nor_command(self):
        self.memory_install()
        self.add_script()
        with mock.patch.object(local.shutil, 'copyfileobj', side_effect=OSError('disk full')):
            lines = self.part().remove()
        self.assertTrue(self.solis.is_dir() and (self.bin / 'solis').exists(), lines)
        self.assertFalse(any(l.startswith('Removed') for l in lines), lines)

    def test_backup_made_without_all(self):
        self.memory_install()
        r = self.uninstall_run(FakeClaude(), answers=['y'])
        self.assertEqual((r.code, self.solis.exists()), (0, False))
        self.assertEqual((self.tmp / 'solis-memory-backup.jsonl').read_bytes(), MEMORY)
        self.assertIn(f"copied to {self.tmp / 'solis-memory-backup.jsonl'}.", r.out)

    def test_backup_made_with_all(self):
        self.memory_install()
        r = self.uninstall_run(FakeClaude(), all_=True)
        self.assertEqual((r.code, self.solis.exists()), (0, False))
        self.assertEqual((self.tmp / 'solis-memory-backup.jsonl').read_bytes(), MEMORY)


if __name__ == '__main__':
    unittest.main()
