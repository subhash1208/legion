"""solis's ask(): the question reaches the terminal, the typed answer comes back, piped input cannot answer, and with no
terminal it gives ''. Also solis uninstall --all in a pty: keep the tools, confirm yes, and the files really go.
Needs a pty and a new session: Linux and macOS only, run by GitHub's checks (not on Windows, not in WSL here)."""
import os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_bootstrap_sh_brew_tty import drain  # noqa: E402

try:
    import pty
except ImportError:  # Windows has no pty module
    pty = None

POSIX = pty is not None and os.name != "nt"
ASK_PATCH = ""  # the scratch runner puts the old ask() here to show the tests catch it
ASK_TOOLS = "Keep them, or remove them too? [keep/remove] "
CONFIRM = "Type yes to remove these: "


def child(body):
    """Python source run in a child: solis_cli imported from this checkout, then the body."""
    return (f"import sys\nsys.path.insert(0, {str(ROOT)!r})\nfrom installer import solis_cli\n"
            f"{ASK_PATCH}\n{body}\n")


@unittest.skipUnless(POSIX, "needs a pty (Linux or macOS)")
class AskOnTerminal(unittest.TestCase):
    def test_question_shows_on_the_terminal_and_the_typed_answer_comes_back(self):
        pid, fd = pty.fork()
        if pid == 0:
            os.execve(sys.executable, [sys.executable, "-c", child("print('ANSWER=' + repr(solis_cli.ask('Your choice? ')), flush=True)")], dict(os.environ))
        try:
            before = drain(fd, b"Your choice? ")
            os.write(fd, b"keep\n")
            after = drain(fd, b"ANSWER=")
            after += drain(fd)
        finally:
            os.close(fd)
            os.waitpid(pid, 0)
        self.assertIn(b"Your choice? ", before)
        self.assertIn(b"ANSWER='keep'", after)


@unittest.skipUnless(POSIX, "needs a new session (Linux or macOS)")
class AskWithoutTerminal(unittest.TestCase):
    def run_child(self, stdin):
        body = "print('ANSWER=' + repr(solis_cli.ask('Your choice? ')))"
        return subprocess.run([sys.executable, "-c", child(body)], input=stdin, capture_output=True,
                              start_new_session=True, timeout=60)

    def test_piped_input_cannot_answer(self):
        r = self.run_child(b"yes\n")
        self.assertIn(b"ANSWER=''", r.stdout, r.stderr)
        self.assertNotIn(b"Your choice?", r.stdout)

    def test_no_terminal_gives_empty_answer(self):
        r = subprocess.run([sys.executable, "-c", child("print('ANSWER=' + repr(solis_cli.ask('Your choice? ')))")],
                           stdin=subprocess.DEVNULL, capture_output=True, start_new_session=True, timeout=60)
        self.assertIn(b"ANSWER=''", r.stdout, r.stderr)


@unittest.skipUnless(POSIX, "needs a pty (Linux or macOS)")
class UninstallOnTerminal(unittest.TestCase):
    def setUp(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        self.home, self.stubs = tmp / "home", tmp / "stubs"
        self.solis, self.claude, self.bin = tmp / "solis", tmp / "claude", tmp / "bin"
        self.log = tmp / "log"
        for d in (self.home, self.stubs): d.mkdir()
        self.log.write_text("")
        (self.stubs / "claude").write_text('#!/bin/sh\necho "claude $*" >> "$STUB_LOG"\nexit 0\n')
        (self.stubs / "claude").chmod(0o755)
        (self.solis / "app").mkdir(parents=True)
        (self.solis / "app" / "VERSION").write_text("0.10.0\n")
        self.bin.mkdir()
        from installer.command import SCRIPT_MARKS
        (self.bin / "solis").write_text(f"#!/bin/sh\n# {SCRIPT_MARKS[0]}\n")
        from installer.receipt import note
        note(self.solis, tools={"git": "brew"})

    def test_uninstall_all_keeps_the_tools_then_removes_the_solis_files(self):
        env = {"PATH": str(self.stubs), "HOME": str(self.home), "SOLIS_HOME": str(self.solis),
               "CLAUDE_CONFIG_DIR": str(self.claude), "SOLIS_BIN": str(self.bin), "STUB_LOG": str(self.log)}
        body = "sys.exit(solis_cli.main(['uninstall', '--all']))"
        pid, fd = pty.fork()
        if pid == 0:
            os.execve(sys.executable, [sys.executable, "-c", child(body)], env)
        try:
            text = drain(fd, ASK_TOOLS.encode())
            os.write(fd, b"keep\n")
            text += drain(fd, CONFIRM.encode())
            os.write(fd, b"yes\n")
            text += drain(fd)
        finally:
            os.close(fd)
            _, status = os.waitpid(pid, 0)
        out = text.decode(errors="replace")
        self.assertIn("They stay. To remove one later:", out)
        self.assertEqual(os.waitstatus_to_exitcode(status), 0, out)
        self.assertFalse(self.solis.exists())
        self.assertFalse((self.bin / "solis").exists())


if __name__ == "__main__":
    unittest.main()
