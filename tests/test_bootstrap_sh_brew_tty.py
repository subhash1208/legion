"""install.sh's Homebrew question on a real terminal (a pty): yes runs the installs in order, no installs nothing.
Needs a pty, so it runs on Linux and macOS only (GitHub's checks) and is skipped on Windows."""
import os, select, subprocess, sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from brew_support import BREW_URL, SCRIPT, SH, BrewSandbox, posix  # noqa: E402

try:
    import pty
except ImportError:  # Windows has no pty module
    pty = None

QUESTION = b"Install Homebrew too? [y/N] "
ORDER = ("curl ", "brew-installer ", "brew install git", "brew install mise", "mise use -g node@26 python@3.14", "python3 -m installer")


def drain(fd, until=None, timeout=30):
    """Read from the pty until `until` shows up, the child closes it, or nothing comes for `timeout` seconds."""
    data = b""
    while until is None or until not in data:
        ready, _, _ = select.select([fd], [], [], timeout)
        if not ready:
            break
        try:
            chunk = os.read(fd, 4096)
        except OSError:  # Linux reports the closed terminal this way
            break
        if not chunk:
            break
        data += chunk
    return data


@unittest.skipUnless(SH and pty and os.name != "nt", "needs sh and a pty (Linux or macOS)")
class HomebrewQuestionTest(BrewSandbox):
    def answer(self, reply, **extra):
        """Run install.sh on a pty: stop at the Homebrew question, note what ran, type the reply, and return the rest."""
        master, slave = pty.openpty()
        try:
            proc = subprocess.Popen([SH, posix(SCRIPT)], stdin=slave, stdout=slave, stderr=slave, cwd=self.tmp,
                                    env=self.env(**extra), close_fds=True)
        finally:
            os.close(slave)
        try:
            text = drain(master, QUESTION)
            before = self.lines()
            if QUESTION in text:
                try:
                    os.write(master, reply + b"\n")
                except OSError:  # the child already exited
                    pass
            text += drain(master)
            proc.wait(timeout=60)
        finally:
            os.close(master)
            if proc.poll() is None:
                proc.kill()
        return proc.returncode, text.decode(errors="replace"), before, self.lines()

    def test_yes_asks_then_installs_homebrew_then_git_then_mise(self):
        self.present("python3", "claude")
        self.placeholder_git()
        for reply in (b"y", b"Y", b"YES", b"yes"):
            with self.subTest(reply=reply):
                self.reset()
                self.placeholder_git()
                rc, text, before, log = self.answer(reply, STUB_NO_CLT="1")
                self.assertIn("I will install: git mise Homebrew", text)
                self.assertIn(QUESTION.decode(), text)
                self.assertEqual(before, [], "something ran before the question")
                self.assertLess(text.index("Homebrew is a tool for installing programs on a Mac."), text.index("Install Homebrew too?"))
                self.assertEqual(rc, 0, text)
                pos = self.order_of(log, *ORDER)
                self.assertTrue(all(p >= 0 for p in pos), log)
                self.assertEqual(pos, sorted(pos), log)

    def test_no_or_blank_answer_installs_nothing_and_shows_the_command(self):
        self.present("python3", "claude")
        for reply in (b"n", b""):
            with self.subTest(reply=reply):
                self.reset()
                rc, text, before, log = self.answer(reply)
                self.assertEqual(rc, 1, text)
                self.assertIn("Nothing was installed.", text)
                self.assertIn(f'/bin/bash -c "$(curl -fsSL {BREW_URL})"', text)
                self.assertIn("then run this again", text)
                self.assertEqual((before, log), ([], []))
                self.assertFalse((self.home / ".zprofile").exists())


if __name__ == "__main__":
    unittest.main()
