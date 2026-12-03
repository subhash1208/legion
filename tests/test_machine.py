import io, tempfile, unittest
from contextlib import redirect_stdout
from pathlib import Path, PureWindowsPath
from unittest import mock

from installer import legion_cli, machine, profile
from installer.runner import Result


class FakeRun:
    def __init__(self, answers):
        self.answers, self.calls = answers, []

    def run(self, argv, **kw):
        self.calls.append(argv)
        for key, out in self.answers.items():
            if key in ' '.join(argv):
                return Result(0, out, '') if out is not None else Result(1, '', 'failed')
        return Result(1, '', 'not found')


class Machine(unittest.TestCase):
    def test_linux_ram_and_disk(self):
        run = FakeRun({'findmnt': '/dev/sda2\n', 'lsblk': '1\n'})
        m = machine.check(run, [Path('/home/me')], 'linux', meminfo='MemTotal:        8000000 kB\nMemFree: 1 kB\n')
        self.assertEqual((m['ram_gb'], m['disk']), (7.6, 'hdd'))
        self.assertGreaterEqual(m['cpus'], 1)

    def test_macos(self):
        m = machine.check(FakeRun({'hw.memsize': '17179869184\n'}), [Path('/Users/me')], 'macos')
        self.assertEqual((m['ram_gb'], m['disk']), (16.0, 'ssd'))  # shortcut: supported Macs ship SSDs

    def test_windows_media_type(self):
        for media, want in (('HDD', 'hdd'), ('SSD', 'ssd'), ('Unspecified', 'unknown'), (None, 'unknown')):
            with self.subTest(media=media):
                run = FakeRun({'Get-PhysicalDisk': media})
                m = machine.check(run, [PureWindowsPath('D:/Projects/x')], 'windows', win_ram=lambda: 8 * 2**30)
                self.assertEqual((m['disk'], m['ram_gb']), (want, 8.0))
                self.assertIn('-DriveLetter D', ' '.join(run.calls[0]))

    def test_any_spinning_disk_counts(self):
        run = FakeRun({'DriveLetter C': 'SSD', 'DriveLetter D': 'HDD'})
        m = machine.check(run, [PureWindowsPath('C:/Users/me'), PureWindowsPath('D:/p')], 'windows', win_ram=lambda: 2**34)
        self.assertEqual(m['disk'], 'hdd')

    def test_wsl_windows_drive_is_unknown(self):
        m = machine.check(FakeRun({}), [Path('/mnt/d/p')], 'wsl2', meminfo='MemTotal: 16777216 kB')
        self.assertEqual(m['disk'], 'unknown')

    def test_failures_never_raise(self):
        m = machine.check(FakeRun({}), [Path('/x')], 'linux', meminfo='garbage')
        self.assertEqual((m['ram_gb'], m['disk']), (0.0, 'unknown'))

    def test_suggest_lite(self):
        self.assertEqual(machine.suggest_lite({'ram_gb': 7.6, 'disk': 'ssd'})[0], True)
        self.assertIn('8 GB of memory', machine.suggest_lite({'ram_gb': 8.0, 'disk': 'ssd'})[1])
        lite, why = machine.suggest_lite({'ram_gb': 32.0, 'disk': 'hdd'})
        self.assertTrue(lite)
        self.assertIn('a spinning hard disk', why)
        self.assertFalse(machine.suggest_lite({'ram_gb': 16.0, 'disk': 'ssd'})[0])
        self.assertFalse(machine.suggest_lite({'ram_gb': 16.0, 'disk': 'unknown'})[0])
        self.assertFalse(machine.suggest_lite({'ram_gb': 0.0, 'disk': 'unknown'})[0])  # unknown memory never triggers

    def test_cli_save(self):
        home = Path(tempfile.mkdtemp())
        fake = {'ram_gb': 7.6, 'disk': 'hdd', 'cpus': 4}
        with mock.patch.object(machine, 'check', return_value=fake), redirect_stdout(io.StringIO()) as out:
            self.assertEqual(legion_cli.main(['machine'], env={'LEGION_HOME': str(home)}), 0)
            self.assertIsNone(profile.read(home))  # without --save nothing is written
            self.assertEqual(legion_cli.main(['machine', '--save'], env={'LEGION_HOME': str(home)}), 0)
        data = profile.read(home)
        self.assertEqual((data['machine'], data['lite']), (fake, True))
        self.assertIn('lite mode', out.getvalue().lower())


if __name__ == '__main__':
    unittest.main()
