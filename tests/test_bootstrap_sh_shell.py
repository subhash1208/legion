"""install.sh's shell and account rules: the fish line, ~/.local/bin on PATH from the start, and sudo from a normal account.
Fake commands on temp folders only (brew_support.py)."""
import re, sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from brew_support import GENERIC, SH, BrewSandbox, sh_path  # noqa: E402

FISH_LOCAL = "Fish does not read the lines Solis adds. Run this once: fish_add_path ~/.local/share/mise/shims ~/.local/bin"
SUDO = "Run this from your normal account, without sudo. Solis asks for your password itself when it needs it."


@unittest.skipUnless(SH, "needs sh")
class ShellRules(BrewSandbox):
    def test_fish_gets_one_fish_add_path_line_with_homebrew_too(self):
        self.present("python3", "claude")  # claude already installed: the fish line still comes
        self.placeholder_git()
        rc, out, log = self.run_sh("--yes", shell="/usr/bin/fish", STUB_NO_CLT="1")
        self.assertEqual(rc, 0, out)
        lines = [l for l in out.splitlines() if "fish_add_path" in l]
        self.assertEqual(len(lines), 1, out)
        m = re.search(r"fish_add_path ~/\.local/share/mise/shims ~/\.local/bin (\S+)$", lines[0])
        self.assertTrue(m, lines[0])
        self.assertTrue(m.group(1).endswith("/brew-bin"), m.group(1))

    def test_fish_on_linux_gets_the_two_folders_only(self):
        self.present("python3", "claude", "git", "mise")
        rc, out, log = self.run_sh("--yes", os_name="Linux", shell="/usr/bin/fish")
        self.assertEqual(rc, 0, out)
        self.assertEqual([l for l in out.splitlines() if "fish_add_path" in l], [FISH_LOCAL])

    def test_no_fish_line_when_the_shims_are_already_on_the_starting_path(self):
        self.present("python3", "claude", "git", "mise")
        shims = f"{sh_path(self.home)}/.local/share/mise/shims"
        rc, out, log = self.run_sh("--yes", os_name="Linux", shell="/usr/bin/fish", PATH=f"{shims}:{sh_path(self.stubs)}")
        self.assertEqual(rc, 0, out)
        self.assertNotIn("fish_add_path", out)

    def test_zsh_and_bash_never_see_the_fish_line(self):
        for shell in ("/bin/zsh", "/bin/bash"):
            with self.subTest(shell=shell):
                self.reset()
                self.present("python3", "claude", "git", "mise")
                self.apple_tools_present()
                rc, out, log = self.run_sh("--yes", shell=shell)
                self.assertEqual(rc, 0, out)
                self.assertNotIn("fish_add_path", out)

    def test_claude_in_local_bin_is_found_though_that_folder_is_not_on_path(self):
        self.present("python3", "git", "mise")
        (self.home / ".local" / "bin").mkdir(parents=True)
        self.put(self.home / ".local" / "bin" / "claude", GENERIC.format(n="claude"))
        rc, out, log = self.run_sh("--yes", os_name="Linux")
        self.assertEqual(rc, 0, out)
        self.assertNotIn("Claude Code", out)
        self.assertEqual([l for l in log if l.startswith(("curl ", "bash "))], [])

    def test_sudo_from_a_normal_account_stops_before_anything_runs(self):
        self.present("python3", "claude")
        rc, out, log = self.run_sh("--yes", os_name="Linux", STUB_UID="0", SUDO_USER="alice")
        self.assertEqual(rc, 1, out)
        self.assertIn(SUDO, out)
        self.assertEqual(log, [])

    def test_real_root_without_sudo_user_goes_on(self):
        self.present("python3", "claude", "git", "mise")
        for extra in ({}, {"SUDO_USER": "root"}):
            with self.subTest(extra=extra):
                rc, out, log = self.run_sh("--dry-run", os_name="Linux", STUB_UID="0", **extra)
                self.assertEqual(rc, 0, out)
                self.assertTrue(any(l.startswith("python3 -m installer") for l in log), log)

    def test_cloud_goes_on_even_under_sudo(self):
        self.present("python3")
        rc, out, log = self.run_sh("--cloud", "--dry-run", os_name="Linux", STUB_UID="0", SUDO_USER="alice")
        self.assertEqual(rc, 0, out)
        self.assertEqual(log, ["python3 -m installer --cloud --dry-run"])


if __name__ == "__main__":
    unittest.main()
