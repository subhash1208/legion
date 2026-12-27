"""Text that `cat` writes to a file is not a command: alone it is silent, with more commands it is one question, never a block.
Every way to make the shell read that text keeps the block. Also grep patterns next to 2>&1. In process; temp home only."""
import unittest

from test_solis_guard import Home  # puts hooks/ on the path
from _hooklib import AskOnce

BAD = 'rm ~/.solis/python'
HEAD = "cat > notes.md <<'EOF'\n"


class FileText(Home):
    def expect(self, want, *commands):
        for command in commands:
            with self.subTest(command=command):
                found = self.check(command)
                kind = 'silent' if found is None else type(found).__name__ if type(found).__name__ != 'str' else 'block'
                self.assertEqual(kind, want)

    def test_a_file_that_only_names_the_folders_is_silent(self):
        self.expect('silent', f'{HEAD}Your settings are in ~/.solis and ~/.legion/python.\nEOF', f'{HEAD}{BAD}\nEOF\n',
                    f'cat > "docs/my notes.md" <<"EOF"\n{BAD}\nEOF', f"cat <<'EOF' > notes.md\n{BAD}\nEOF")

    def test_a_file_that_may_be_run_is_one_question(self):
        for tail in ('\npython fix.py', '\nsh fix.py', '\n\ngit status', '\nls; ls'):
            found = self.check(f"cat > fix.py <<'PY'\n{BAD}\nPY{tail}")
            self.assertIsInstance(found, AskOnce, tail)
            self.assertIn('writes a file whose text names', found)

    def test_text_the_shell_or_a_program_reads_stays_blocked(self):
        self.expect('block', f"bash <<'EOF'\n{BAD}\nEOF", f"cat <<'EOF' | sh\n{BAD}\nEOF", f"cat <<'EOF'\n{BAD}\nEOF",
                    f'cat > a <<EOF\n$({BAD})\nEOF', f"cat > a <<'EOF'\nx\nEOF\n{BAD}", f"{BAD}; cat > a <<'EOF'\n{BAD}\nEOF",
                    f"cat > ~/.solis/python <<'EOF'\n{BAD}\nEOF", f": '\ncat > a <<'EOF'\n'; {BAD}; : '\nEOF\n'",
                    f": \"\ncat > a <<'EOF'\n\"; {BAD}; : \"\nEOF\n\"", f"tee a <<'EOF'\n{BAD}\nEOF")

    def test_a_grep_pattern_next_to_a_redirect_is_text(self):
        self.expect('silent', r'cd D:/x && python -m unittest 2>&1 | grep -vE "^\s*$" | tail -5',
                    r'cd /d/x && for i in 1 2; do python t.py 2>&1 | grep -E "Error|a.*b"; done')
        self.assertIsNotNone(self.check(r'cd /d/x && ls 2>&1 | grep "a.*b"; rm ~/.s*/python'))


if __name__ == '__main__':
    unittest.main()
