"""secret-path-guard reads: brace-expanded and secret-named paths are not allowed; code, docs and grep of names are."""
import sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from test_guards import Base, bash, tool  # noqa: E402

P = 'secret-path-guard'
NOT_ALLOWED = (
    bash('cat config/credentials{.ts,.json}'), bash('cat secrets/{index.ts,prod_password}'),
    tool('Read', file_path='secrets/x.md'),
)
ALLOWED = (tool('Read', file_path='certs/readme.md'), bash('grep api_key src'))


class ReadAllowRules(Base):
    def test_brace_or_secret_named_paths_not_allowed(self):
        for call in NOT_ALLOWED:
            with self.subTest(call=call):
                self.assertNotEqual(self.decision(self.call(P, call)), 'allow')

    def test_docs_certs_and_name_search_allowed(self):
        for call in ALLOWED:
            with self.subTest(call=call):
                self.assertDecision(self.call(P, call), 'allow')

    def test_config_api_key_read_asks(self):
        self.assertDecision(self.call(P, bash('cat config/api_key')), 'ask')

    def decision(self, result):
        if result.returncode == 0 and result.stdout == b'':
            return 'allow'
        return 'ask' if b'Legion check:' in result.stderr else 'block'


if __name__ == '__main__':
    unittest.main()
