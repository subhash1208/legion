import io, os, contextlib, subprocess, tempfile, unittest
from pathlib import Path
from unittest import mock
from tools.export_public import export, main

ROOT = Path(__file__).resolve().parents[1]
GIT = ['git', '-c', 'user.name=t', '-c', 'user.email=t', '-c', f'core.hooksPath={os.devnull}',
       '-c', 'commit.gpgsign=false', '-c', 'core.autocrlf=false']
WINDOWS_USER_PATH = 'C:' + '\\' + 'Users' + '\\someone\\x'  # built from pieces so this file does not trip the check


class ExportTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.root = self.base / 'repo'
        self.root.mkdir()
        self.git('init', '-q')

    def git(self, *args):
        subprocess.run([*GIT, *args], cwd=self.root, check=True, capture_output=True)

    def write(self, rel, text, track=True):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
        if track:
            self.git('add', '--', rel)

    def commit(self):
        self.git('commit', '-q', '-m', 'test')

    def test_export_copies_tracked_files_only(self):
        self.write('README.md', 'hello')
        self.write('src/app.py', 'print(1)')
        self.write('docs/ünï.txt', 'unicode name')
        self.write('trials/results/run1.json', '{}')
        self.write('.superpowers/x', 'local plan')
        self.write('draft.txt', 'untracked', track=False)
        self.commit()
        target = self.base / 'out'
        left = export(target, root=self.root)
        self.assertEqual(
            sorted(p.relative_to(target).as_posix() for p in target.rglob('*') if p.is_file()),
            ['README.md', 'docs/ünï.txt', 'src/app.py'])
        self.assertEqual(sorted(left), ['.superpowers/x (local plan workspace)',
                                        'trials/results/run1.json (trial results)'])

    def test_export_refuses_non_empty_target(self):
        self.write('README.md', 'hello')
        self.commit()
        target = self.base / 'out'
        target.mkdir()
        (target / 'old.txt').write_text('keep me', encoding='utf-8')
        with self.assertRaises(ValueError):
            export(target, root=self.root)
        self.assertFalse((target / 'README.md').exists())

    def test_export_refuses_target_that_is_a_file(self):
        self.write('README.md', 'hello')
        self.commit()
        target = self.base / 'file.txt'
        target.write_text('x', encoding='utf-8')
        with self.assertRaises(ValueError):
            export(target, root=self.root)

    def test_export_stops_on_private_content(self):
        self.write('notes.md', f'Config lives in {WINDOWS_USER_PATH}')
        self.commit()
        target = self.base / 'out'
        with self.assertRaises(ValueError) as caught:
            export(target, root=self.root)
        self.assertIn('notes.md', str(caught.exception))
        self.assertIn('user path', str(caught.exception))
        self.assertTrue((target / 'notes.md').exists())  # copies stay for the owner to inspect

    def test_export_applies_private_terms_from_untracked_local_file(self):
        self.write('.public-check.local', 'projectnova\n', track=False)
        self.write('readme.md', 'Built for projectnova')
        self.commit()
        target = self.base / 'out'
        with self.assertRaises(ValueError) as caught:
            export(target, root=self.root)
        self.assertIn('private term', str(caught.exception))
        self.assertFalse((target / '.public-check.local').exists())

    def test_export_honours_allow_lines_from_local_file(self):
        self.write('.public-check.local', 'projectnova\nallow: projectnova-ok\n', track=False)
        self.write('readme.md', 'Repo projectnova-ok is fine')
        self.commit()
        target = self.base / 'out'
        export(target, root=self.root)
        self.assertTrue((target / 'readme.md').exists())
        self.assertFalse((target / '.public-check.local').exists())

    def test_export_leaves_out_tracked_symlink(self):
        (self.base / 'outside.txt').write_text('SECRET', encoding='utf-8')
        sha = subprocess.run([*GIT, 'hash-object', '-w', '--stdin'], cwd=self.root, input=b'../outside.txt',
                             capture_output=True, check=True).stdout.decode('ascii').strip()
        self.git('config', 'core.symlinks', 'false')  # so a plain file can stand for the link on every machine
        self.git('update-index', '--add', '--cacheinfo', f'120000,{sha},link')
        (self.root / 'link').write_bytes(b'../outside.txt')  # matches the recorded link, so the tree stays clean
        self.write('README.md', 'hello')
        self.commit()
        target = self.base / 'out'
        left = export(target, root=self.root)
        self.assertFalse((target / 'link').exists())
        self.assertIn('link (symlink)', left)
        self.assertTrue((target / 'README.md').exists())

    def test_export_refuses_tracked_private_word_list(self):
        self.write('.public-check.local', 'projectnova\n', track=False)
        self.git('update-index', '--add', '--', '.public-check.local')
        self.write('README.md', 'hello')
        self.commit()
        target = self.base / 'out'
        with self.assertRaises(ValueError) as caught:
            export(target, root=self.root)
        self.assertIn('the private word list .public-check.local is tracked; untrack it first', str(caught.exception))
        self.assertFalse(target.exists())

    def test_export_refuses_uncommitted_edits(self):
        self.write('README.md', 'hello')
        self.commit()
        (self.root / 'README.md').write_bytes(b'edited but not committed')
        target = self.base / 'out'
        with self.assertRaises(ValueError) as caught:
            export(target, root=self.root)
        self.assertIn('commit or discard your changes first', str(caught.exception))
        self.assertFalse(target.exists())

    def test_export_refuses_root_that_is_not_a_repo(self):
        plain = self.base / 'plain'
        plain.mkdir()
        (plain / 'a.txt').write_text('x', encoding='utf-8')
        target = self.base / 'out'
        with self.assertRaises(ValueError):
            export(target, root=plain)
        self.assertFalse(target.exists())

    def test_export_holds_committed_text_for_assume_unchanged_file(self):
        self.write('note.txt', 'committed text')
        self.commit()
        self.git('update-index', '--assume-unchanged', '--', 'note.txt')
        (self.root / 'note.txt').write_bytes(b'edited on disk')
        target = self.base / 'out'
        export(target, root=self.root)
        self.assertEqual((target / 'note.txt').read_bytes(), b'committed text')

    def test_export_writes_committed_bytes_not_checkout(self):
        (self.root / 'note.txt').write_bytes(b'line1\nline2\n')
        self.git('add', '--', 'note.txt')
        self.commit()
        self.git('config', 'core.autocrlf', 'true')
        (self.root / 'note.txt').write_bytes(b'line1\r\nline2\r\n')  # a Windows checkout would look like this
        self.git('update-index', '--assume-unchanged', '--', 'note.txt')  # git reports CRLF as modified, so hide it
        target = self.base / 'out'
        export(target, root=self.root)
        self.assertEqual((target / 'note.txt').read_bytes(), b'line1\nline2\n')

    def test_export_leaves_out_file_that_is_a_symlink_on_disk(self):
        self.write('a.txt', 'a')
        self.write('c.txt', 'c')
        self.commit()
        target = self.base / 'out'
        real_is_symlink = Path.is_symlink
        with mock.patch.object(Path, 'is_symlink', lambda self: self.name == 'a.txt' or real_is_symlink(self)):
            left = export(target, root=self.root)
        self.assertFalse((target / 'a.txt').exists())
        self.assertIn('a.txt (symlink)', left)
        self.assertTrue((target / 'c.txt').exists())

    def test_export_leaves_out_file_resolving_outside_repo(self):
        self.write('b.txt', 'b')
        self.write('c.txt', 'c')
        self.commit()
        target = self.base / 'out'
        real_resolve = Path.resolve
        outside = self.base / 'elsewhere' / 'b.txt'

        def fake_resolve(self, *args, **kwargs):
            return outside if self.name == 'b.txt' else real_resolve(self, *args, **kwargs)

        with mock.patch.object(Path, 'resolve', fake_resolve):
            left = export(target, root=self.root)
        self.assertFalse((target / 'b.txt').exists())
        self.assertIn('b.txt (points outside the repo)', left)
        self.assertTrue((target / 'c.txt').exists())

    def test_export_reports_missing_git_as_value_error(self):
        target = self.base / 'out'
        with mock.patch('tools.export_public.subprocess.run', side_effect=FileNotFoundError('git')):
            with self.assertRaises(ValueError) as caught:
                export(target, root=self.root)
        self.assertIn('could not run git', str(caught.exception))
        self.assertFalse(target.exists())

    def test_export_into_folder_inside_repo(self):
        self.write('README.md', 'hello')
        self.commit()
        target = self.root / 'out'
        left = export(target, root=self.root)
        self.assertEqual([p.relative_to(target).as_posix() for p in target.rglob('*') if p.is_file()], ['README.md'])
        self.assertEqual(left, [])

    def test_export_refuses_target_equal_to_root(self):
        self.write('README.md', 'hello')
        self.commit()
        with self.assertRaises(ValueError):
            export(self.root, root=self.root)

    def test_cli_reports_private_content_and_exit_code(self):
        self.write('notes.md', f'Config lives in {WINDOWS_USER_PATH}')
        self.commit()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = main(['export_public.py', str(self.base / 'out')], root=self.root)
        self.assertEqual(code, 1)
        self.assertIn('user path', out.getvalue())

    def test_cli_prints_summary_when_clean(self):
        self.write('README.md', 'hello')
        self.write('.superpowers/x', 'local plan')
        self.commit()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = main(['export_public.py', str(self.base / 'out')], root=self.root)
        self.assertEqual(code, 0)
        text = out.getvalue()
        self.assertIn('copied 1 file(s)', text)
        self.assertIn('.superpowers/x (local plan workspace)', text)
        self.assertIn('public content is clean', text)


