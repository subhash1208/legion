import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def text(rel):
    return (ROOT / rel).read_text(encoding='utf-8')


class RepoTest(unittest.TestCase):
    def test_license_is_apache2(self):
        self.assertIn('Apache License', text('LICENSE'))
        self.assertIn('Version 2.0, January 2004', text('LICENSE'))
        self.assertIn('Copyright 2026 Subhash Medaka', text('NOTICE'))
        self.assertFalse((ROOT / 'LICENSE-EXCEPTION.md').exists())

    def test_readme_credits_the_designer(self):
        self.assertIn('Designed by [Subhash Medaka](https://github.com/subhash1208)', text('README.md'))

    def test_gitignore_keeps_private_files_out(self):
        lines = text('.gitignore').splitlines()
        for entry in ('settings.local.json', '*.jsonl', '.env*', '!.env.example', '.public-check.local', '__pycache__/'):
            self.assertIn(entry, lines)

    def test_contributing_names_develop(self):
        body = text('CONTRIBUTING.md')
        for word in ('develop', 'CLA', 'python -m unittest discover -s tests'):
            self.assertIn(word, body)

    def test_codeowners_covers_all(self):
        self.assertTrue(any(line.startswith('*') for line in text('.github/CODEOWNERS').splitlines()))


if __name__ == '__main__':
    unittest.main()
