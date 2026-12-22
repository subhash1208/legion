"""safety-guard: prose in a git commit or tag message is not SQL; SQL in a command, or in a substitution, still blocks."""
import sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from test_guards import Base, bash  # noqa: E402

S = 'safety-guard'


class SqlInCommitMessages(Base):
    def test_drop_table_prose_in_a_commit_message_allowed(self):
        for call in (bash('git commit -m "Drop table users; docs"'), bash('git tag -m "Drop table users" v1.0')):
            with self.subTest(call=call):
                self.assertDecision(self.call(S, call), 'allow')

    def test_sql_outside_the_message_still_blocks(self):
        for call in (bash('git commit -m x && psql -c "drop table y"'), bash('psql -c "DROP TABLE x"')):
            with self.subTest(call=call):
                self.assertDecision(self.call(S, call), 'block')

    def test_substitution_inside_a_commit_message_still_judged(self):
        self.assertDecision(self.call(S, bash('git commit -m "$(psql -c \'DROP TABLE x\')"')), 'block')

    def test_escaped_quote_cannot_hide_sql_behind_a_commit_message(self):
        self.assertDecision(self.call(S, bash('git commit -m "fix C:\\" ; psql -c "DROP TABLE users"')), 'block')

    def test_open_quote_after_git_commit_cannot_hide_sql(self):
        self.assertDecision(self.call(S, bash('bash -c "git commit -am" ; psql -c "DROP TABLE y"')), 'block')

    def test_nested_shell_substitution_in_single_quotes_still_judged(self):
        self.assertDecision(self.call(S, bash('bash -c "git commit -m \'$(psql -c \\"DROP TABLE x\\")\'"')), 'block')


if __name__ == '__main__':
    unittest.main()
