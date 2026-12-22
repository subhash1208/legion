"""Intended false-alarm fixes for file reads: source and docs allowed, unsure names ask, clear dangers block.

Uploads live in test_upload_rules.py.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from test_guards import Base, tool  # noqa: E402

P = 'secret-path-guard'


class IntendedSecretPaths(Base):
    def test_source_docs_and_design_files_allowed(self):
        for path in ('design-tokens.json', 'src/auth/credentials.ts', 'src/secrets/index.ts', 'certs/README.md',
                     'src/credentials.py'):
            with self.subTest(path=path):
                self.assertDecision(self.call(P, tool('Read', file_path=path)), 'allow')

    def test_unsure_names_ask(self):
        for path in ('.npmrc', '.pypirc', '.pgpass', 'i18n/en.key', 'docs/api-keys.txt'):
            with self.subTest(path=path):
                self.assertDecision(self.call(P, tool('Read', file_path=path)), 'ask')

    def test_clear_dangers_still_block(self):
        for path in ('app/.env.local', 'gcp-credentials.json', 'a/server.pem', 'github-token.json',
                     'deploy/service-account.json', 'config/api-key.yml'):
            with self.subTest(path=path):
                self.assertDecision(self.call(P, tool('Read', file_path=path)), 'block')


if __name__ == '__main__':
    import unittest
    unittest.main()
