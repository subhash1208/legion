"""The bug report issue form parses and asks for the version facts and says not to paste secrets."""
import unittest
from pathlib import Path

try:
    import yaml
except ImportError:
    yaml = None

FORM = Path(__file__).resolve().parents[1] / '.github' / 'ISSUE_TEMPLATE' / 'bug_report.yml'


@unittest.skipIf(yaml is None, 'PyYAML is not installed')
class BugReportForm(unittest.TestCase):
    def setUp(self):
        self.form = yaml.safe_load(FORM.read_text(encoding='utf-8'))

    def fields(self):
        return {item['id']: item for item in self.form['body'] if 'id' in item}

    def test_form_has_a_name_and_a_description(self):
        self.assertTrue(self.form['name'] and self.form['description'])

    def test_asks_for_legion_claude_code_and_system_versions_as_required(self):
        fields = self.fields()
        for key in ('legion-version', 'claude-code-version', 'system'):
            with self.subTest(field=key):
                self.assertIn(key, fields)
                self.assertTrue(fields[key]['validations']['required'])
        self.assertIn('legion --version', fields['legion-version']['attributes']['description'])

    def test_says_not_to_paste_secrets(self):
        notice = next(item for item in self.form['body'] if item['type'] == 'markdown')
        self.assertIn('Do not paste secrets', notice['attributes']['value'])


if __name__ == '__main__':
    unittest.main()
