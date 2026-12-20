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

    def test_readme_drops_unreleased_note_and_says_how_to_update(self):
        body = text('README.md')
        self.assertNotIn('Not released yet', body)
        self.assertIn('To update later, run `legion update` in your own terminal.', body)

    def test_install_doc_says_downloaded_folder_can_go_and_lists_version_command(self):
        body = text('docs/install.md')
        self.assertIn('You can then delete the folder you downloaded.', body)
        self.assertIn('| `legion` | Shows your answers and the main commands |', body)
        self.assertIn('| `legion --version` | Shows which Legion version you have |', body)

    def test_codeowners_covers_all(self):
        self.assertTrue(any(line.startswith('*') for line in text('.github/CODEOWNERS').splitlines()))


if __name__ == '__main__':
    unittest.main()
