import io, json, os, random, shutil, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from engine import asks
from installer import projects

TODAY, LATER, EARLIER = '2026-12-20', '2026-12-21', '2026-12-01'
EMPTY_MESSAGE = 'Legion has not noted any folders yet. It notes a folder each time you open Claude there.'


class ProjectsTest(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.home, True)
        self.work = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.work, True)
        self.folder = self.work / 'app'
        self.folder.mkdir()

    def key(self, folder):
        return asks.project_key(folder)

    def write_file(self, text):
        projects.path(self.home).write_text(text, encoding='utf-8')

    def stored(self):
        return json.loads(projects.path(self.home).read_text(encoding='utf-8'))

    def test_record_creates_file_and_entry(self):
        self.assertTrue(projects.record(self.home, self.folder, TODAY))
        self.assertEqual(projects.path(self.home), self.home / 'projects.json')
        self.assertEqual(projects.load(self.home), {self.key(self.folder): {
            'path': str(self.folder), 'first_seen': TODAY, 'last_used': TODAY}})
        self.assertEqual(projects.count(self.home), 1)

    def test_record_same_day_does_not_write(self):
        projects.record(self.home, self.folder, TODAY)
        before = projects.path(self.home).read_bytes()
        with mock.patch.object(projects, 'write_atomic') as write:
            self.assertFalse(projects.record(self.home, self.folder, TODAY))
        write.assert_not_called()
        self.assertEqual(projects.path(self.home).read_bytes(), before)

    def test_record_new_day_updates_last_used_keeps_first_seen(self):
        projects.record(self.home, self.folder, TODAY)
        self.assertTrue(projects.record(self.home, self.folder, LATER))
        entry = projects.load(self.home)[self.key(self.folder)]
        self.assertEqual((entry['first_seen'], entry['last_used']), (TODAY, LATER))

    def test_record_backfills_from_saved_approvals_once(self):
        other, third = self.work / 'other', self.work / 'third'
        other.mkdir()
        third.mkdir()
        asks.save(self.home, 'project', self.key(other), None, exact=['git status'])
        asks.save(self.home, 'project', self.key(third), None, patterns=['npm *'])
        projects.record(self.home, self.folder, TODAY)
        self.assertEqual(set(projects.load(self.home)), {self.key(other), self.key(third), self.key(self.folder)})
        self.assertEqual(projects.load(self.home)[self.key(other)]['path'], self.key(other))
        data = self.stored()
        del data['folders'][self.key(other)]  # forget one backfilled folder by hand
        self.write_file(json.dumps(data))
        projects.record(self.home, self.folder, TODAY)
        self.assertEqual(set(projects.load(self.home)), {self.key(third), self.key(self.folder)})

    def test_record_damaged_file_is_rewritten(self):
        self.write_file('not json')
        self.assertTrue(projects.record(self.home, self.folder, TODAY))
        self.assertEqual(list(projects.load(self.home)), [self.key(self.folder)])

    def test_record_never_raises_or_prints(self):
        blocker = self.home / 'blocked'  # a file where LEGION_HOME should be a folder
        blocker.write_text('x', encoding='utf-8')
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            self.assertTrue(projects.record(self.home, self.folder, TODAY))
            self.assertFalse(projects.record(blocker, self.folder, TODAY))
            with mock.patch.object(projects, 'write_atomic', side_effect=OSError('disk full')):
                self.assertFalse(projects.record(self.home, self.work / 'other', LATER))
        self.assertEqual((out.getvalue(), err.getvalue()), ('', ''))

    @unittest.skipUnless(os.name == 'nt', 'Windows folder names ignore case')
    def test_same_folder_different_case_is_one_entry(self):
        projects.record(self.home, self.folder, TODAY)
        projects.record(self.home, Path(str(self.folder).swapcase()), LATER)
        entries = projects.load(self.home)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[self.key(self.folder)]['last_used'], LATER)

    def test_record_many_folders_counts_each_distinct_folder_once(self):
        # seeded, so the same folders are used on every run; the count must match the distinct folders
        rng = random.Random(20261220)
        names = [f'proj-{rng.randrange(10 ** 6)}' for _ in range(12)]
        for name in names:
            (self.work / name).mkdir(exist_ok=True)
            projects.record(self.home, self.work / name, TODAY)
        self.assertEqual(projects.count(self.home), len(set(names)))
        self.assertTrue(all(not projects.record(self.home, self.work / n, TODAY) for n in names))

    def test_traces_lists_what_legion_left(self):
        (self.folder / '.legion').mkdir()
        (self.folder / '.claude' / 'skills' / 'legion-house-style').mkdir(parents=True)
        approvals = {self.key(self.folder): {'exact': ['a', 'b'], 'patterns': ['c*']}}
        self.assertEqual(projects.traces(str(self.folder), approvals),
                         ['run files (.legion)', 'project skills', '3 saved approvals'])
        self.assertEqual(projects.traces(str(self.folder), {self.key(self.folder): {'exact': ['a'], 'patterns': []}}),
                         ['run files (.legion)', 'project skills', '1 saved approval'])

    def test_traces_empty_or_missing_folder_is_empty(self):
        self.assertEqual(projects.traces(str(self.folder), {}), [])
        self.assertEqual(projects.traces(str(self.work / 'gone'), {}), [])

    def test_traces_ignores_files_and_other_skills(self):
        (self.folder / '.legion').write_text('a file, not a folder', encoding='utf-8')
        (self.folder / '.claude' / 'skills').mkdir(parents=True)
        (self.folder / '.claude' / 'skills' / 'legion-file').write_text('x', encoding='utf-8')
        (self.folder / '.claude' / 'skills' / 'other-skill').mkdir()
        approvals = {self.key(self.folder): {'exact': [], 'patterns': []}}
        self.assertEqual(projects.traces(str(self.folder), approvals), [])

    def test_report_empty(self):
        self.assertEqual(projects.report(self.home), [EMPTY_MESSAGE])

    def test_report_damaged_file_still_prints(self):
        for text in ('not json', '[1, 2]', '{"version": 1, "folders": []}', '{"version": 2, "folders": {}}'):
            with self.subTest(text=text):
                self.write_file(text)
                self.assertEqual(projects.report(self.home), [EMPTY_MESSAGE])

    def test_report_orders_most_recent_first_and_marks_gone(self):
        gone = self.work / 'gone'
        gone.mkdir()
        projects.record(self.home, gone, EARLIER)
        projects.record(self.home, self.folder, TODAY)
        gone.rmdir()
        width = max(len(str(self.folder)), len(str(gone)))
        self.assertEqual(projects.report(self.home), [
            'Legion has been used in 2 folders (most recent first):', '',
            f'  {str(self.folder):<{width}}  last used {TODAY}', '      left here: nothing',
            f'  {str(gone):<{width}}  last used {EARLIER}', '      folder gone'])

    def test_report_single_folder_lists_what_is_left(self):
        (self.folder / '.legion').mkdir()
        projects.record(self.home, self.folder, TODAY)
        lines = projects.report(self.home)
        self.assertEqual(lines[0], 'Legion has been used in 1 folder (most recent first):')
        self.assertEqual(lines[3], '      left here: run files (.legion)')

    def test_report_same_date_sorts_by_path(self):
        other = self.work / 'other'
        other.mkdir()
        projects.record(self.home, other, TODAY)
        projects.record(self.home, self.folder, TODAY)
        rows = [line.split()[0] for line in projects.report(self.home) if 'last used' in line]
        self.assertEqual(rows, sorted(str(p) for p in (self.folder, other)))

    def test_report_unicode_folder_name(self):
        folder = self.work / 'projet-café-プロジェクト'
        folder.mkdir()
        projects.record(self.home, folder, TODAY)
        self.assertIn(f'  {folder}  last used {TODAY}', projects.report(self.home))
        self.assertIn('プロジェクト', projects.path(self.home).read_text(encoding='utf-8'))

    def test_report_entry_with_odd_last_used_still_prints(self):
        other = self.work / 'other'
        other.mkdir()
        self.write_file(json.dumps({'version': 1, 'folders': {
            'a': {'path': str(self.folder), 'last_used': 5},
            'b': {'path': str(other), 'last_used': TODAY}}}))
        lines = projects.report(self.home)
        self.assertEqual(lines[0], 'Legion has been used in 2 folders (most recent first):')

    def test_report_changes_no_file(self):
        projects.record(self.home, self.folder, TODAY)
        before, names = projects.path(self.home).read_bytes(), sorted(os.listdir(self.home))
        with mock.patch.object(projects, 'write_atomic') as write:
            projects.report(self.home)
        write.assert_not_called()
        self.assertEqual(projects.path(self.home).read_bytes(), before)
        self.assertEqual(sorted(os.listdir(self.home)), names)

    def test_load_missing_file_is_empty(self):
        self.assertEqual(projects.load(self.home), {})
        self.assertEqual(projects.count(self.home), 0)

    def test_load_ignores_bad_entries(self):
        good = {'path': str(self.folder), 'first_seen': TODAY, 'last_used': TODAY}
        for text in ('{"version": 2, "folders": {}}', '[]', '{"version": 1, "folders": []}', '{"version": 1}'):
            with self.subTest(text=text):
                self.write_file(text)
                self.assertEqual(projects.load(self.home), {})
        self.write_file(json.dumps({'version': 1, 'folders': {
            'nopath': {'last_used': TODAY}, 'notdict': 'x', 'badpath': {'path': 5}, 'ok': good}}))
        self.assertEqual(projects.load(self.home), {'ok': good})


