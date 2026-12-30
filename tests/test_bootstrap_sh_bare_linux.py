"""install.sh on a bare Linux (Debian 13 style): what is missing, the one package-list refresh, the packages, and the stops.
Fake commands on temp folders only (brew_support.py). Not tested here: the /sbin/ldconfig fallback, which needs a real
/sbin (a stub cannot stand there), and the real package managers. The pty question runs on Linux and macOS only."""
import os, re, subprocess, sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from brew_support import CURL, GENERIC, SCRIPT, SH, BrewSandbox, posix  # noqa: E402
from test_bootstrap_sh_brew_tty import QUESTION, drain  # noqa: E402

try:
    import pty
except ImportError:  # Windows has no pty module
    pty = None

# A package manager stub: logs each call, refreshes fail on STUB_FAIL=apt-update, and installing a package makes it real.
PM_BODY = ('#!/bin/sh\necho "{n} $*" >> "$STUB_LOG"\n'
           '[ "$1" = update ] && { case ",$STUB_FAIL," in *,apt-update,*) exit 100;; esac; }\n'
           'for p in "$@"; do case $p in\n'
           '  curl) cp "$STUB_SRC/curl" "$STUB_BIN/curl" ;;\n'
           '  git) cp "$STUB_SRC/git" "$STUB_BIN/git" ;;\n'
           '  mise) cp "$STUB_SRC/mise" "$STUB_BIN/mise" ;;\n'
           '  libatomic1|libatomic) : > "$STUB_LIBATOMIC" ;;\n'
           'esac; done\nexit 0\n')
# mise that is already set up for Node 26 and Python 3.14.
MISE_READY = ('#!/bin/sh\nif [ "$1" = which ]; then [ -n "$STUB_MISE_PY" ] || exit 1; echo "$STUB_MISE_PY"; exit 0; fi\n'
              'case $* in *"current node"*) echo 26.5.0; exit 0;; *"current python"*) echo 3.14.6; exit 0;; esac\n'
              'echo "mise $*" >> "$STUB_LOG"\nexit 0\n')
APT_INSTALL = ["apt-get update", "apt-get install -y curl ca-certificates libatomic1", "apt-get install -y git",
               "apt install -y extrepo", "apt install -y mise", "mise use -g node@26 python@3.14", "curl -fsSL -o",
               "python3 -m installer"]
REFRESHED = "The package list was not fully refreshed. I am going on with what is there."


