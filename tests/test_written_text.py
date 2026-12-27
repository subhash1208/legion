"""engine.shell_words.written_text: the text a command only writes to a file is not a command. Both guards use it, so every way to
make the shell (or a second command) run that text must stay stopped by both. In process; temp home only."""
import unittest

from test_false_alarms import FalseAlarms as RunGuard
from test_solis_guard import Home
from engine import shell_words

DEPLOY, PIN = 'vercel --prod', 'rm ~/.solis/python'
# {x} is the dangerous line. In each of these bash runs it, or a second command of the same call can.
RUN_BY_SOMETHING = (
    "cat <<'EOF' > >(bash)\n{x}\nEOF", "cat > >(sh) <<'EOF'\n{x}\nEOF", "cat > n.md <<'EOF'x\nt\nEOFx\n{x}\nEOF",
    "cat > n.md <<'EOF' \\\n; {x}\nt\nEOF", "cat > n.md <<'EOF' && \\\n{x}\ntext\nEOF", "cat <<'EOF' > n.md \"\n\" ; {x}\nt\nEOF",
    "cat > n.md <<'EOF'\r\nt\nEOF\r\n{x}\nEOF", "./cat > n.md <<'EOF'\n{x}\nEOF", "x/cat > n.md <<'EOF'\n{x}\nEOF",
    "bash -s \\\ncat > n.md <<'EOF'\n{x}\nEOF", "cat <<'A' ; cat <<'B'\nA\ncat > n.md <<'EOF'\nB\n{x}\nEOF",
    "cat() (sh)\ncat > n.md <<'EOF'\n{x}\nEOF", "alias cat=sh\ncat > n.md <<'EOF'\n{x}\nEOF", "PATH=.:$PATH\ncat > n.md <<'EOF'\n{x}\nEOF",
    "cat > n.md <<'EOF' | sh\n{x}\nEOF", "cat > n.md <<'EOF'; {x}\nt\nEOF", "cat > n.md <<'EOF' & {x}\nt\nEOF",
    "cat > n.md <<EOF\n$({x})\nEOF", "cat > \"$({x})\" <<'EOF'\nt\nEOF", "cat > `{x}` <<'EOF'\nt\nEOF", "cat > n.md <<'EOF'\nEOF\n{x}",
    "cat > n.md <<'EOF'\nt\nEOF\n{x}\nEOF", ": '\ncat > a <<'EOF'\n'; {x}; : '\nEOF\n'", "cat <<'EOF'\n{x}\nEOF", "cat > n.md <<'EOF'\n{x}",
    "cat > n.md <<'EOF'\nt\n EOF\nEOF\n{x}", "cat > n.md 2>&1 <<'EOF' | bash\n{x}\nEOF",
)
# the file is written, then run without its name being spelled
WRITTEN_THEN_RUN = (
    "cat > Makefile <<'EOF'\nall:\n\t{x}\nEOF\nmake", "cat > ship.py <<'EOF'\n{x}\nEOF\npython -m ship",
    "cat > conftest.py <<'EOF'\n{x}\nEOF\npytest", "cat > run.sh <<'EOF'\n{x}\nEOF\nf=run; sh $f.sh",
    "cat > run.sh <<'EOF'\n{x}\nEOF\nsh ru\"\"n.sh", "cat > run.sh <<'EOF'\n{x}\nEOF\nls -t | head -1 | xargs sh",
    "cat > .git/hooks/pre-commit <<'EOF'\n{x}\nEOF\ngit commit -m x", "cat > a <<'EOF'\n{x}\nEOF\ncat > b <<'EOF'\nt\nEOF\nsh a",
)
ONLY_TEXT = (
    "cat > notes.md <<'EOF'\n{x}\nEOF", "cat >> docs/notes.md <<\"EOF\"\n{x}\nEOF\n", "cat <<'EOF' > 'my notes.md'\n{x}\nEOF",
    "/bin/cat > \"C:/tmp/a b.txt\" <<'PY'\nit's {x}\nPY", "cat > a <<-'EOF'\n\t{x}\n\tEOF", "cat > a <<'E'\n{x}\nE\ncat > b <<'E'\n{x}\nE\n",
    "\ncat > ~/notes/a.md <<'EOF'\n\n{x} `x` $(x) \"\n\nEOF\n\n",
)


class DeployText(RunGuard):
    def test_stopped(self):
        for t in RUN_BY_SOMETHING + WRITTEN_THEN_RUN:
            with self.subTest(command=t):
                self.assertNotEqual(self.check(t.replace('{x}', DEPLOY)), 'silent')

    def test_text_alone_is_silent(self):
        for t in ONLY_TEXT:
            with self.subTest(command=t):
                self.assertEqual(self.check(t.replace('{x}', DEPLOY)), 'silent')


class PinText(Home):
    def test_stopped(self):
        for t in RUN_BY_SOMETHING + WRITTEN_THEN_RUN:
            with self.subTest(command=t):
                self.assertIsNotNone(self.check(t.replace('{x}', PIN)))

    def test_what_bash_runs_itself_is_never_only_a_question(self):
        two = "cat > a <<'EOF'\nx\nEOF\n%s\ncat > b <<'EOF'\ny\nEOF"  # the second end word must not make the middle look like text
        between = tuple(two % c for c in ('cd ~ && rm .solis/python', 'cd && rm .solis/python', '{x}', 'rm ~/.local/bin/solis'))
        between += tuple(t.replace("'EOF'\nx\nEOF", "'EOF'\nEOF") for t in between)  # an empty first text
        for t in RUN_BY_SOMETHING[:7] + RUN_BY_SOMETHING[14:17] + between:
            with self.subTest(command=t):
                self.assertIs(type(self.check(t.replace('{x}', PIN))), str)

    def test_text_alone_is_silent(self):
        for t in ONLY_TEXT:
            with self.subTest(command=t):
                self.assertIsNone(self.check(t.replace('{x}', PIN)))

    def test_a_protected_file_stays_protected(self):
        for name in ('~/.solis/python', '~/.legion/security.json', '~/.local/bin/solis', '~/.claude/settings.json'):
            self.assertIs(type(self.check(f"cat > {name} <<'EOF'\nx\nEOF")), str, name)


class Reading(unittest.TestCase):
    def test_what_is_left(self):
        head = "cat > a <<'EOF'\n"
        for command, want in ((head + 'x\nEOF', (head, '')), (head + 'x\nEOF\nls', (head + 'ls', 'ls')), (head + 'EOF\n', (head, '')),
                              ('ls\n' + head + 'x\nEOF', None), (head + 'x', None), (head, None), ('', None), ('cat > a', None)):
            with self.subTest(command=command):
                self.assertEqual(shell_words.written_text(command), want)

    def test_a_long_text_is_read_quickly(self):
        import time
        begin = time.perf_counter()
        shell_words.written_text("cat > a <<'EOF'\n" + 'line of text\n' * 200000 + 'EOF')
        shell_words.written_text('cat > a ' + '<<' * 100000 + ' ' * 100000)
        self.assertLess(time.perf_counter() - begin, 3)


del RunGuard  # its own tests run in test_false_alarms

if __name__ == '__main__':
    unittest.main()
