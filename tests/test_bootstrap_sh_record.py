"""install.sh records what it installed (--installed, --profile-added) for uninstall. Every program is a stub on a
temp PATH: no network, no package manager, no real HOME, and the Python installer is a stub too."""
import os
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "install.sh"
SH = shutil.which("sh")
GENERIC = '#!/bin/sh\necho "{n} $*" >> "$STUB_LOG"\n'
PYTHON = ('#!/bin/sh\ncase $1 in --version) echo "Python 3.13.1"; exit 0;; esac\n'
          'echo "python3 $*" >> "$STUB_LOG"\n')
CURL = ('#!/bin/sh\necho "curl $*" >> "$STUB_LOG"\ncase ",$STUB_FAIL," in *,curl,*) exit 22;; esac\n'
        'while [ $# -gt 0 ]; do if [ "$1" = -o ]; then out=$2; fi; shift; done\n'
        'case $out in *"/$STUB_TMP/"*) ;; *) echo "refused $out" >> "$STUB_LOG"; exit 23;; esac\n'
        'printf "exit 0\\n" > "$out"\n')
MISE_OK = '#!/bin/sh\n[ "$1" = which ] && exit 1\nexit 0\n'  # what the download of mise leaves behind


def posix(p):
    return Path(p).as_posix()


@unittest.skipUnless(SH, "needs sh")
class InstalledRecordTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.stubs = self.tmp / "stubs"
        self.stubs.mkdir()
        self.home = self.tmp / "home"
        self.home.mkdir()
        (self.tmp / "t").mkdir()
        self.log = self.tmp / "log"
        self.log.write_text("")
        real = os.path.dirname(SH)
        for name in ("uname", "mkdir", "mktemp", "rm", "env", "cp", "chmod"):
            path = shutil.which(name, path=real)
            if not path:
                self.skipTest(f"no real {name} next to sh")
            self.put(name, f'#!/bin/sh\nexec "{posix(path)}" "$@"\n')
        self.put("id", "#!/bin/sh\necho 1000\n")
        self.put("ldconfig", '#!/bin/sh\necho "libatomic.so.1 (libc6,x86-64) => /usr/lib/libatomic.so.1"\n')  # a normal Linux

    def put(self, name, body):
        p = self.stubs / name
        p.write_bytes(body.encode())
        p.chmod(p.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    def present(self, *names):
        for n in names:
            self.put(n, {"python3": PYTHON, "curl": CURL}.get(n, GENERIC.format(n=n)))

    def run_sh(self, *args, os_name="Linux", **env):
        e = {
            "PATH": str(self.stubs), "HOME": posix(self.home), "SHELL": "/bin/zsh", "SOLIS_OS": os_name,
            "STUB_LOG": posix(self.log), "TMPDIR": posix(self.tmp / "t"), "STUB_TMP": self.tmp.name,
            "SOLIS_HOME": posix(self.tmp / "solis"), "CLAUDE_CONFIG_DIR": posix(self.tmp / "claude"),
            "SOLIS_BIN": posix(self.tmp / "bin"),
        }
        if os.environ.get("SYSTEMROOT"):
            e["SYSTEMROOT"] = os.environ["SYSTEMROOT"]
        e.update(env)
        r = subprocess.run([SH, posix(SCRIPT), *args], env=e, stdin=subprocess.DEVNULL,
                           capture_output=True, text=True, cwd=self.tmp)
        return r.returncode, r.stdout + r.stderr, self.log.read_text().splitlines()

    def handover_line(self, log):
        return [l for l in log if l.startswith("python3 -m installer")]

    def test_mise_download_records_script_mise_tools_and_profile(self):
        self.present("git", "python3", "claude", "curl")
        mise_src = self.tmp / "mise-src"
        mise_src.write_text(MISE_OK)
        # the downloaded installer for mise: puts a mise command on PATH, as the real one does
        self.put("sh", '#!/bin/sh\necho "sh $*" >> "$STUB_LOG"\n'
                 f'cp "{posix(mise_src)}" "{posix(self.stubs)}/mise" && chmod +x "{posix(self.stubs)}/mise"\n')
        rc, out, log = self.run_sh("--yes")
        self.assertEqual(rc, 0, out)
        line = self.handover_line(log)
        self.assertEqual(len(line), 1, log)
        self.assertRegex(line[0], r"^python3 -m installer --yes --installed mise=script --installed mise_tools=yes "
                                  r"--profile-added \S+/home/\.zprofile$")

    def test_claude_download_records_script(self):
        self.present("git", "mise", "python3", "curl", "bash", "npm")
        rc, out, log = self.run_sh("--yes")
        self.assertEqual(rc, 0, out)
        self.assertIn("--installed claude=script", self.handover_line(log)[0])

    def test_claude_npm_fallback_records_npm(self):
        self.present("git", "mise", "python3", "curl", "bash", "npm")
        rc, out, log = self.run_sh("--yes", STUB_FAIL="curl")
        self.assertEqual(rc, 0, out)
        self.assertIn("--installed claude=npm", self.handover_line(log)[0])

    def test_dry_run_passes_no_record_flags(self):
        self.present("python3", "brew", "curl", "bash", "npm")
        rc, out, log = self.run_sh("--dry-run", os_name="Darwin")
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.handover_line(log), ["python3 -m installer --dry-run"])


if __name__ == "__main__":
    unittest.main()