@unittest.skipUnless(SH, "needs sh")
class BareLinux(BrewSandbox):
    def setUp(self):
        super().setUp()
        (self.stubs / "curl").unlink()  # bare: no curl, no libatomic
        (self.tmp / "libatomic").unlink()
        self.put(self.src / "curl", CURL)
        self.pm("apt-get")

    def pm(self, name=None):
        """Only this package manager on PATH (None: no package manager at all)."""
        for gone in ("apt-get", "apt", "extrepo", "dnf", "zypper", "pacman"):
            (self.stubs / gone).unlink(missing_ok=True)
        if name:
            self.put(self.stubs / name, PM_BODY.replace("{n}", name))
            if name == "apt-get":
                self.put(self.stubs / "apt", PM_BODY.replace("{n}", "apt"))
                self.put(self.stubs / "extrepo", GENERIC.format(n="extrepo"))

    def go(self, *args, **extra):
        os_name = extra.pop("os_name", "Linux")
        return self.run_sh(*args, os_name=os_name, STUB_SRC=posix(self.src), STUB_BIN=posix(self.stubs), **extra)

    def normal(self, mise_ready=True):
        """A normal Linux: curl and libatomic are there, mise is set up."""
        self.put(self.stubs / "curl", CURL)
        (self.tmp / "libatomic").write_text("")
        self.put(self.stubs / "mise", MISE_READY if mise_ready else GENERIC.format(n="mise"))

    def test_bare_debian_names_everything_missing_and_installs_nothing_without_yes(self):
        self.present("python3")
        rc, out, log = self.go()
        self.assertEqual(rc, 1, out)
        self.assertIn("Missing: git mise claude curl libatomic. I cannot ask here, so nothing was installed.", out)
        self.assertEqual(log, [])

    def test_bare_debian_yes_refreshes_once_then_installs_in_order(self):
        self.present("python3")
        rc, out, log = self.go("--yes")
        self.assertEqual(rc, 0, out)
        self.assertEqual(log.count("apt-get update"), 1, log)
        pos = self.order_of(log, *APT_INSTALL)
        self.assertTrue(all(p >= 0 for p in pos), log)
        self.assertEqual(pos, sorted(pos), log)
        self.assertFalse([l for l in log if "npm" in l], log)
        self.assertRegex(log[pos[6]], r"^curl -fsSL -o \S+ https://claude\.ai/install\.sh$")

    def test_failing_apt_update_is_one_line_and_the_install_goes_on(self):
        self.present("python3")
        rc, out, log = self.go("--yes", STUB_FAIL="apt-update")
        self.assertEqual(out.count(REFRESHED), 1, out)
        self.assertIn("apt-get install -y git", " ".join(log))
        self.assertEqual(rc, 0, out)  # DEFECT D3 when red: the mise step runs its own "apt update" and stops on the same failure

    def test_dnf_installs_libatomic_with_curl_and_is_not_refreshed(self):
        self.pm("dnf")
        self.present("python3")
        rc, out, log = self.go("--yes")
        self.assertEqual(rc, 0, out)
        self.assertIn("dnf install -y curl libatomic", log)
        self.assertEqual([l for l in log if "update" in l], [], log)

    def test_zypper_asks_for_libatomic1_and_pacman_never_asks_or_refreshes(self):
        self.pm("zypper")
        self.present("python3")
        rc, out, log = self.go("--dry-run")
        self.assertIn("would run: zypper install -y curl libatomic1", out)
        self.pm("pacman")
        self.present("python3")
        rc, out, log = self.go("--dry-run")
        self.assertIn("would run: pacman -S --noconfirm curl", out)
        self.assertNotIn("libatomic", out)
        self.assertNotIn("update", out)
        self.assertNotIn("-Sy", out)

    def test_only_libatomic_missing_does_not_mention_curl(self):
        self.put(self.stubs / "curl", CURL)
        self.present("python3", "git", "mise", "claude")
        rc, out, log = self.go("--dry-run")
        self.assertEqual(rc, 0, out)
        self.assertIn("I need libatomic because Node 26 loads it on this Linux.", out)
        self.assertNotIn("curl", out.lower())
        self.assertNotIn("ca-certificates", out)

    def test_curl_missing_but_claude_and_mise_there_is_not_asked_for(self):
        self.present("python3", "git", "mise", "claude")
        (self.tmp / "libatomic").write_text("")
        rc, out, log = self.go("--yes")
        self.assertEqual(rc, 0, out)
        self.assertNotIn("curl", out.lower())
        self.assertEqual([l for l in log if l.startswith(("apt", "curl"))], [], log)

    def test_no_package_manager_stops_before_anything_and_names_only_git_and_curl(self):
        self.pm(None)
        self.present("python3")
        rc, out, log = self.go("--yes")
        self.assertEqual(rc, 1, out)
        self.assertIn("no known package manager (apt-get, dnf, pacman, zypper). Install these by hand, then run this again: git curl", out)
        self.assertNotIn("libatomic", out)
        self.assertNotIn("claude", out)
        self.assertEqual(log, [])

    def test_normal_linux_says_nothing_about_curl_or_libatomic_and_second_run_is_quiet(self):
        self.normal()
        self.present("git", "claude", "python3")
        rc, out, log = self.go("--yes")
        self.assertEqual(rc, 0, out)
        self.assertNotIn("curl", out.lower())
        self.assertNotIn("libatomic", out.lower())
        self.assertEqual([l for l in log if l.startswith("apt")], [], log)
        self.log.write_text("")
        rc, out, log = self.go("--yes")
        self.assertEqual(rc, 0, out)
        self.assertIn("Checked.", out)
        self.assertNotIn("Done.", out)
        self.assertNotIn("Problem:", out)

    def test_normal_macos_says_nothing_about_curl_or_libatomic(self):
        self.normal()
        self.apple_tools_present()
        self.present("git", "claude", "python3")
        rc, out, log = self.go("--yes", os_name="Darwin")
        self.assertEqual(rc, 0, out)
        self.assertNotIn("curl", out.lower())
        self.assertNotIn("libatomic", out.lower())
        self.assertEqual([l for l in log if l.startswith("apt")], [], log)

    def test_cloud_and_dry_run_change_nothing(self):
        self.present("python3")
        rc, out, log = self.go("--cloud")
        self.assertEqual(rc, 0, out)
        self.assertEqual(log, ["python3 -m installer --cloud"])
        self.reset()
        self.present("python3")
        rc, out, log = self.go("--dry-run")
        self.assertEqual(rc, 0, out)
        self.assertEqual(log, ["python3 -m installer --dry-run"])

    @unittest.skipUnless(pty and os.name != "nt", "needs a pty (Linux or macOS)")
    def test_pty_question_names_everything_and_no_runs_nothing(self):
        self.present("python3")
        master, slave = pty.openpty()
        try:
            proc = subprocess.Popen([SH, posix(SCRIPT)], stdin=slave, stdout=slave, stderr=slave, cwd=self.tmp,
                                    env=self.env(os_name="Linux", STUB_SRC=posix(self.src), STUB_BIN=posix(self.stubs)),
                                    close_fds=True)
        finally:
            os.close(slave)
        try:
            text = drain(master, QUESTION)
            before = self.lines()
            os.write(master, b"n\n")
            text += drain(master)
            proc.wait(timeout=60)
        finally:
            os.close(master)
            if proc.poll() is None:
                proc.kill()
        out = text.decode(errors="replace")
        self.assertIn("I will install: git mise claude curl libatomic", out)
        self.assertIn("Nothing was installed.", out)
        self.assertEqual((before, self.lines()), ([], []))
        self.assertEqual(proc.returncode, 1, out)


if __name__ == "__main__":
    unittest.main()
