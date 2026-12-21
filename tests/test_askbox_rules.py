import contextlib, io, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from engine import asks  # noqa: E402
from installer import legion_cli  # noqa: E402

EMPTY = []


class RulesTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / 'home'  # a temp LEGION_HOME; asks create it
        self.project = Path(tmp.name) / 'proj'
        self.project.mkdir()
        self.key = asks.project_key(self.project)

    def values(self):
        return [value for _, _, _, value in asks.rule_list(self.home, self.key)]


class RuleListTest(RulesTest):
    def test_rule_list_orders_project_exact_then_patterns_then_all_projects(self):
        asks.save(self.home, 'all', '', '', exact=['x'], patterns=['y'])
        asks.save(self.home, 'project', self.key, '', exact=['p'], patterns=['q'])
        self.assertEqual(asks.rule_list(self.home, self.key), [
            ('project', self.key, 'exact', 'p'), ('project', self.key, 'patterns', 'q'),
            ('all', None, 'exact', 'x'), ('all', None, 'patterns', 'y')])

    def test_rule_list_skips_other_projects_rules(self):
        asks.save(self.home, 'project', 'other-key', '', exact=['z'])
        self.assertEqual(self.values(), EMPTY)

    def test_rule_list_with_no_store_is_empty(self):
        self.assertEqual(asks.rule_list(self.home, self.key), EMPTY)


class ForgetOneTest(RulesTest):
    def setUp(self):
        super().setUp()
        asks.save(self.home, 'project', self.key, '', exact=['git log -5'], patterns=['git *', 'part:grep foo'])

    def test_forget_one_number_removes_only_that_rule(self):
        self.assertEqual(asks.forget_one(self.home, self.key, '2'), ['Removed from this project: git *'])
        self.assertEqual(self.values(), ['git log -5', 'part:grep foo'])

    def test_forget_one_number_in_all_projects_section_removes_that_rule(self):
        asks.save(self.home, 'all', '', '', patterns=['npm *'])
        self.assertEqual(asks.forget_one(self.home, self.key, '4'), ['Removed from all projects: npm *'])
        self.assertEqual(self.values(), ['git log -5', 'git *', 'part:grep foo'])

    def test_forget_one_text_in_both_scopes_removes_both_and_prints_two_lines(self):
        asks.save(self.home, 'all', '', '', patterns=['git *'])
        self.assertEqual(asks.forget_one(self.home, self.key, 'git *'),
                         ['Removed from this project: git *', 'Removed from all projects: git *'])
        self.assertEqual(self.values(), ['git log -5', 'part:grep foo'])

    def test_forget_one_out_of_range_number_is_text_and_matches_nothing(self):
        self.assertEqual(asks.forget_one(self.home, self.key, '9'), EMPTY)
        self.assertEqual(len(self.values()), 3)

    def test_forget_one_zero_is_text_and_matches_nothing(self):
        self.assertEqual(asks.forget_one(self.home, self.key, '0'), EMPTY)
        self.assertEqual(len(self.values()), 3)

    def test_forget_one_out_of_range_number_matches_a_rule_written_as_that_number(self):
        asks.save(self.home, 'all', '', '', exact=['7'])
        self.assertEqual(asks.forget_one(self.home, self.key, '7'), ['Removed from all projects: 7'])

    def test_forget_one_part_pattern_matches_by_its_shown_text(self):
        self.assertEqual(asks.forget_one(self.home, self.key, 'grep foo'), ['Removed from this project: grep foo'])
        self.assertNotIn('part:grep foo', self.values())

    def test_forget_one_part_pattern_matches_by_its_stored_value(self):
        self.assertEqual(asks.forget_one(self.home, self.key, 'part:grep foo'), ['Removed from this project: grep foo'])

    def test_forget_one_no_match_returns_nothing_and_keeps_rules(self):
        before = self.values()
        self.assertEqual(asks.forget_one(self.home, self.key, 'zzz'), EMPTY)
        self.assertEqual(self.values(), before)

    def test_forget_one_other_projects_text_is_not_removed(self):
        other = asks.project_key(Path(self.project.parent) / 'other')
        asks.save(self.home, 'project', other, '', exact=['git log -5'])
        self.assertEqual(asks.forget_one(self.home, self.key, 'git log -5'), ['Removed from this project: git log -5'])
        self.assertEqual(asks.read_store(self.home)['projects'][other]['exact'], ['git log -5'])


class DescribeRulesTest(RulesTest):
    def test_describe_rules_numbers_continue_across_both_sections(self):
        asks.save(self.home, 'project', self.key, '', exact=['git status'], patterns=['part:grep foo'])
        asks.save(self.home, 'all', '', '', patterns=['git *'])
        lines = asks.describe_rules(self.home, str(self.project), self.key).splitlines()
        self.assertEqual(lines[1:], [
            '  1. exact: git status', '  2. exact part: grep foo', 'All projects:', '  3. rule: git *',
            'Sessions: 0 with saved rules',
            "To clear one: legion security forget <number or rule>. All of this project's: legion security forget. "
            "Everything: legion security forget --all."])


class CliForgetTest(RulesTest):
    def setUp(self):
        super().setUp()
        asks.save(self.home, 'project', self.key, '', exact=['git log -5'], patterns=['git *'])

    def cli(self, *argv):
        out = io.StringIO()
        env = {'LEGION_HOME': str(self.home), 'CLAUDE_PROJECT_DIR': str(self.project)}
        with contextlib.redirect_stdout(out):
            code = legion_cli.main(list(argv), env=env, stdin=io.StringIO(''))
        return code, out.getvalue()

    def test_security_forget_number_removes_one_rule_and_returns_0(self):
        self.assertEqual(self.cli('security', 'forget', '1'), (0, 'Removed from this project: git log -5\n'))
        self.assertEqual(self.values(), ['git *'])

    def test_security_forget_text_in_both_scopes_prints_two_lines(self):
        asks.save(self.home, 'all', '', '', exact=['git *'])
        self.assertEqual(self.cli('security', 'forget', 'git *'),
                         (0, 'Removed from this project: git *\nRemoved from all projects: git *\n'))
        self.assertEqual(self.values(), ['git log -5'])

    def test_security_forget_no_match_returns_1_with_message(self):
        self.assertEqual(self.cli('security', 'forget', 'zzz'),
                         (1, 'No saved rule matches zzz. See them with: legion security rules\n'))
        self.assertEqual(len(self.values()), 2)

    def test_security_forget_rule_with_rules_mode_returns_2(self):
        self.assertEqual(self.cli('security', 'rules', '2'),
                         (2, 'A rule goes only with forget: legion security forget <rule>\n'))
        self.assertEqual(len(self.values()), 2)

    def test_security_forget_rule_with_security_mode_returns_2(self):
        code, out = self.cli('security', 'sandboxed', '2')
        self.assertEqual((code, out), (2, 'A rule goes only with forget: legion security forget <rule>\n'))

    def test_security_forget_rule_with_all_returns_2(self):
        self.assertEqual(self.cli('security', 'forget', '2', '--all'), (2, 'Use either a rule or --all, not both.\n'))
        self.assertEqual(len(self.values()), 2)

    def test_security_forget_all_without_rule_still_clears_everything(self):
        self.assertEqual(self.cli('security', 'forget', '--all'),
                         (0, 'Forgot 2 remembered approvals for all projects.\n'))
        self.assertEqual(self.values(), EMPTY)


if __name__ == '__main__':
    unittest.main()
