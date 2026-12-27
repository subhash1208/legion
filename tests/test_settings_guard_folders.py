"""A3: settings-guard reads the security mode from the folder in use, and guards both folders' pin and record. In process, temp folders."""
import importlib.util, itertools, json, os, shutil, tempfile, unittest
from pathlib import Path
from unittest import mock

from transcript_support import ROOT

import _hooklib

with mock.patch.object(_hooklib, 'run_guard'):  # the hook runs on import otherwise
    _spec = importlib.util.spec_from_file_location('settings_guard_folders', ROOT / 'hooks' / 'settings-guard.py')
    guard = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(guard)

LOOSEN, TIGHTEN = 'solis security automatic', 'solis security manual'
DEFAULTS = ('.solis', '.legion')
GUARDED = ('security.json', 'python')
BAD_RECORDS = {'missing': None, 'not json': 'not json', 'a list': '[1]', 'unknown mode': '{"mode": "yolo"}', 'directory': 'DIR'}


def blocked(found):
    return found is not None and not isinstance(found, _hooklib.Ask)


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / 'home'
        self.cwd = self.home / 'work'
        self.cwd.mkdir(parents=True)
        patcher = mock.patch.dict(os.environ, {'HOME': str(self.home), 'USERPROFILE': str(self.home)})
        patcher.start()
        self.addCleanup(patcher.stop)
        for name in ('SOLIS_HOME', 'LEGION_HOME', 'SOLIS_BIN', 'LEGION_BIN', 'CLAUDE_PLUGIN_ROOT', 'CLAUDE_CONFIG_DIR'):
            os.environ.pop(name, None)

    def own(self, folder, mode=None, record=None):
        """A folder Solis owns: a profile, and a security.json with the mode (or the given text)."""
        folder.mkdir(parents=True, exist_ok=True)
        (folder / 'profile.json').write_text('{}', encoding='utf-8')
        if record is not None:
            (folder / 'security.json').write_text(record, encoding='utf-8')
        elif mode is not None:
            (folder / 'security.json').write_text(json.dumps({'mode': mode}), encoding='utf-8')

    def loosen_blocked(self):
        return blocked(guard.security_reason(LOOSEN))


class ModeSource(Base):
    def test_only_the_old_folder_own_gives_its_mode(self):
        self.own(self.home / '.legion', mode='manual')
        self.assertTrue(self.loosen_blocked())
        self.assertIsNone(guard.security_reason(TIGHTEN))

    def test_only_the_old_folder_own_automatic_allows_loosening(self):
        self.own(self.home / '.legion', mode='automatic')
        self.assertFalse(self.loosen_blocked())

    def test_both_own_reads_the_new_folder_not_the_old(self):
        self.own(self.home / '.solis', mode='manual')
        self.own(self.home / '.legion', mode='automatic')
        self.assertTrue(self.loosen_blocked())
        self.assertIsNone(guard.security_reason(TIGHTEN))

    def test_both_own_with_the_new_folder_automatic_allows_loosening(self):
        self.own(self.home / '.solis', mode='automatic')
        self.own(self.home / '.legion', mode='manual')
        self.assertFalse(self.loosen_blocked())

    def test_missing_or_unreadable_record_counts_as_strictest(self):
        for name, text in BAD_RECORDS.items():
            with self.subTest(record=name):
                folder = self.home / '.solis'
                self.own(self.home / '.legion', mode='automatic')
                self.own(folder, record=None if text in (None, 'DIR') else text)
                if text == 'DIR':
                    (folder / 'security.json').mkdir()
                self.assertTrue(self.loosen_blocked())
                self.assertIsNone(guard.security_reason(TIGHTEN))
                shutil.rmtree(folder, ignore_errors=True)

    def test_custom_folder_set_by_either_name_is_the_one_read(self):
        for var in ('SOLIS_HOME', 'LEGION_HOME'):
            with self.subTest(var=var):
                custom = self.home / 'custom'
                self.own(custom, mode='manual')
                self.own(self.home / '.legion', mode='automatic')
                with mock.patch.dict(os.environ, {var: str(custom)}):
                    self.assertTrue(self.loosen_blocked())
                shutil.rmtree(custom, ignore_errors=True)


class PinAndRecordStayBlocked(Base):
    def guarded(self, folders):
        return [self.home / f / n for f, n in itertools.product(folders, GUARDED)]

    def test_both_default_folders_by_command_are_blocked(self):
        for path in self.guarded(DEFAULTS):
            for template in ('echo x > {p}', 'cp a {p}', 'rm -f {p}', 'echo x >> {p}'):
                command = template.format(p=path.as_posix().replace(self.home.as_posix(), '~'))
                with self.subTest(command=command):
                    self.assertTrue(blocked(guard.check('Bash', {'command': command}, {'cwd': str(self.cwd)})))

    def test_both_default_folders_by_file_tool_are_blocked(self):
        for path in self.guarded(DEFAULTS):
            for tool in ('Write', 'Edit'):
                with self.subTest(tool=tool, path=str(path)):
                    self.assertTrue(blocked(guard.check(tool, {'file_path': str(path)}, {'cwd': str(self.cwd)})))

    def test_solis_home_elsewhere_keeps_both_default_folders_blocked(self):
        custom = self.home / 'elsewhere'
        for var in ('SOLIS_HOME', 'LEGION_HOME'):
            with self.subTest(var=var), mock.patch.dict(os.environ, {var: str(custom)}):
                for path in [*self.guarded(DEFAULTS), *self.guarded([custom])]:
                    with self.subTest(path=str(path)):
                        found = guard.check('Write', {'file_path': str(path)}, {'cwd': str(self.cwd)})
                        self.assertTrue(blocked(found))
                        command = f'cp a {path.as_posix()}'
                        self.assertTrue(blocked(guard.check('Bash', {'command': command}, {'cwd': str(self.cwd)})))


if __name__ == '__main__':
    unittest.main()
