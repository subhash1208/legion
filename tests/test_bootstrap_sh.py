"""Tests for install.sh. Every program it calls is a stub on a temp PATH: no network,
no package manager, no real HOME."""
import os
import re
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "install.sh"
SH = shutil.which("sh")


def posix(p):
    return Path(p).as_posix()


GENERIC = '#!/bin/sh\necho "{n} $*" >> "$STUB_LOG"\ncase ",$STUB_FAIL," in *,{n},*) exit 1;; esac\n'
PYTHON = (
    '#!/bin/sh\ncase $1 in --version) echo "Python ${STUB_PY_VERSION:-3.13.1}"; exit 0;; esac\n'
    'echo "python3 $*" >> "$STUB_LOG"\necho "cwd=$(pwd)" >> "$STUB_LOG"\n'
)
CURL = (
    '#!/bin/sh\necho "curl $*" >> "$STUB_LOG"\ncase ",$STUB_FAIL," in *,curl,*) exit 22;; esac\n'
    'while [ $# -gt 0 ]; do if [ "$1" = -o ]; then out=$2; fi; shift; done\n'
    'case $out in *"/$STUB_TMP/"*) ;; *) echo "refused $out" >> "$STUB_LOG"; exit 23;; esac\n'
    'printf "exit 0\\n" > "$out"\n'
)
MISE = '#!/bin/sh\n[ "$1" = which ] && exit 1\n' + GENERIC.split("\n", 1)[1].replace("{n}", "mise")
ID = "#!/bin/sh\necho 1000\n"
ALL = ["git", "mise", "python3", "node", "claude", "brew", "curl"]


