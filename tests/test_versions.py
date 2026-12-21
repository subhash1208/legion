import contextlib, io, json, tempfile, unittest
from pathlib import Path
from tools.bump_version import bumped, main as bump
from tools.check_version import main as check

PLUGIN_TEXT = '{\n  "name": "legion",\n  "version": "0.3.4",\n  "license": "Apache-2.0",\n  "dependencies": [\n    "ponytail"\n  ]\n}\n'
CHANGELOG_TEXT = '# Changelog\n\n## 0.3.4\n\n- fixed thing\n\n## 0.3.3\n\n- older\n'


class VersionTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / '.claude-plugin').mkdir()
        self.plugin = self.root / '.claude-plugin' / 'plugin.json'
        self.changelog = self.root / 'CHANGELOG.md'
        self.put(self.plugin, PLUGIN_TEXT)
        self.put(self.changelog, CHANGELOG_TEXT)

    def put(self, path, text):
        path.write_bytes(text.encode('utf-8'))

    def run_main(self, fn, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = fn(list(args), root=self.root)
        return code, out.getvalue()

    def version(self):
        return json.loads(self.plugin.read_bytes())['version']


class BumpedTest(unittest.TestCase):
    def test_bumped_compares_numbers_not_text(self):
        self.assertEqual(bumped('0.9.9', 'patch'), '0.9.10')
        self.assertEqual(bumped('0.9.9', 'feature'), '0.10.0')
        self.assertEqual(bumped('0.3.4', 'feature'), '0.4.0')


class BumpTest(VersionTest):
    def test_bump_patch_raises_patch_number_and_reports(self):
        code, out = self.run_main(bump, 'patch')
        self.assertEqual(code, 0)
        self.assertEqual(self.version(), '0.3.5')
        self.assertEqual(out, 'Version 0.3.4 -> 0.3.5. Fill in the CHANGELOG section.\n')

    def test_bump_feature_raises_minor_and_zeroes_patch(self):
        code, _ = self.run_main(bump, 'feature')
        self.assertEqual(code, 0)
        self.assertEqual(self.version(), '0.4.0')

    def test_bump_plugin_json_changes_only_version_value(self):
        self.run_main(bump, 'feature')
        self.assertEqual(self.plugin.read_bytes().decode('utf-8'),
                         PLUGIN_TEXT.replace('"version": "0.3.4"', '"version": "0.4.0"'))

    def test_bump_changelog_inserts_section_above_newest(self):
        self.run_main(bump, 'patch')
        self.assertEqual(self.changelog.read_bytes().decode('utf-8'),
                         '# Changelog\n\n## 0.3.5\n\n- \n\n## 0.3.4\n\n- fixed thing\n\n## 0.3.3\n\n- older\n')

    def test_bump_changelog_keeps_crlf_line_endings(self):
        self.put(self.changelog, CHANGELOG_TEXT.replace('\n', '\r\n'))
        self.run_main(bump, 'patch')
        self.assertEqual(self.changelog.read_bytes(),
                         b'# Changelog\r\n\r\n## 0.3.5\r\n\r\n- \r\n\r\n## 0.3.4\r\n\r\n- fixed thing\r\n\r\n'
                         b'## 0.3.3\r\n\r\n- older\r\n')

    def test_bump_appends_section_when_changelog_has_no_sections(self):
        self.put(self.changelog, '# Changelog\n')
        code, _ = self.run_main(bump, 'patch')
        self.assertEqual(code, 0)
        text = self.changelog.read_text(encoding='utf-8')
        self.assertTrue(text.startswith('# Changelog\n'))
        self.assertIn('## 0.3.5\n', text)

    def test_bump_refuses_existing_section_and_leaves_files_unchanged(self):
        existing = '# Changelog\n\n## 0.3.5\n\n- planned\n\n## 0.3.4\n\n- fixed thing\n'
        self.put(self.changelog, existing)
        code, out = self.run_main(bump, 'patch')
        self.assertEqual(code, 1)
        self.assertEqual(out, 'CHANGELOG.md already has a section for 0.3.5.\n')
        self.assertEqual(self.plugin.read_bytes().decode('utf-8'), PLUGIN_TEXT)
        self.assertEqual(self.changelog.read_bytes().decode('utf-8'), existing)

    def test_bump_ignores_longer_version_heading_when_checking_for_section(self):
        self.put(self.changelog, '# Changelog\n\n## 0.3.50\n\n- other\n')
        code, _ = self.run_main(bump, 'patch')
        self.assertEqual(code, 0)
        self.assertEqual(self.version(), '0.3.5')

    def test_bump_rejects_non_semver_version_and_leaves_files_unchanged(self):
        for bad in ('abc', '0.3', '0.3.4-beta'):
            with self.subTest(version=bad):
                self.put(self.plugin, PLUGIN_TEXT.replace('0.3.4', bad))
                self.put(self.changelog, CHANGELOG_TEXT)
                code, out = self.run_main(bump, 'patch')
                self.assertEqual(code, 1)
                self.assertEqual(out, f'The plugin version {bad} is not X.Y.Z.\n')
                self.assertEqual(self.changelog.read_bytes().decode('utf-8'), CHANGELOG_TEXT)

    def test_bump_bad_arguments_exit_2_and_print_usage(self):
        for args in ([], ['minor'], ['patch', 'x'], ['PATCH'], ['']):
            with self.subTest(args=args):
                code, out = self.run_main(bump, *args)
                self.assertEqual(code, 2)
                self.assertEqual(out, 'usage: python tools/bump_version.py patch|feature\n')
                self.assertEqual(self.plugin.read_bytes().decode('utf-8'), PLUGIN_TEXT)


class CheckTest(VersionTest):
    def base(self, version='0.3.4'):
        path = self.root / 'base.json'
        self.put(path, json.dumps({'version': version}))
        return str(path)

    def test_check_higher_version_with_section_passes(self):
        self.put(self.plugin, PLUGIN_TEXT.replace('0.3.4', '0.3.5'))
        self.put(self.changelog, CHANGELOG_TEXT.replace('## 0.3.4', '## 0.3.5\n\n- new\n\n## 0.3.4', 1))
        code, out = self.run_main(check, self.base())
        self.assertEqual(code, 0)
        self.assertEqual(out, 'Version 0.3.5 is higher than 0.3.4 and has a CHANGELOG section.\n')

    def test_check_equal_version_fails(self):
        code, out = self.run_main(check, self.base())
        self.assertEqual(code, 1)
        self.assertEqual(out.count('WHAT:'), 1)
        self.assertIn('WHAT: the plugin version is 0.3.4, which is not higher than 0.3.4 on main.', out)

    def test_check_compares_versions_numerically(self):
        self.put(self.plugin, PLUGIN_TEXT.replace('0.3.4', '0.10.0'))
        self.put(self.changelog, '# Changelog\n\n## 0.10.0\n\n- x\n')
        code, _ = self.run_main(check, self.base('0.9.9'))
        self.assertEqual(code, 0)
        self.put(self.plugin, PLUGIN_TEXT.replace('0.3.4', '0.9.9'))
        self.put(self.changelog, '# Changelog\n\n## 0.9.9\n\n- x\n')
        code, out = self.run_main(check, self.base('0.10.0'))
        self.assertEqual(code, 1)
        self.assertIn('WHAT: the plugin version is 0.9.9, which is not higher than 0.10.0 on main.', out)

    def test_check_missing_section_fails_with_what_line(self):
        self.put(self.plugin, PLUGIN_TEXT.replace('0.3.4', '0.3.5'))
        code, out = self.run_main(check, self.base())
        self.assertEqual(code, 1)
        self.assertEqual(out.count('WHAT:'), 1)
        self.assertIn('WHAT: CHANGELOG.md has no "## 0.3.5" section.', out)
        self.assertIn('WHY:', out)
        self.assertIn('FIX:', out)

    def test_check_section_must_match_version_exactly(self):
        self.put(self.plugin, PLUGIN_TEXT.replace('0.3.4', '0.3.5'))
        self.put(self.changelog, '# Changelog\n\n## 0.3.50\n\n- x\n')
        code, out = self.run_main(check, self.base())
        self.assertEqual(code, 1)
        self.assertIn('WHAT: CHANGELOG.md has no "## 0.3.5" section.', out)

    def test_check_reports_both_problems_as_two_what_lines(self):
        self.put(self.changelog, '# Changelog\n\n## 0.3.3\n\n- older\n')
        code, out = self.run_main(check, self.base())
        self.assertEqual(code, 1)
        self.assertEqual(out.count('WHAT:'), 2)

    def test_check_non_semver_or_missing_version_fails(self):
        for text in (PLUGIN_TEXT.replace('0.3.4', 'abc'), '{"name": "legion"}\n'):
            with self.subTest(text=text):
                self.put(self.plugin, text)
                code, out = self.run_main(check, self.base())
                self.assertEqual(code, 1)
                self.assertIn('both must be X.Y.Z', out)

    def test_check_wrong_argument_count_exits_2(self):
        for args in ([], [self.base(), self.base()]):
            with self.subTest(args=args):
                code, out = self.run_main(check, *args)
                self.assertEqual(code, 2)
                self.assertIn('usage: python tools/check_version.py', out)

    def test_check_passes_after_bump_patch(self):
        self.run_main(bump, 'patch')
        code, _ = self.run_main(check, self.base())
        self.assertEqual(code, 0)


if __name__ == '__main__':
    unittest.main()