class ChecklistTest(unittest.TestCase):
    def test_checklist_order(self):
        lines = (ROOT / 'docs' / 'release-checklist.md').read_text(encoding='utf-8').splitlines()
        items = [line for line in lines if line[:1].isdigit() and '. ' in line[:4]]
        keys = ['Trials report passed', 'tools/check_public.py', 'tools/bump_version.py',
                'pull request from `develop` into `main`', 'owner merges', 'Tag `v<version>`',
                '`develop` is the default branch', 'Protect `main` and `develop`', 'No CLA',
                'Check that the repo is public', 'cloud session',
                'Raise the version in .claude-plugin/plugin.json']
        self.assertEqual(len(items), 12)
        for item, key in zip(items, keys):
            self.assertIn(key, item)
        self.assertIn('python -m trials.run', items[0])
        self.assertIn('python -m trials.score', items[0])
        self.assertIn('CODEOWNERS', items[4])
        self.assertIn('`main`', items[5])  # the tag is cut on main
        self.assertIn('`main`', items[6])  # the default branch is develop; work reaches main by pull request from develop
        self.assertIn('pull request', items[6])
        self.assertIn('.github/workflows/pr-checks.yml', items[7])
        self.assertIn('.github/CODEOWNERS', items[7])
        self.assertIn('claude plugin update', items[11])


if __name__ == '__main__':
    unittest.main()
