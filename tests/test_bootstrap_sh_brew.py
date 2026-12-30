"""install.sh on a Mac without Homebrew, with no terminal: each stop, the dry run, the install order, and the record.
Fake commands on temp folders only (brew_support.py). The yes and no answers need a terminal: test_bootstrap_sh_brew_tty.py."""
import os, re, shutil, subprocess, sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from brew_support import BREW, BREW_URL, SCRIPT, SH, BrewSandbox, posix  # noqa: E402

INTEL = "Homebrew's installer no longer works on Intel Macs."
ROSETTA = "This terminal runs in Intel mode (Rosetta)"
ADMIN = "Run this again without sudo."
FAILED = "Homebrew was not installed (stopped or failed). Install it from https://brew.sh, then run this again."
STILL = "Homebrew is still not found. Install it from https://brew.sh, then run this again."
ANY_BREW = re.compile(r"homebrew|\bbrew\b", re.I)
ORDER = ("curl ", "brew-installer ", "brew install git", "brew install mise", "mise use -g node@26 python@3.14", "python3 -m installer")


@unittest.skipUnless(SH, "needs sh")
class HomebrewStops(BrewSandbox):
    def test_intel_mac_stops_before_anything_runs(self):
        self.present("python3", "claude")
        for args in ((), ("--yes",)):
            with self.subTest(args=args):
                self.reset()
                rc, out, log = self.run_sh(*args, STUB_ARCH="x86_64")
                self.assertEqual(rc, 1, out)
                self.assertIn(INTEL, out)
                self.assertIn("xcode-select --install", out)
                self.assertIn("https://mise.jdx.dev/installing-mise.html", out)
                self.assertEqual(log, [])

    def test_rosetta_mac_stops_with_its_own_message_before_anything_runs(self):
        self.present("python3", "claude")
        rc, out, log = self.run_sh("--yes", STUB_ARCH="x86_64", STUB_ARM64="1")
        self.assertEqual(rc, 1, out)
        self.assertIn(ROSETTA, out)
        self.assertIn('turn off "Open using Rosetta"', out)
        self.assertNotIn(INTEL, out)
        self.assertEqual(log, [])

    def test_admin_user_stops_before_anything_runs(self):
        self.present("python3", "claude")
        rc, out, log = self.run_sh("--yes", STUB_UID="0")
        self.assertEqual(rc, 1, out)
        self.assertIn(ADMIN, out)
        self.assertEqual(log, [])

    def test_intel_mac_with_homebrew_already_keeps_going(self):
        self.present("python3", "claude")
        self.brew_on_disk()
        rc, out, log = self.run_sh("--dry-run", STUB_ARCH="x86_64")
        self.assertEqual(rc, 0, out)
        self.assertNotIn(INTEL, out)
        self.assertIn("would run: brew install git", out)
        self.assertEqual([l for l in log if not l.startswith("python3 -m installer --dry-run")], [])

    def test_dry_run_on_mac_without_homebrew_downloads_and_runs_nothing(self):
        self.present("python3", "claude")
        rc, out, log = self.run_sh("--dry-run")
        self.assertEqual(rc, 0, out)
        self.assertIn(BREW_URL, out)
        self.assertIn("would run: /bin/bash ", out)
        self.assertIn("would run: brew install git", out)
        self.assertIn("would run: brew install mise", out)
        self.assertNotIn("Install Homebrew too?", out)
        self.assertFalse(self.brew_dir.exists())
        self.assertEqual([l for l in log if not l.startswith("python3 -m installer --dry-run")], [])

    def test_brew_found_on_disk_is_used_without_a_question(self):
        self.present("python3", "claude")
        self.brew_on_disk()
        rc, out, log = self.run_sh("--dry-run")
        self.assertEqual(rc, 0, out)
        self.assertIn("would run: brew install git", out)
        self.assertNotIn(BREW_URL, out)
        self.reset()
        self.brew_on_disk()
        rc, out, log = self.run_sh()
        self.assertEqual(rc, 1, out)
        self.assertIn("Missing: git mise. I cannot ask here, so nothing was installed.", out)
        self.assertFalse(ANY_BREW.search(out), out)
        self.assertEqual(log, [])

    def test_no_terminal_without_yes_names_homebrew_and_runs_nothing(self):
        self.present("python3", "claude")
        rc, out, log = self.run_sh()
        self.assertEqual(rc, 1, out)
        self.assertIn("Missing: git mise Homebrew. I cannot ask here, so nothing was installed.", out)
        self.assertIn("run this again in a Terminal window", out)
        self.assertNotIn("--yes", out)
        self.assertEqual(log, [])

    def test_yes_runs_homebrew_then_git_then_mise_after_the_explanation(self):
        self.present("python3", "claude")
        self.placeholder_git()
        rc, out, log = self.run_sh("--yes", STUB_NO_CLT="1")
        self.assertEqual(rc, 0, out)
        self.assertRegex(log[0], rf"^curl -fsSL -o \S+ {re.escape(BREW_URL)}$")
        pos = self.order_of(log, *ORDER)
        self.assertTrue(all(p >= 0 for p in pos), log)
        self.assertEqual(pos, sorted(pos), log)
        self.assertIn("Homebrew sends anonymous usage numbers.", out)
        self.assertIn("You can skip Homebrew's 'Next steps' above. Open a new terminal before you use brew yourself.", out)

    def test_git_working_after_apple_tools_is_not_installed_by_brew(self):
        self.present("python3", "claude")
        self.placeholder_git()
        rc, out, log = self.run_sh("--yes")
        self.assertEqual(rc, 0, out)
        self.assertFalse([l for l in log if l.startswith("brew install git")], log)
        self.assertTrue(any(l.startswith("brew install mise") for l in log), log)

    def test_successful_install_records_homebrew_as_script(self):
        self.present("python3", "claude")
        self.placeholder_git()
        rc, out, log = self.run_sh("--yes")
        self.assertEqual(rc, 0, out)
        line = [l for l in log if l.startswith("python3 -m installer")]
        self.assertEqual(len(line), 1, log)
        self.assertIn(" --installed homebrew=script ", line[0] + " ")
        self.assertLess(line[0].index("--installed homebrew=script"), line[0].index("--installed mise=brew"))

    def test_download_failure_stops_and_records_nothing(self):
        self.present("python3", "claude")
        rc, out, log = self.run_sh("--yes", STUB_FAIL="curl")
        self.assertEqual(rc, 1, out)
        self.assertIn(f"Could not download {BREW_URL}, so nothing was run.", out)
        self.assertIn(FAILED, out)
        self.assertEqual([l.split()[0] for l in log], ["curl"])

    def test_installer_failure_stops_and_records_nothing(self):
        self.present("python3", "claude")
        rc, out, log = self.run_sh("--yes", STUB_FAIL="brew-installer")
        self.assertEqual(rc, 1, out)
        self.assertIn(FAILED, out)
        self.assertEqual([l.split()[0] for l in log], ["curl", "brew-installer"])

    def test_installer_that_leaves_no_brew_stops_and_records_nothing(self):
        self.present("python3", "claude")
        rc, out, log = self.run_sh("--yes", STUB_HOLLOW="1")
        self.assertEqual(rc, 1, out)
        self.assertIn(STILL, out)
        self.assertEqual([l.split()[0] for l in log], ["curl", "brew-installer"])

    def test_every_download_goes_to_a_fresh_folder_under_tmpdir(self):
        self.present("python3")
        rc, out, log = self.run_sh("--yes")  # Homebrew's installer and Claude Code's installer
        self.assertEqual(rc, 0, out)
        self.assert_fresh_downloads(log, ["brew-install.sh", "claude-install.sh"])
        self.reset()
        self.present("python3", "claude", "git")  # Linux with no package manager: mise comes from mise.run
        rc, out, log = self.run_sh("--yes", os_name="Linux")
        self.assertEqual(rc, 1, out)  # the fake download is not a real mise
        self.assert_fresh_downloads(log, ["mise-install.sh"])

    def assert_fresh_downloads(self, log, names):
        """Each curl -o path sits in a solis-install folder under TMPDIR, and no such folder is left behind."""
        paths = [m.group(1) for m in (re.match(r"curl -fsSL -o (\S+) \S+$", l) for l in log if l.startswith("curl ")) if m]
        self.assertEqual(sorted(p.rsplit("/", 1)[1] for p in paths), sorted(names), log)
        for p in paths:
            self.assertRegex(p, r"/t/solis-install\.[^/]+/[^/]+$")
        self.assertEqual(list((self.tmp / "t").iterdir()), [])

    def test_linux_and_cloud_never_mention_homebrew(self):
        self.present("python3", "claude", "apt-get", "sudo")
        self.put(self.stubs / "brew", BREW)
        rc, out, log = self.run_sh("--dry-run", os_name="Linux")
        self.assertEqual(rc, 0, out)
        self.assertIn("would run: sudo apt-get install -y git", out)
        self.assertFalse(ANY_BREW.search(out), out)
        self.reset()
        rc, out, log = self.run_sh("--cloud", "--dry-run", os_name="Linux")
        self.assertEqual(rc, 0, out)
        self.assertFalse(ANY_BREW.search(out), out)
        self.assertEqual(log, ["python3 -m installer --cloud --dry-run"])

    def test_script_parses_and_dry_runs_under_dash_and_bash(self):
        self.present("python3", "claude")
        parse = subprocess.run([SH, "-n", posix(SCRIPT)], capture_output=True, text=True)
        self.assertEqual(parse.returncode, 0, parse.stderr)
        shells = [p for p in (shutil.which(n, path=os.path.dirname(SH)) for n in ("dash", "bash")) if p]
        if not shells:
            self.skipTest("neither dash nor bash next to sh")
        for shell in shells:
            with self.subTest(shell=shell):
                r = subprocess.run([shell, "-n", posix(SCRIPT)], capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, r.stderr)
                d = subprocess.run([shell, posix(SCRIPT), "--dry-run"], env=self.env(), stdin=subprocess.DEVNULL,
                                   capture_output=True, text=True, cwd=self.tmp)
                self.assertEqual(d.returncode, 0, d.stdout + d.stderr)
                self.assertIn("would run: brew install git", d.stdout)


if __name__ == "__main__":
    unittest.main()
