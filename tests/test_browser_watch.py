"""The `solis browser` watcher: a finished check leaves its browser alone; a killed check stops its browser and deletes only its own profile."""
import json, os, subprocess, sys, time, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))
from tmpdir import TempDir  # noqa: E402
from browser_note import ran, skipped  # noqa: E402

from engine import browser, browser_watch  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
OFF = os.environ.get('SOLIS_TEST_NO_BROWSER')
FOUND = None if OFF else browser.find(os.environ)
SLEEP = [sys.executable, '-c', 'import time; time.sleep(600)']


def start_stand_in():
    """A sleeping python in its own process group, standing in for a browser."""
    where = {'creationflags': subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == 'nt' else {'start_new_session': True}
    return subprocess.Popen(SLEEP, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **where)


def reap(proc):
    """Kill a test process if it still runs, then wait for it so no Popen is left unreaped."""
    if proc.poll() is None:
        proc.kill()
    proc.wait(timeout=45)


def taskkill():
    return browser._taskkill() if os.name == 'nt' else ''


class Watcher(unittest.TestCase):
    def setUp(self):
        self.tmp = TempDir()
        self.addCleanup(self.tmp.cleanup)
        self.temp, self.elsewhere = Path(self.tmp.name) / 'temp', Path(self.tmp.name) / 'elsewhere'
        self.temp.mkdir()
        self.elsewhere.mkdir()
        patch = mock.patch.dict(os.environ, {'TEMP': str(self.temp), 'TMP': str(self.temp), 'TMPDIR': str(self.temp)})
        patch.start()
        self.addCleanup(patch.stop)
        self.stand_in = start_stand_in()
        self.addCleanup(reap, self.stand_in)

    def profile(self, folder, name):
        path = folder / name
        path.mkdir()
        (path / 'Preferences').write_text('{}', encoding='utf-8')
        return path

    def watch(self, profile):
        return browser_watch.start(self.stand_in.pid, profile, taskkill())

    def test_watcher_after_done_exits_and_leaves_process_and_folder(self):
        profile = self.profile(self.temp, 'solis-browser-done')
        watcher = self.watch(profile)
        browser_watch.finish(watcher)
        self.assertEqual(watcher.returncode, 0)
        self.assertIsNone(self.stand_in.poll())
        self.assertTrue(profile.is_dir())

    def test_watcher_without_done_stops_process_and_deletes_folder(self):
        profile = self.profile(self.temp, 'solis-browser-killed')
        watcher = self.watch(profile)
        watcher.stdin.close()
        self.assertEqual(watcher.wait(timeout=45), 0)
        self.stand_in.wait(timeout=30)
        self.assertFalse(profile.exists())

    def test_watcher_never_deletes_other_names_or_folders_outside_temp(self):
        other_name = self.profile(self.temp, 'solis-other-x')
        outside_temp = self.profile(self.elsewhere, 'solis-browser-x')
        for folder in (other_name, outside_temp):
            with self.subTest(folder=str(folder)):
                watcher = self.watch(folder)
                watcher.stdin.close()
                self.assertEqual(watcher.wait(timeout=45), 0)
                self.assertTrue(folder.is_dir())


class RealWatch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if FOUND is None:
            reason = 'SOLIS_TEST_NO_BROWSER is set' if OFF else 'no Chrome, Edge or Chromium is installed here'
            skipped(__file__, reason)
            raise unittest.SkipTest(reason)
        ran(__file__, FOUND)
        cls.tmp = TempDir()
        base = Path(cls.tmp.name)
        cls.root, cls.temp, cls.other = base / 'project', base / 'temp', base / 'other'
        for folder in (cls.root, cls.temp, cls.other):
            folder.mkdir()
        (cls.root / 'blank.html').write_text('<!doctype html><html><head><title>Empty</title></head><body></body></html>',
                                             encoding='utf-8')
        (cls.root / 'wait.json').write_text(json.dumps([{'see': 'text that never comes'}] * 12), encoding='utf-8')
        kept = {k: v for k, v in os.environ.items() if not k.upper().startswith(('SOLIS', 'LEGION', 'CLAUDE'))}
        cls.env = {**kept, 'CLAUDE_PROJECT_DIR': str(cls.root), 'SOLIS_HOME': str(base / 'solis')}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def cli(self, temp, *argv):
        """Start `solis browser check` in its own process, with the temp folder set; its output is piped."""
        env = {**self.env, 'TEMP': str(temp), 'TMP': str(temp), 'TMPDIR': str(temp)}
        cmd = [sys.executable, '-m', 'installer.solis_cli', 'browser', 'check', *argv]
        proc = subprocess.Popen(cmd, cwd=str(REPO), env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.addCleanup(reap, proc)
        return proc

    def wait_for_profile(self, temp):
        end = time.monotonic() + 45
        while time.monotonic() < end:
            found = list(temp.glob('solis-browser-*'))
            if found:
                return found[0]
            time.sleep(0.1)
        self.fail('no profile folder appeared in the temp folder')

    def test_killed_check_is_cleaned_up_while_a_second_check_finishes(self):
        killed = self.cli(self.temp, 'blank.html', '--steps', 'wait.json')
        profile = self.wait_for_profile(self.temp)
        second = self.cli(self.other, 'blank.html')
        out, _ = second.communicate(timeout=120)
        self.assertEqual(second.returncode, 1, out)
        self.assertIn(b'FAIL page is blank', out)
        self.assertIsNone(killed.poll(), 'the killed check ended before it was killed')
        killed.kill()
        killed.communicate(timeout=60)
        end = time.monotonic() + 45  # the watcher retries deleting for 30 s; this waits a little longer
        while profile.exists() and time.monotonic() < end:
            time.sleep(0.2)
        left = sorted(p.name for p in profile.rglob('*')) if profile.exists() else []
        self.assertFalse(profile.exists(), f'the killed check left its profile folder behind: {profile.name}, files: {left[:20]}')
        self.assertEqual(list(self.other.glob('solis-browser-*')), [],
                         'the finished check left its profile folder behind in the other temp folder')


if __name__ == '__main__':
    unittest.main()
