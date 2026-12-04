import hashlib, io, os, shutil, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from engine import setup, setup_cli, skill_install as si


def draft_text(name, body):
    return (f'---\nname: {name}\ndescription: Rules for {name}\n---\n{si.MARKER} test -->\n# {name}\n\n{body}\n\n'
            '## Sources\n\n- https://example.org (read 2026-12-05)\n')


class SkillInstall(unittest.TestCase):
    def setUp(self):
        self.project = Path(tempfile.mkdtemp()) / 'proj'
        self.project.mkdir()
        self.env = {'CLAUDE_PROJECT_DIR': str(self.project),
                    'LEGION_HOME': str(self.project.parent / 'home'),
                    'CLAUDE_CONFIG_DIR': str(self.project.parent / 'config')}

    def make_draft(self, name, body='- rule one'):
        p = self.project / si.DRAFTS / name / 'SKILL.md'
        p.parent.mkdir(parents=True, exist_ok=True)
        text = draft_text(name, body)
        p.write_bytes(text.encode('utf-8'))  # bytes, so the check is not skewed by Windows newlines
        return text

    def installed(self, name):
        return (self.project / si.TARGET / name / 'SKILL.md')

    def test_skill_problems(self):
        self.assertEqual(si.skill_problems(draft_text('legion-python', '- a')), [])
        self.assertEqual(len(si.skill_problems(draft_text('legion-python', '- a').replace('description: Rules for legion-python\n', ''))), 1)
        self.assertEqual(len(si.skill_problems(draft_text('legion-python', '- a').replace(si.MARKER, '<!-- x'))), 1)
        empty = draft_text('legion-python', '- a').split('## Sources')[0] + '## Sources\n\n'
        self.assertEqual(len(si.skill_problems(empty)), 1)

    def test_bullet_diff(self):
        self.assertEqual(si.bullet_diff('- a\n- b', '- b\n- c'), ['- removed: a', '+ added: c'])

    def test_first_install_writes_and_records(self):
        a, b = self.make_draft('legion-python'), self.make_draft('legion-web')
        results = si.install(self.project, 'yes')
        self.assertEqual({r['outcome'] for r in results}, {'written'})
        self.assertEqual(self.installed('legion-python').read_bytes(), a.encode('utf-8'))
        self.assertEqual(self.installed('legion-web').read_bytes(), b.encode('utf-8'))
        data = setup.load(self.project)
        self.assertEqual(len(data['skills']), 2)
        sha = {s['name']: s['sha1'] for s in data['skills']}
        self.assertEqual(sha['legion-python'], hashlib.sha1(a.encode('utf-8')).hexdigest())
        report = (self.project / si.REPORT).read_text(encoding='utf-8')
        self.assertIn('- .claude/skills/legion-python/SKILL.md (written)', report)
        self.assertIn('- .claude/skills/legion-web/SKILL.md (written)', report)

    def test_rerun_untouched_is_updated(self):
        self.make_draft('legion-python')
        si.install(self.project, 'yes')
        new = self.make_draft('legion-python', '- rule two')
        results = si.install(self.project, 'yes')
        self.assertEqual(results[0]['outcome'], 'updated')
        self.assertEqual(self.installed('legion-python').read_bytes(), new.encode('utf-8'))

    def test_rerun_edited_is_kept_with_proposal(self):
        self.make_draft('legion-python')
        si.install(self.project, 'yes')
        before = self.installed('legion-python').read_text(encoding='utf-8') + '- team rule\n'
        self.installed('legion-python').write_text(before, encoding='utf-8')
        new = self.make_draft('legion-python', '- new rule')
        results = si.install(self.project, 'yes')
        self.assertEqual(results[0]['outcome'], 'kept')
        self.assertEqual(self.installed('legion-python').read_text(encoding='utf-8'), before)
        proposed = self.installed('legion-python').parent / 'SKILL.proposed.md'
        self.assertEqual(proposed.read_bytes(), new.encode('utf-8'))
        self.assertIn('+ added: new rule', results[0]['changes'])
        self.assertIn('- removed: team rule', results[0]['changes'])

    def test_unrecorded_existing_file_is_kept(self):
        self.make_draft('legion-python')
        self.installed('legion-python').parent.mkdir(parents=True)
        self.installed('legion-python').write_text('mine\n', encoding='utf-8')
        results = si.install(self.project, 'yes')
        self.assertEqual(results[0]['outcome'], 'kept')
        self.assertEqual(self.installed('legion-python').read_text(encoding='utf-8'), 'mine\n')

    def test_broken_skills_field_is_treated_as_empty(self):
        self.make_draft('legion-python')
        self.installed('legion-python').parent.mkdir(parents=True)
        self.installed('legion-python').write_text('mine\n', encoding='utf-8')
        setup.save(self.project, {'answer': 'yes', 'skills': 'oops'})
        results = si.install(self.project, 'yes')
        self.assertEqual(results[0]['outcome'], 'kept')
        self.assertEqual(self.installed('legion-python').read_text(encoding='utf-8'), 'mine\n')

    def test_deleted_skill_not_recreated_and_dropped_skill_reported(self):
        self.make_draft('legion-python')
        self.make_draft('legion-web')
        si.install(self.project, 'yes')
        self.installed('legion-python').unlink()
        (self.project / si.DRAFTS / 'legion-web' / 'SKILL.md').unlink()
        (self.project / si.DRAFTS / 'legion-web').rmdir()
        web_before = self.installed('legion-web').read_bytes()
        results = {r['name']: r['outcome'] for r in si.install(self.project, 'yes')}
        self.assertEqual(results, {'legion-python': 'not recreated', 'legion-web': 'no longer generated'})
        self.assertFalse(self.installed('legion-python').exists())
        self.assertEqual(self.installed('legion-web').read_bytes(), web_before)

    def test_answer_no_writes_nothing(self):
        self.make_draft('legion-python')
        self.assertEqual(si.install(self.project, 'no'), [])
        self.assertFalse((self.project / '.claude' / 'skills').exists())
        report = (self.project / si.REPORT).read_text(encoding='utf-8')
        self.assertIn('answer: no', report)
        self.assertIn('- none', report)
        self.assertEqual(setup.load(self.project)['answer'], 'no')

    def test_refusals_write_nothing(self):
        for i in range(7):
            self.make_draft(f'legion-s{i}')
        with self.assertRaises(si.InstallError):
            si.install(self.project, 'yes')
        self.assertFalse((self.project / '.claude').exists())

    def test_refusal_for_bad_folder_name(self):
        self.make_draft('legion-python')
        self.make_draft('Legion-X')
        with self.assertRaises(si.InstallError):
            si.install(self.project, 'yes')
        self.assertFalse((self.project / '.claude').exists())

    def test_refusal_for_draft_failing_checks_names_it(self):
        self.make_draft('legion-python')
        bad = self.project / si.DRAFTS / 'legion-web' / 'SKILL.md'
        bad.parent.mkdir(parents=True)
        bad.write_text('no frontmatter here', encoding='utf-8')
        with self.assertRaisesRegex(si.InstallError, 'legion-web'):
            si.install(self.project, 'yes')
        self.assertFalse((self.project / '.claude').exists())

    def test_refusal_with_no_drafts(self):
        with self.assertRaises(si.InstallError):
            si.install(self.project, 'yes')
        self.assertFalse((self.project / '.claude').exists())
        self.assertFalse((self.project / si.REPORT).exists())
        self.assertFalse(setup.path(self.project).exists())

    def test_draft_folder_with_dots_refused(self):
        self.make_draft('legion-a..b')  # a folder literally named '..' cannot exist, so '..' inside a name is the case
        with self.assertRaisesRegex(si.InstallError, 'legion-a..b'):
            si.install(self.project, 'yes')
        self.assertFalse((self.project / '.claude').exists())

    def test_draft_name_must_match_folder(self):
        self.make_draft('legion-python')
        wrong = self.project / si.DRAFTS / 'legion-web' / 'SKILL.md'
        wrong.parent.mkdir(parents=True)
        wrong.write_bytes(draft_text('legion-python', '- a').encode('utf-8'))
        with self.assertRaisesRegex(si.InstallError, 'legion-web'):
            si.install(self.project, 'yes')
        self.assertFalse((self.project / '.claude').exists())

    def test_symlinked_skills_folder_refused(self):
        outside = Path(tempfile.mkdtemp())
        self.make_draft('legion-python')
        (self.project / '.claude').mkdir()
        try:
            os.symlink(outside, self.project / '.claude' / 'skills', target_is_directory=True)
        except OSError:
            self.skipTest('symlinks need privilege on this platform')
        with self.assertRaisesRegex(si.InstallError, 'points outside this project'):
            si.install(self.project, 'yes')
        self.assertEqual(list(outside.iterdir()), [])

    def test_cli_install_skills(self):
        self.make_draft('legion-python')
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            self.assertEqual(setup_cli.main(['install-skills', '--answer', 'yes'], env=self.env), 0)
        self.assertIn('Wrote .claude/skills/legion-python/SKILL.md.', out.getvalue())
        self.assertIn('Review these files and commit them when you are ready.', out.getvalue())
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(setup_cli.main(['install-skills', '--answer', 'maybe'], env=self.env), 2)
        shutil.rmtree(self.project / si.DRAFTS / 'legion-python')
        self.make_draft('Legion-X')
        err = io.StringIO()
        with redirect_stdout(io.StringIO()), redirect_stderr(err):
            self.assertEqual(setup_cli.main(['install-skills', '--answer', 'yes'], env=self.env), 1)
        self.assertIn('Legion-X', err.getvalue())


if __name__ == '__main__':
    unittest.main()
