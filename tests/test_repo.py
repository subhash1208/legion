import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def text(rel):
    return (ROOT / rel).read_text(encoding='utf-8')


class RepoTest(unittest.TestCase):
    def test_license_is_gpl3(self):
        self.assertIn('GNU GENERAL PUBLIC LICENSE', text('LICENSE'))
        self.assertIn('Version 3, 29 June 2007', text('LICENSE'))

    def test_output_exception(self):
        self.assertIn("Anything Legion generates or places in a user's project belongs to that user, "
                      "who may license it as they wish.", text('LICENSE-EXCEPTION.md'))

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
