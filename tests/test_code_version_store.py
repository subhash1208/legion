"""Saved code versions: ids, what is kept on disk, load and changed."""
import json, re, unittest
from unittest import mock

from engine import code_version, state
from documents_support import Project

HEX16 = re.compile(r'^[0-9a-f]{16}$')
VERSION_FILE = re.compile(r'^[0-9a-f]{16}\.json$')


class Versions(Project):
    def versions_dir(self):
        return state.folder(self.project) / 'code-versions'

    def kept(self):
        return {p.stem for p in self.versions_dir().glob('*.json') if VERSION_FILE.match(p.name)}

    def write_stamps(self, entries):
        p = state.folder(self.project) / 'documents.json'
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(entries), encoding='utf-8')

    def test_save_returns_the_same_id_for_the_same_files_in_any_order(self):
        a = code_version.save(self.project, {'a.py': '1', 'b.py': '2'})
        b = code_version.save(self.project, {'b.py': '2', 'a.py': '1'})
        self.assertRegex(a, HEX16)
        self.assertEqual(a, b)

    def test_save_different_files_give_a_different_id(self):
        a = code_version.save(self.project, {'a.py': '1'})
        b = code_version.save(self.project, {'a.py': '2'})
        self.assertNotEqual(a, b)

    def test_save_writes_the_version_under_the_solis_folder_without_a_commit_field(self):
        vid = code_version.save(self.project, {'a.py': '1'})
        data = json.loads((self.versions_dir() / f'{vid}.json').read_text(encoding='utf-8'))
        self.assertNotIn('commit', json.dumps(data))

    def test_save_never_asks_git_for_a_commit(self):
        with mock.patch('subprocess.run', side_effect=AssertionError('git was called')):
            code_version.save(self.project, {'a.py': '1'})

    def test_save_with_no_stamps_keeps_the_version_it_just_saved(self):
        vid = code_version.save(self.project, {'a.py': '1'})
        self.assertIsNotNone(code_version.load(self.project, vid))

    def test_save_keeps_a_stamped_version_and_removes_unnamed_ones(self):
        a = code_version.save(self.project, {'a.py': '1'})
        self.write_stamps({'inception/x/x.md': {'version': a, 'sha': '0' * 16, 'stage': 's', 'owner': 'r t', 'at': 't'}})
        b = code_version.save(self.project, {'a.py': '2'})
        c = code_version.save(self.project, {'a.py': '3'})
        self.assertEqual(self.kept(), {a, c})
        self.assertNotIn(b, self.kept())

    def test_save_keeps_the_version_an_open_stamp_names(self):
        a = code_version.save(self.project, {'a.py': '1'})
        self.write_stamps({'inception/x/x.md': {'version': a, 'sha': '0' * 16, 'stage': 's', 'owner': 'r t', 'at': 't',
                                                 'open': True}})
        code_version.save(self.project, {'a.py': '2'})
        self.assertIn(a, self.kept())

    def test_save_works_when_the_stamps_file_is_broken(self):
        self.write_stamps({})
        (state.folder(self.project) / 'documents.json').write_text('{', encoding='utf-8')
        vid = code_version.save(self.project, {'a.py': '1'})
        self.assertRegex(vid, HEX16)
        self.assertIsNotNone(code_version.load(self.project, vid))

    def test_load_returns_the_saved_files(self):
        vid = code_version.save(self.project, {'a.py': 'abc', 'b/c.py': 'def'})
        self.assertEqual(code_version.load(self.project, vid), {'a.py': 'abc', 'b/c.py': 'def'})

    def test_load_unknown_or_unsafe_version_is_none(self):
        code_version.save(self.project, {'a.py': '1'})
        for v in ['0' * 16, '', '..', '../../x', 'a/b', '..\\x']:
            with self.subTest(version=v):
                self.assertIsNone(code_version.load(self.project, v))

    def test_load_broken_version_file_is_none_and_changed_is_none(self):
        vid = code_version.save(self.project, {'a.py': '1'})
        (self.versions_dir() / f'{vid}.json').write_text('{not json', encoding='utf-8')
        self.assertIsNone(code_version.load(self.project, vid))
        self.assertIsNone(code_version.changed(self.project, vid, {'a.py': '1'}))

    def test_changed_same_files_is_empty(self):
        vid = code_version.save(self.project, {'a.py': '1'})
        self.assertEqual(code_version.changed(self.project, vid, {'a.py': '1'}), [])

    def test_changed_lists_added_changed_and_deleted_sorted(self):
        vid = code_version.save(self.project, {'a.py': '1', 'b.py': '2', 'c.py': '3'})
        now = {'a.py': '1', 'b.py': '9', 'd.py': '4'}
        self.assertEqual(code_version.changed(self.project, vid, now), ['b.py', 'c.py', 'd.py'])

    def test_changed_unknown_version_is_none(self):
        self.assertIsNone(code_version.changed(self.project, '0' * 16, {'a.py': '1'}))

    def test_changed_deleted_file_counts_as_changed(self):
        vid = code_version.save(self.project, {'gone.py': '1', 'a.py': '2'})
        self.assertEqual(code_version.changed(self.project, vid, {'a.py': '2'}), ['gone.py'])

    def test_changed_a_real_file_that_vanished_since_the_version_counts_as_deleted(self):
        self.put('a.py', b'x = 1\n')
        vid = code_version.save(self.project, code_version.files(self.project))
        (self.project / 'a.py').unlink()
        self.assertEqual(code_version.changed(self.project, vid, code_version.files(self.project)), ['a.py'])

    def test_changed_line_endings_only_is_not_a_change(self):
        self.put('a.py', b'x = 1\n')
        vid = code_version.save(self.project, code_version.files(self.project))
        self.put('a.py', b'x = 1\r\n')
        self.assertEqual(code_version.changed(self.project, vid, code_version.files(self.project)), [])

    def test_changed_escaped_name_is_listed_once(self):
        vid = code_version.save(self.project, {'bad\\udcff.py': '1'})
        self.assertEqual(code_version.changed(self.project, vid, {'bad\\udcff.py': '2'}), ['bad\\udcff.py'])


if __name__ == '__main__':
    unittest.main()
