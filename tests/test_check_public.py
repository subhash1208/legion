import subprocess, sys, tempfile, unittest
from pathlib import Path
from tools.check_public import PATTERNS, problems

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'tools' / 'check_public.py'


def run_cli(root):
    return subprocess.run([sys.executable, str(SCRIPT), str(root)], capture_output=True, text=True)


class CheckPublicTest(unittest.TestCase):
    def found(self, text, extra=None):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / 'a.md').write_text(text, encoding='utf-8')
            return problems(Path(d), extra)

    def test_secrets_and_paths_found(self):
        # Built from pieces so this file does not trip the check itself.
        for text in ('ghp_' + 'a' * 36, 'BBDC-' + 'A1b2C3d4E5', 'C:' + r'\Users\Someone\x', 'mail me@' + 'corp.com'):
            self.assertTrue(self.found(text), text)

    def test_extra_terms_found(self):
        self.assertTrue(self.found('ask Acme support', extra=['acme']))

    def test_local_file_terms_used(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / '.public-check.local').write_text('acme\n', encoding='utf-8')
            (Path(d) / 'a.md').write_text('Ask Acme support', encoding='utf-8')
            result = run_cli(d)
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn('a.md:1', result.stdout)

    def test_allow_lines_permit_only_that_exact_text(self):
        # an allowed phrase (the repo's own address) passes; the same term anywhere else is still found
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / '.public-check.local').write_text('acme\nallow: acme/tool\n', encoding='utf-8')
            (Path(d) / 'a.md').write_text('install from acme/tool\n', encoding='utf-8')
            self.assertEqual(problems(Path(d)), [])
            (Path(d) / 'b.md').write_text('install from acme/tool, ask Acme\n', encoding='utf-8')
            self.assertEqual(problems(Path(d)), ['b.md:1 private term'])

    def test_source_has_no_personal_terms(self):
        local = ROOT / '.public-check.local'
        source = SCRIPT.read_text(encoding='utf-8').lower()
        if local.exists():
            for line in local.read_text(encoding='utf-8').splitlines():
                # a term is checked word by word; an allow line is one exact phrase
                terms = [line.removeprefix('allow:').strip()] if line.startswith('allow:') else line.split()
                for term in filter(None, terms):
                    self.assertNotIn(term.lower(), source)
        self.assertNotIn('company term', PATTERNS)
        self.assertNotIn('owner detail', PATTERNS)

    def test_sk_token_needs_a_word_start(self):
        for text in ('sk-' + 'a' * 24, 'key=sk-' + 'proj-' + 'b' * 24, '"sk-' + 'ant-' + 'c' * 24 + '"'):
            self.assertTrue(self.found(text), text)
        self.assertEqual(self.found('the risk-' + 'and-sequencing-rationale-document stage'), [])

    def test_ordinary_text_passes(self):
        self.assertEqual(self.found('Adapt the index. Use docs/ and the stages.'), [])

    def test_cli_explains(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / 'a.md').write_text('mail me@' + 'corp.com', encoding='utf-8')
            result = run_cli(d)
        self.assertEqual(result.returncode, 1)
        for word in ('WHAT:', 'WHY:', 'FIX:'):
            self.assertIn(word, result.stdout)

    def test_clean_root_exits_zero(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / 'a.md').write_text('nothing to see', encoding='utf-8')
            result = run_cli(d)
        self.assertEqual(result.returncode, 0)
        self.assertIn('public content is clean', result.stdout)


if __name__ == '__main__':
    unittest.main()
