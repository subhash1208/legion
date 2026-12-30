"""install.sh on a Mac with Homebrew: the PATH and profile order, the Apple python rule, Intel with mise in ~/.local/bin,
the failed brew install of mise, and the older Solis block. Fake commands on temp folders only (brew_support.py)."""
import re, sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from brew_support import SH, BrewSandbox  # noqa: E402

INTEL = "Homebrew's installer no longer works on Intel Macs."
PLAIN_LINE = 'export PATH="$HOME/.local/share/mise/shims:$HOME/.local/bin:$PATH"'
BREW_LINE = re.compile(r'^export PATH="\$HOME/\.local/share/mise/shims:\$HOME/\.local/bin:(\S+?):\$PATH"$', re.M)
OLD_BLOCK = '\n# solis: mise shims\n' + PLAIN_LINE + '\n# solis: end mise shims\n'
OLDER = "are from an older install and lack Homebrew's folder"


@unittest.skipUnless(SH, "needs sh")
class BrewPath(BrewSandbox):
    def profile(self):
        return (self.home / ".zprofile").read_text()

    def test_brew_git_wins_and_its_folder_leads_the_profile_block(self):
        self.present("python3", "claude")
        self.placeholder_git()  # the placeholder is first on PATH; brew's git must still win
        rc, out, log = self.run_sh("--yes", STUB_NO_CLT="1")
        self.assertEqual(rc, 0, out)
        self.assertTrue(any(l.startswith("brew install git") for l in log), log)
        self.assertNotIn("git is still not found", out)
        m = BREW_LINE.search(self.profile())
        self.assertTrue(m, self.profile())
        self.assertTrue(m.group(1).endswith("/brew-bin"), m.group(1))
        self.assertNotIn("stubs", m.group(1))

    def test_apple_tools_keep_the_homebrew_folder_out_of_the_profile(self):
        self.present("python3", "claude", "git")
        self.apple_tools_present()
        rc, out, log = self.run_sh("--yes")
        self.assertEqual(rc, 0, out)
        self.assertFalse([l for l in log if l.startswith("brew install git")], log)
        self.assertIn(PLAIN_LINE, self.profile().splitlines())

    def test_python3_is_never_started_while_apple_tools_are_missing(self):
        self.present("python3", "claude")
        self.placeholder_git()
        for args, want in ((("--dry-run",), "would run: python -m installer"), (("--yes",), "no Python 3.9 or newer found")):
            with self.subTest(args=args):
                self.reset()
                self.placeholder_git()
                rc, out, log = self.run_sh(*args, STUB_MISE_PY="", STUB_NO_CLT="1")  # mise has no Python: only python3 is left
                self.assertIn(want, out)
                self.assertEqual([l for l in log if l.startswith("python3")], [], log)

    def test_intel_finds_mise_in_local_bin_and_names_only_what_is_missing(self):
        self.present("python3", "claude")
        cases = ((True, "Install Git with xcode-select --install, then open a new terminal and run this again."),
                 (False, "Install Git with xcode-select --install and mise from https://mise.jdx.dev/installing-mise.html, "
                         "then open a new terminal and run this again."))
        for mise_home, want in cases:
            with self.subTest(mise_home=mise_home):
                self.reset()
                if mise_home:
                    self.mise_at_home()
                rc, out, log = self.run_sh("--yes", STUB_ARCH="x86_64")
                self.assertEqual(rc, 1, out)
                self.assertIn(INTEL, out)
                self.assertIn(want, out)
                self.assertEqual(log, [])

    def test_brew_mise_failure_names_the_next_step_and_records_nothing(self):
        self.present("python3", "claude", "git")
        self.apple_tools_present()
        rc, out, log = self.run_sh("--yes", STUB_FAIL="brew-mise")
        self.assertEqual(rc, 1, out)
        self.assertIn("mise did not install through Homebrew. Install it from https://mise.jdx.dev/installing-mise.html, "
                      "then run this again.", out)
        self.assertEqual(log[-1], "brew install mise", log)
        self.assertEqual([l for l in log if l.startswith("python3")], [], log)

    def test_older_block_without_homebrew_folder_gets_one_line_above_the_solis_lines(self):
        self.present("python3", "claude", "mise")
        self.placeholder_git()
        (self.home / ".zprofile").write_bytes(OLD_BLOCK.encode())  # LF only, as install.sh writes it
        rc, out, log = self.run_sh("--yes", STUB_NO_CLT="1")
        self.assertEqual(rc, 0, out)
        notes = [l for l in out.splitlines() if OLDER in l]
        self.assertEqual(len(notes), 1, out)
        self.assertIn("Add this line there by hand, above the Solis lines: export PATH=\"", notes[0])
        self.assertEqual(self.profile(), OLD_BLOCK)  # the block is not rewritten

    def test_block_that_has_the_homebrew_folder_gets_no_line(self):
        self.present("python3", "claude")
        self.placeholder_git()
        rc, out, log = self.run_sh("--yes", STUB_NO_CLT="1")
        self.assertEqual(rc, 0, out)
        rc, out, log = self.run_sh("--yes", STUB_NO_CLT="1")
        self.assertEqual(rc, 0, out)
        self.assertNotIn(OLDER, out)


if __name__ == "__main__":
    unittest.main()
