"""C4: skills drafted by 0.8.1 (legion-* name, legacy marker) are read and reported; a new draft named legion-* is refused. Temp folders only."""
import hashlib, tempfile, unittest
from pathlib import Path

from engine import setup, skill_install as si
from test_skill_install import MARKER_LINE, draft_text

LEGACY_LINE = MARKER_LINE.replace('<!-- solis-skill:', '<!-- legion-skill:').replace('/solis:', '/legion:')
NAMES = [('legion-other', True), ('legion-a', True), ('legion-x-y-z', True), ('legion-', False), ('legion-Other', False),
         ('legion-a.b', False), ('legion_x', False), ('mine-legion', False)]


class LegacySkills(unittest.TestCase):
    def setUp(self):
        self.project = Path(tempfile.mkdtemp()) / 'proj'
        self.project.mkdir()

    def legacy_file(self, name):
        text = draft_text(name, '- old rule').replace(MARKER_LINE, LEGACY_LINE)
        path = self.project / si.TARGET / name / 'SKILL.md'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode('utf-8'))
        return path, text

    def test_legacy_marker_line_passes_the_skill_checks(self):
        self.assertEqual(si.skill_problems(draft_text('solis-python', '- a').replace(MARKER_LINE, LEGACY_LINE)), [])

    def test_recorded_legacy_names_are_read_and_others_are_not(self):
        for name, read in NAMES:
            with self.subTest(name=name):
                entry = {'name': name, 'path': f'{si.TARGET}/{name}/SKILL.md', 'sha1': 'a' * 40}
                self.assertEqual(name in si._recorded({'skills': [entry]}), read)

    def add_draft(self, name, body):
        drafts = self.project / si.drafts_rel(self.project) / name / 'SKILL.md'
        drafts.parent.mkdir(parents=True, exist_ok=True)
        drafts.write_bytes(draft_text(name, body).encode('utf-8'))

    def test_recorded_legacy_skill_no_longer_drafted_is_reported_then_dropped(self):
        path, text = self.legacy_file('legion-other')
        setup.save(self.project, {'answer': 'yes', 'skills': [{'name': 'legion-other', 'path': f'{si.TARGET}/legion-other/SKILL.md',
                                                               'sha1': hashlib.sha1(text.encode('utf-8')).hexdigest()}]})
        self.add_draft('solis-python', '- new')
        results = {r['name']: r['outcome'] for r in si.install(self.project, 'yes')}
        self.assertEqual(results, {'solis-python': 'written', 'legion-other': 'no longer generated'})
        self.assertEqual(path.read_text(encoding='utf-8'), text)
        self.assertNotIn('legion-other', [s['name'] for s in setup.load(self.project)['skills']])

    def test_no_longer_drafted_skill_is_reported_once_second_run_is_silent(self):
        self.legacy_file('legion-other')
        setup.save(self.project, {'answer': 'yes', 'skills': [{'name': 'legion-other', 'path': f'{si.TARGET}/legion-other/SKILL.md',
                                                               'sha1': 'a' * 40}]})
        self.add_draft('solis-python', '- new')
        self.assertIn('legion-other', [r['name'] for r in si.install(self.project, 'yes')])
        self.add_draft('solis-python', '- new')
        self.assertNotIn('legion-other', [r['name'] for r in si.install(self.project, 'yes')])

    def test_redrafted_skill_changed_by_team_is_kept_with_proposal_beside_it(self):
        self.add_draft('solis-python', '- first')
        si.install(self.project, 'yes')
        target = self.project / si.TARGET / 'solis-python' / 'SKILL.md'
        team_text = target.read_text(encoding='utf-8') + '\n- team edit\n'
        target.write_text(team_text, encoding='utf-8')
        self.add_draft('solis-python', '- second')
        results = {r['name']: r['outcome'] for r in si.install(self.project, 'yes')}
        self.assertEqual(results['solis-python'], 'kept')
        self.assertEqual(target.read_text(encoding='utf-8'), team_text)
        proposal = target.parent / 'SKILL.proposed.md'
        self.assertIn('- second', proposal.read_text(encoding='utf-8'))

    def test_draft_named_legion_is_refused_and_nothing_is_written(self):
        for name in ('legion-python', 'legion-x-y'):
            with self.subTest(name=name):
                project = Path(tempfile.mkdtemp()) / 'proj'
                draft = project / si.drafts_rel(project) / name / 'SKILL.md'
                draft.parent.mkdir(parents=True)
                draft.write_bytes(draft_text(name, '- a').replace(MARKER_LINE, LEGACY_LINE).encode('utf-8'))
                with self.assertRaises(si.InstallError) as ctx:
                    si.install(project, 'yes')
                self.assertIn(name, str(ctx.exception))
                self.assertFalse((project / '.claude').exists())


if __name__ == '__main__':
    unittest.main()