MARK = '<!-- legion-skill: generated by /legion:setup-project on 2026-12-21; edit freely, rerun keeps your edits -->'


class LegionSkillsTest(unittest.TestCase):
    def setUp(self):
        self.proj = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.proj, True)
        self.skills = self.proj / '.claude' / 'skills'
        self.skills.mkdir(parents=True)

    def skill(self, name, filename='SKILL.md', text=MARK):
        (self.skills / name).mkdir(exist_ok=True)
        (self.skills / name / filename).write_text(text + '\n', encoding='utf-8')

    def test_user_skill_without_marker_stays(self):
        self.skill('legion-mine', text='my own skill')
        self.assertEqual(projects.legion_skills(self.proj), [])

    def test_marker_in_proposed_file_counts(self):
        self.skill('legion-proposed', filename='SKILL.proposed.md')
        self.assertEqual(projects.legion_skills(self.proj), [self.skills / 'legion-proposed'])

    def test_symlink_to_a_folder_outside_is_not_listed(self):
        outside = self.proj.parent / (self.proj.name + '-outside')
        outside.mkdir()
        self.addCleanup(shutil.rmtree, outside, True)
        (outside / 'SKILL.md').write_text(MARK + '\n', encoding='utf-8')
        try: os.symlink(outside, self.skills / 'legion-link', target_is_directory=True)
        except (OSError, NotImplementedError): self.skipTest('symlinks cannot be made here')
        self.assertEqual(projects.legion_skills(self.proj), [])
        self.assertTrue((outside / 'SKILL.md').exists())


if __name__ == '__main__':
    unittest.main()