@unittest.skipUnless(SH, "needs sh")
class BootstrapTest(unittest.TestCase):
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
        for name in ("uname", "mkdir", "mktemp", "rm", "env"):
            path = shutil.which(name, path=real)
            if not path:
                self.skipTest(f"no real {name} next to sh")
            self.put(name, f'#!/bin/sh\nexec "{posix(path)}" "$@"\n')
        self.put("id", ID)
        self.put("ldconfig", '#!/bin/sh\necho "libatomic.so.1 (libc6,x86-64) => /usr/lib/libatomic.so.1"\n')  # a normal Linux
        self.put("sh", GENERIC.format(n="sh"))

    def put(self, name, body):
        p = self.stubs / name
        p.write_bytes((body).encode())
        p.chmod(p.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    def present(self, *names):
        for n in names:
            body = {"python3": PYTHON, "curl": CURL, "mise": MISE}.get(n, GENERIC.format(n=n))
            self.put(n, body)

    def shims(self, version="3.13.1"):
        d = self.home / ".local" / "share" / "mise" / "shims"
        d.mkdir(parents=True, exist_ok=True)
        (d / "python3").write_bytes((f"#!/bin/sh\necho Python {version}\n").encode())
        (d / "python3").chmod(0o755)

    def run_sh(self, *args, os_name="Darwin", shell="/bin/zsh", script=SCRIPT, **env):
        e = {
            "PATH": str(self.stubs), "HOME": posix(self.home), "SHELL": shell,
            "SOLIS_OS": os_name, "STUB_LOG": posix(self.log), "TMPDIR": posix(self.tmp / "t"), "STUB_TMP": self.tmp.name,
            "SOLIS_HOME": posix(self.tmp / "solis"), "CLAUDE_CONFIG_DIR": posix(self.tmp / "claude"),
            "SOLIS_BIN": posix(self.tmp / "bin"),
        }
        if os.environ.get("SYSTEMROOT"):
            e["SYSTEMROOT"] = os.environ["SYSTEMROOT"]
        e.update(env)
        r = subprocess.run([SH, posix(script), *args], env=e, stdin=subprocess.DEVNULL,
                           capture_output=True, text=True, cwd=self.tmp)
        return r.returncode, r.stdout + r.stderr, self.log.read_text().splitlines()

    def test_all_present_hands_off_to_python(self):
        self.present(*ALL)
        rc, out, log = self.run_sh("--dry-run", "--yes", "--with", "a,b")
        self.assertEqual(rc, 0, out)
        self.assertIn("python3 -m installer --dry-run --yes --with a,b", log)

    def test_missing_tools_on_mac_use_brew(self):
        self.present("python3", "claude", "brew", "curl")
        rc, out, log = self.run_sh("--dry-run")
        self.assertEqual(rc, 0, out)
        for line in ("would run: brew install git", "would run: brew install mise",
                     "would run: mise use -g node@26 python@3.14"):
            self.assertIn(line, out)
        self.assertNotIn("brew install python", out)
        self.assertNotIn("brew install node", out)
        self.assertFalse([l for l in log if not l.startswith("python3") and not l.startswith("cwd=")], log)

    def test_missing_tools_on_debian_use_apt_and_mise_repo(self):
        self.present("python3", "claude", "apt", "apt-get", "sudo", "curl")
        rc, out, _ = self.run_sh("--dry-run", os_name="Linux")
        self.assertEqual(rc, 0, out)
        steps = ["sudo apt-get install -y git", "sudo apt install -y extrepo",
                 "sudo extrepo enable mise", "sudo apt update", "sudo apt install -y mise"]
        pos = [out.find("would run: " + s) for s in steps]
        self.assertTrue(all(p >= 0 for p in pos), out)
        self.assertEqual(pos, sorted(pos))
        self.assertNotIn("mise.run", out)

    def test_mise_script_fallback_is_download_then_run(self):
        self.present("git", "python3", "claude", "curl")
        rc, out, _ = self.run_sh("--dry-run", os_name="Linux")
        m = re.search(r"would run: curl -fsSL -o (\S+) https://mise\.run\nwould run: sh (\S+)\n", out)
        self.assertTrue(m, out)
        self.assertEqual(m.group(1), m.group(2))
        # real run: the downloaded file is run with sh
        self.present("mise")  # appears after install in real life; stub it so later steps pass
        os.remove(self.stubs / "mise")
        self.log.write_text("")
        rc, out, log = self.run_sh("--yes", os_name="Linux", STUB_FAIL="curl")
        self.assertEqual(rc, 1, out)
        self.assertIn("Could not download https://mise.run", out)
        self.assertFalse([l for l in log if l.startswith(("sh ", "mise ", "python3 -m"))], log)

    def test_old_python_counts_as_missing_for_target(self):
        self.present("git", "mise", "claude", "python3", "curl")
        rc, out, log = self.run_sh("--dry-run", STUB_PY_VERSION="3.8.10")
        self.assertIn("would run: mise use -g node@26 python@3.14", out)
        self.assertIn("would run: python -m installer", out)
        self.assertNotIn("python3 -m installer", log)
        rc, out, log = self.run_sh("--dry-run", STUB_PY_VERSION="3.8.18")
        self.assertNotIn("python3 -m installer", log)  # 3.8 is below the floor
        rc, out, log = self.run_sh("--dry-run", STUB_PY_VERSION="3.9.18")
        self.assertIn("would run: mise use -g node@26 python@3.14", out)
        self.assertIn("python3 -m installer --dry-run", log)

    def test_mise_use_pins_node_26_python_3_14(self):
        self.present(*ALL)
        self.shims()
        rc, out, log = self.run_sh()
        self.assertEqual(rc, 0, out)
        self.assertEqual([l for l in log if l.startswith("mise use")], ["mise use -g node@26 python@3.14"])

    def mise_versions(self, node, python):
        """Fake mise: `current` prints the given versions, `use` only logs."""
        self.put("mise", '#!/bin/sh\necho "mise $*" >> "$STUB_LOG"\n[ "$1" = which ] && exit 1\n'
                 f'case $* in *"current node"*) echo {node} ;; *"current python"*) echo {python} ;; esac\n')

    def test_ready_mise_skips_mise_use_and_says_checked(self):
        self.present(*ALL)
        self.mise_versions("26.5.0", "3.14.6")
        (self.home / ".zprofile").write_bytes(b"# solis: mise shims\n")
        rc, out, log = self.run_sh()
        self.assertEqual(rc, 0, out)
        self.assertEqual([l for l in log if l.startswith("mise use")], [])
        self.assertTrue(any(l.startswith("mise -C ") and l.endswith("current node") for l in log), log)
        self.assertIn("Checked. Node 26 and Python 3.14 are ready, and the mise shims are on your PATH.", out)
        self.assertLess(out.index("Getting ready"), out.index("Checked."))
        self.assertNotIn("I need ", out)

    def test_summary_line_is_not_followed_by_a_blank_line(self):
        for node, python, want in (("26.5.0", "3.14.6", "Checked."), ("22.1.0", "3.13.1", "Done.")):
            with self.subTest(want=want):
                self.present(*ALL)
                self.mise_versions(node, python)
                (self.home / ".zprofile").write_bytes(b"# solis: mise shims\n")
                rc, out, _ = self.run_sh()
                self.assertEqual(rc, 0, out)
                lines = out.splitlines()
                i = next(n for n, line in enumerate(lines) if line.startswith(want))
                self.assertFalse(i + 1 < len(lines) and lines[i + 1] == "", lines[i:i + 2])

    def test_old_mise_versions_run_mise_use_once_and_say_done(self):
        for node, python in (("", ""), ("22.1.0", "3.13.1"), (None, None)):
            with self.subTest(node=node):
                self.log.write_text("")
                (self.home / ".zprofile").unlink(missing_ok=True)
                self.present(*ALL)
                if node is None:  # `current` exits non-zero
                    self.put("mise", '#!/bin/sh\necho "mise $*" >> "$STUB_LOG"\ncase $* in *current*) exit 3 ;; esac\n[ "$1" = which ] && exit 1\nexit 0\n')
                else:
                    self.mise_versions(node, python)
                rc, out, log = self.run_sh()
                self.assertEqual(rc, 0, out)
                self.assertEqual([l for l in log if l.startswith("mise use")], ["mise use -g node@26 python@3.14"])
                done = [l for l in out.splitlines() if l.startswith("Done.")]
                self.assertIn("Installed Node 26 and Python 3.14.", done[0])

    def test_shims_block_written_says_added_to_profile(self):
        cases = (("26.5.0", "3.14.6", "Done. Added the mise shims to"), ("22.1.0", "3.13.1", "Done. Installed Node 26 and Python 3.14. Added the mise shims to"))
        for node, python, want in cases:
            with self.subTest(node=node):
                (self.home / ".zprofile").unlink(missing_ok=True)
                self.present(*ALL)
                self.mise_versions(node, python)
                rc, out, _ = self.run_sh()
                self.assertEqual(rc, 0, out)
                done = [l for l in out.splitlines() if l.startswith("Done.")]
                self.assertRegex(done[0], "^" + re.escape(want) + r" \S+/home/\.zprofile\.$")

    def test_cloud_mode_prints_no_getting_ready(self):
        self.present("python3")
        rc, out, log = self.run_sh("--cloud")
        self.assertEqual(rc, 0, out)
        self.assertNotIn("Getting ready", out)
        self.assertIn("python3 -m installer --cloud", log)

    def test_shims_added_to_profile_once(self):
        self.present(*ALL)
        self.shims()
        prof = self.home / ".zprofile"
        prof.write_bytes(b"export FOO=1")  # existing line, no trailing newline
        self.assertEqual(self.run_sh()[0], 0)
        first = prof.read_bytes()
        self.assertEqual(self.run_sh()[0], 0)
        self.assertEqual(prof.read_bytes(), first)
        text = first.decode()
        self.assertTrue(text.startswith("export FOO=1\n"))
        self.assertEqual(text.count("# solis: mise shims"), 1)
        self.assertIn('export PATH="$HOME/.local/share/mise/shims:', text)
        # bash: .profile unless .bash_profile exists
        self.assertEqual(self.run_sh(shell="/bin/bash")[0], 0)
        self.assertIn("# solis: mise shims", (self.home / ".profile").read_text())
        self.assertFalse((self.home / ".bash_profile").exists())
        (self.profile_path("bp")).write_text("# mine\n")
        self.assertEqual(self.run_sh(shell="/bin/bash")[0], 0)
        bp = (self.home / ".bash_profile").read_text()
        self.assertTrue(bp.startswith("# mine\n"))
        self.assertIn("# solis: mise shims", bp)

    def profile_path(self, _):
        return self.home / ".bash_profile"

    def test_nonint_shell_sees_python_3_13(self):
        self.present(*ALL)
        self.shims()
        rc, out, _ = self.run_sh()
        self.assertEqual(rc, 0, out)
        # like a login shell: clean env, profile sourced, then python3
        r = subprocess.run(
            [SH, "-c", "env -i HOME=\"$HOME\" PATH=/usr/bin:/bin sh -c '. \"$HOME/.zprofile\"; python3 --version'"],
            capture_output=True, text=True, env={**os.environ, "HOME": posix(self.home)})
        self.assertIn("Python 3.13", r.stdout, r.stderr)

    def claude_install_lines(self, os_name, shell):
        """The output of a real run (stubs) that installs Claude Code, for one OS and shell."""
        self.present("git", "mise", "python3", "curl", "bash", "npm")
        self.shims()
        rc, out, _ = self.run_sh("--yes", os_name=os_name, shell=shell)
        self.assertEqual(rc, 0, out)
        return out

    def test_macos_zsh_and_bash_are_told_to_skip_the_path_text(self):
        skip = "If the text above asks you to change your PATH yourself, skip that: Solis does it for you."
        for shell in ("/bin/zsh", "/bin/bash"):
            with self.subTest(shell=shell):
                out = self.claude_install_lines("Darwin", shell)
                self.assertIn(skip, out)
                self.assertNotIn("log out and in again once", out)

    def test_other_systems_are_told_to_log_out_and_in(self):
        for os_name, shell in (("Linux", "/bin/zsh"), ("Linux", "/bin/bash"), ("Darwin", "/usr/bin/tcsh")):
            with self.subTest(os_name=os_name, shell=shell):
                out = self.claude_install_lines(os_name, shell)
                self.assertIn("If claude is not found in a new terminal, log out and in again once.", out)
                self.assertNotIn("skip that", out)

    def test_fish_gets_neither_path_line(self):
        for os_name in ("Darwin", "Linux"):
            with self.subTest(os_name=os_name):
                out = self.claude_install_lines(os_name, "/usr/bin/fish")
                self.assertIn("Claude Code", out)
                self.assertNotIn("skip that", out)
                self.assertNotIn("log out and in again once", out)
                self.assertIn("Fish does not read the lines Solis adds. Run this once: fish_add_path ~/.local/share/mise/shims ~/.local/bin", out)

    def test_claude_install_is_download_then_run(self):
        self.present("git", "mise", "python3", "curl", "bash", "npm")
        self.shims()
        rc, out, _ = self.run_sh("--dry-run")
        m = re.search(r"would run: curl -fsSL -o (\S+) https://claude\.ai/install\.sh\nwould run: bash (\S+)\n", out)
        self.assertTrue(m and m.group(1) == m.group(2), out)
        rc, out, log = self.run_sh("--yes")
        self.assertEqual(rc, 0, out)
        got = [l for l in log if l.startswith(("curl ", "bash "))]
        self.assertRegex(got[0], r"^curl -fsSL -o \S+ https://claude\.ai/install\.sh$")
        self.assertRegex(got[1], r"^bash \S+claude-install\.sh$")
        self.assertFalse([l for l in log if l.startswith("npm")])
        # download fails: npm fallback
        self.log.write_text("")
        rc, out, log = self.run_sh("--yes", STUB_FAIL="curl")
        self.assertEqual(rc, 0, out)
        self.assertIn("npm install -g @anthropic-ai/claude-code", log)
        self.assertNotIn("bash", " ".join(l.split()[0] for l in log if l))
        # both fail: docs link, exit 1
        rc, out, _ = self.run_sh("--yes", STUB_FAIL="curl,npm")
        self.assertEqual(rc, 1)
        self.assertIn("https://code.claude.com/docs/en/setup", out)

    def test_no_tty_no_yes_installs_nothing(self):
        self.present("python3", "claude", "brew", "curl")
        rc, out, log = self.run_sh()
        self.assertEqual(rc, 1)
        self.assertIn("--yes", out)
        self.assertEqual(log, [])

    def test_plain_words_before_each_install(self):
        self.present("python3", "brew", "curl", "bash", "npm")
        rc, out, _ = self.run_sh("--dry-run")
        last, installs = "", 0
        for line in out.splitlines():
            if line.startswith("would run:") and re.search(r"install(?!er)|use -g|fsSL", line):
                installs += 1
                self.assertTrue(last.startswith(("I need ", "Downloading and installing Claude Code.")), f"{line!r} after {last!r}")
            elif not line.startswith("would run:"):
                last = line
        self.assertGreaterEqual(installs, 5)

    def test_no_pipe_to_shell_in_script(self):
        text = SCRIPT.read_text()
        for bad in ("| sh", "| bash", "|sh", "|bash"):
            self.assertNotIn(bad, text)
        for line in text.splitlines():
            if re.search(r"\b(curl|wget)\b", line):
                self.assertIsNone(re.search(r"(?<!\|)\|(?!\|)", line), line)

    def test_paths_with_spaces(self):
        self.present(*ALL)
        d = self.tmp / "First Last"
        (d / "installer").mkdir(parents=True)
        shutil.copy(SCRIPT, d / "install.sh")
        rc, out, log = self.run_sh("--dry-run", script=d / "install.sh")
        self.assertEqual(rc, 0, out)
        self.assertTrue(any(l.startswith("cwd=") and l.endswith("First Last") for l in log), log)

    def test_script_has_lf_line_endings(self):
        self.assertNotIn(b"\r", SCRIPT.read_bytes())


if __name__ == "__main__":
    unittest.main()
