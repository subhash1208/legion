"""A1 and the shell side: which Solis folder is in use, for every mix of SOLIS_HOME, LEGION_HOME and the two default folders. Temp folders only."""
import itertools, shutil, subprocess, tempfile, unittest
from pathlib import Path

from installer import paths
from old_install_support import isolated_home

ROOT = Path(__file__).resolve().parents[1]
SH = shutil.which('sh')
STATES = ('absent', 'own', 'foreign')  # foreign: a folder with something that is not Solis's
CUSTOM = (None, 'SOLIS_HOME', 'LEGION_HOME', 'both')
SHELLS = (ROOT / 'hooks' / 'run.sh', ROOT / 'launcher' / 'solis')
FAKE_PIN = '/nonexistent/python\n'  # the shell only reads it; it is never run


def make(folder, state):
    """An own folder holds a Solis file and its pin; a foreign one holds a file that is not Solis's."""
    if state == 'absent': return
    folder.mkdir(parents=True, exist_ok=True)
    if state == 'own':
        (folder / 'security.json').write_text('x', encoding='utf-8')
        (folder / 'python').write_text(FAKE_PIN, encoding='utf-8')
    else:
        (folder / 'notes.txt').write_text('x', encoding='utf-8')


class FolderRule(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        patcher = isolated_home(self.home)
        patcher.start()
        self.addCleanup(patcher.stop)

    def make(self, folder, state):
        if state == 'own':  # the Python rule needs only a Solis file, not the pin
            folder.mkdir(parents=True, exist_ok=True)
            (folder / 'security.json').write_text('x', encoding='utf-8')
        else:
            make(folder, state)

    def expected(self, custom, new, old):
        if custom: return custom
        if new == 'own': return self.home / '.solis'
        if old == 'own': return self.home / '.legion'
        return self.home / '.solis'

    def test_every_mix_picks_the_folder_in_use(self):
        for custom, new, old in itertools.product(CUSTOM, STATES, STATES):
            with self.subTest(custom=custom, new=new, old=old):
                shutil.rmtree(self.home / '.solis', ignore_errors=True)
                shutil.rmtree(self.home / '.legion', ignore_errors=True)
                self.make(self.home / '.solis', new)
                self.make(self.home / '.legion', old)
                env = {'SOLIS_HOME': str(self.home / 'custom')} if custom in ('SOLIS_HOME', 'both') else {}
                if custom in ('LEGION_HOME', 'both'): env['LEGION_HOME'] = str(self.home / 'legacy')
                want = str(self.home / 'custom') if custom in ('SOLIS_HOME', 'both') else (
                    str(self.home / 'legacy') if custom == 'LEGION_HOME' else self.expected(None, new, old))
                self.assertEqual(paths.solis_home(env), Path(want))

    def test_is_own_needs_an_own_file_not_just_a_folder(self):
        folder = self.home / '.solis'
        folder.mkdir()
        (folder / 'notes.txt').write_text('x', encoding='utf-8')
        self.assertFalse(paths.is_own(folder))
        for name in paths.OWN_FILES:
            with self.subTest(name=name):
                target = folder / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text('x', encoding='utf-8')
                self.assertTrue(paths.is_own(folder))
                target.unlink()

    def test_empty_custom_value_counts_as_unset(self):
        self.make(self.home / '.legion', 'own')
        self.assertEqual(paths.solis_home({'SOLIS_HOME': '', 'LEGION_HOME': ''}), self.home / '.legion')
        self.assertEqual(paths.custom_home({'SOLIS_HOME': '', 'LEGION_HOME': 'L'}), 'L')

    def test_env_value_prefers_the_new_name_and_skips_empty(self):
        cases = [({'SOLIS_BIN': 'S', 'LEGION_BIN': 'L'}, 'S'), ({'LEGION_BIN': 'L'}, 'L'), ({'SOLIS_BIN': '', 'LEGION_BIN': 'L'}, 'L'),
                 ({'SOLIS_BIN': '', 'LEGION_BIN': ''}, None), ({}, None)]
        for env, want in cases:
            with self.subTest(env=env):
                self.assertEqual(paths.env_value(env, 'BIN'), want)


@unittest.skipUnless(SH, 'needs sh')
class ShellReadsTheSameFolder(unittest.TestCase):
    """hooks/run.sh and launcher/solis pick the pin folder like installer.paths.solis_home; sh -x shows the folder they chose."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        patcher = isolated_home(self.home)
        patcher.start()
        self.addCleanup(patcher.stop)

    def shell_home(self, script, env):
        """The folder the script's `home=` line settled on, as sh -x printed it. No python runs: the pin is never executed."""
        args = ['safety-guard'] if script.name == 'run.sh' else []
        sh_env = {'PATH': str(Path(SH).parent), 'HOME': str(self.home), 'USERPROFILE': str(self.home), **env}
        r = subprocess.run([SH, '-x', str(script), *args], capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL,
                           env=sh_env)
        homes = [l[len('+ home='):].strip("'") for l in r.stderr.splitlines() if l.startswith('+ home=')]  # sh quotes some values
        self.assertTrue(homes, r.stderr)
        return Path(homes[-1])

    def test_python_pin_alone_does_not_make_the_new_folder_ours(self):  # M4
        (self.home / '.solis').mkdir()
        (self.home / '.solis' / 'python').write_text(FAKE_PIN, encoding='utf-8')
        make(self.home / '.legion', 'own')
        self.assertEqual(paths.solis_home({}), self.home / '.legion')
        for script in SHELLS:
            with self.subTest(script=script.name):
                self.assertEqual(self.shell_home(script, {}).parts[-2:], (self.home.name, '.legion'))

    def test_every_mix_reads_the_pin_from_the_folder_solis_home_names(self):
        custom_env = {None: {}, 'SOLIS_HOME': {'SOLIS_HOME': str(self.home / 'custom')},
                      'LEGION_HOME': {'LEGION_HOME': str(self.home / 'legacy')},
                      'both': {'SOLIS_HOME': str(self.home / 'custom'), 'LEGION_HOME': str(self.home / 'legacy')}}
        for custom, new, old, script in itertools.product(custom_env, STATES, STATES, SHELLS):
            with self.subTest(custom=custom, new=new, old=old, script=script.name):
                shutil.rmtree(self.home / '.solis', ignore_errors=True)
                shutil.rmtree(self.home / '.legion', ignore_errors=True)
                make(self.home / '.solis', new)
                make(self.home / '.legion', old)
                make(self.home / 'custom', 'own')
                make(self.home / 'legacy', 'own')
                env = custom_env[custom]
                want = paths.solis_home(env)
                got = self.shell_home(script, env)
                pinned = [h for h in (want, got) if (h / 'python').exists()]
                if pinned:  # a pin exists somewhere: both must name the same folder (sh shows the temp folder as /tmp/...)
                    self.assertEqual(got.parts[-2:], want.parts[-2:])
                else:  # no pin in either folder: nothing is read, so nothing can disagree
                    self.assertFalse((got / 'python').exists())


if __name__ == '__main__':
    unittest.main()
