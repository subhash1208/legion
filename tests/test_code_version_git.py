"""Code fingerprints inside git: git lists the files, the small git skip list applies, nested repositories and submodules are listed."""
import io, os, shutil, subprocess, tempfile, unittest
from pathlib import Path
from unittest import mock

from engine import code_version
from documents_support import Project
from test_code_version import KEYS

FSMONITOR_OFF = ['git', '-c', 'core.fsmonitor=false']
IDENTITY = ['-c', 'user.name=t', '-c', 'user.email=t@example.invalid']


class Git(Project):
    def setUp(self):
        super().setUp()
        if shutil.which('git') is None:
            self.skipTest('git is not installed')
        subprocess.run(['git', 'init', '-q'], cwd=self.project, check=True, capture_output=True)

    def git(self, *args, cwd=None):
        subprocess.run(['git', *args], cwd=cwd or self.project, check=True, capture_output=True)

    def commit(self, repo):
        self.git('add', '-A', cwd=repo)
        self.git(*IDENTITY, 'commit', '-q', '-m', 'one', cwd=repo)

    def nested(self, *parts):
        """A folder inside the project that is its own repository, with one committed file."""
        repo = self.project.joinpath(*parts)
        repo.mkdir(parents=True)
        self.git('init', '-q', cwd=repo)
        (repo / 'lib.py').write_text('x = 1\n', encoding='utf-8')
        self.commit(repo)
        return repo

    def test_files_in_git_lists_untracked_files_and_skips_ignored(self):
        self.put('.gitignore', b'ignored.py\n')
        self.put('ignored.py')
        self.put('kept.py')
        got = code_version.files(self.project)
        self.assertIn('kept.py', got)
        self.assertNotIn('ignored.py', got)

    def test_files_in_git_keeps_spaces_and_unicode_names(self):
        self.put('my dir/h\u00e9llo w\u00f6rld.py')
        self.put('\u00fcn\u00ef.ts')
        got = code_version.files(self.project)
        self.assertIn('my dir/h\u00e9llo w\u00f6rld.py', got)
        self.assertIn('\u00fcn\u00ef.ts', got)

    def test_files_in_git_never_opens_key_like_files(self):
        for k in KEYS:
            self.put(k, b'TOKEN=abc\n')
        self.put('app.py')
        opened, real = [], io.open

        def spy(file, *args, **kw):
            if isinstance(file, (str, os.PathLike)):
                opened.append(Path(file).name)
            return real(file, *args, **kw)

        with mock.patch('builtins.open', spy), mock.patch('io.open', spy):
            got = code_version.files(self.project)
        self.assertIn('app.py', opened)
        self.assertFalse({Path(k).name for k in KEYS} & set(opened))
        self.assertFalse({Path(k).name for k in KEYS} & {Path(k).name for k in got})

    def test_files_in_git_skips_only_the_git_skip_list(self):
        for d in ('node_modules', 'vendor', '.venv', 'venv', '__pycache__', '.claude', '.solis', '.legion'):
            self.put(f'{d}/inside.py')
        for d in ('docs', 'coverage', 'bin', 'build', '.cache'):
            self.put(f'{d}/x.py')
        self.put('package-lock.json', b'{}\n')
        self.put('app.py')
        got = set(code_version.files(self.project))
        self.assertEqual(got, {'app.py', 'docs/x.py', 'coverage/x.py', 'bin/x.py', 'build/x.py', '.cache/x.py'})

    def test_files_ignored_by_a_parent_repo_come_from_the_walk(self):
        outer = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, outer, True)
        subprocess.run(['git', 'init', '-q'], cwd=outer, check=True, capture_output=True)
        (outer / '.gitignore').write_text('my project/\n', encoding='utf-8')
        project = outer / 'my project'
        project.mkdir()
        (project / 'app.py').write_text('x = 1\n', encoding='utf-8')
        self.assertIn('app.py', code_version.files(project))

    def test_files_in_git_a_deleted_tracked_file_is_not_listed(self):
        self.put('gone.py')
        self.git('add', 'gone.py')
        (self.project / 'gone.py').unlink()
        self.put('app.py')
        self.assertEqual(list(code_version.files(self.project)), ['app.py'])

    def test_files_in_git_an_uncommitted_change_is_listed_with_its_contents(self):
        self.put('app.py', b'x = 1\n')
        self.git('add', 'app.py')
        self.git(*IDENTITY, 'commit', '-q', '-m', 'one')
        before = code_version.files(self.project)['app.py']
        self.put('app.py', b'x = 2\n')
        self.assertNotEqual(code_version.files(self.project)['app.py'], before)

    def test_files_in_git_a_nested_repository_is_listed_with_its_folder_in_front(self):
        self.nested('vendored-lib')
        got = code_version.files(self.project)
        self.assertTrue(any(k == 'vendored-lib' or k.startswith('vendored-lib/') for k in got), sorted(got))

    def test_files_in_git_a_nested_repository_change_inside_changes_the_version(self):
        nested = self.nested('vendored-lib')
        vid = code_version.save(self.project, code_version.files(self.project))
        (nested / 'lib.py').write_text('x = 2\n', encoding='utf-8')
        changed = code_version.changed(self.project, vid, code_version.files(self.project))
        self.assertTrue(any(p.rstrip('/').startswith('vendored-lib') for p in changed), changed)

    def test_files_in_git_a_nested_repository_five_levels_deep_is_listed(self):
        self.nested(*[f'd{i}' for i in range(5)])
        got = code_version.files(self.project)
        self.assertTrue(any(k.startswith('d0/d1/d2/d3/d4') for k in got), sorted(got))

    def test_files_in_git_a_nested_repository_seven_levels_deep_is_listed(self):
        self.nested(*[f'd{i}' for i in range(7)])
        got = code_version.files(self.project)
        self.assertTrue(any(k.startswith('d0/d1/d2/d3/d4/d5/d6') for k in got), sorted(got))

    def test_files_in_git_a_submodule_is_listed_and_a_change_inside_changes_the_version(self):
        src = self.base / 'lib-src'
        src.mkdir()
        self.git('init', '-q', cwd=src)
        (src / 'lib.py').write_text('x = 1\n', encoding='utf-8')
        self.commit(src)
        self.git('-c', 'protocol.file.allow=always', 'submodule', 'add', '-q', src.as_posix(), 'subm')
        got = code_version.files(self.project)
        self.assertTrue(any(k == 'subm' or k.startswith('subm/') for k in got), sorted(got))
        vid = code_version.save(self.project, got)
        (self.project / 'subm' / 'lib.py').write_text('x = 2\n', encoding='utf-8')
        changed = code_version.changed(self.project, vid, code_version.files(self.project))
        self.assertTrue(any(p.rstrip('/').startswith('subm') for p in changed), changed)

    def test_files_in_git_config_under_a_secret_named_nested_repository_or_submodule_is_never_opened(self):
        self.nested('team-secrets', 'proj')
        self.put('team-secrets/proj/values.yaml', b'TOKEN: abc\n')
        self.nested('credentials-repo')
        self.put('credentials-repo/config.yaml', b'TOKEN: abc\n')
        src = self.base / 'values-src'
        src.mkdir()
        self.git('init', '-q', cwd=src)
        (src / 'values.yaml').write_text('TOKEN: abc\n', encoding='utf-8')
        self.commit(src)
        self.git('-c', 'protocol.file.allow=always', 'submodule', 'add', '-q', src.as_posix(), 'team-secrets/subm')
        opened, real = [], io.open

        def spy(file, *args, **kw):
            if isinstance(file, (str, os.PathLike)):
                opened.append(Path(file).name)
            return real(file, *args, **kw)

        with mock.patch('builtins.open', spy), mock.patch('io.open', spy):
            code_version.files(self.project)
        self.assertFalse({'values.yaml', 'config.yaml'} & set(opened), opened)

    def test_files_in_git_a_bad_git_exit_falls_back_to_the_walk(self):
        self.put('app.py')
        failed = subprocess.CompletedProcess(['git'], 128, b'', b'fatal')
        with mock.patch('subprocess.run', return_value=failed):
            self.assertEqual(list(code_version.files(self.project)), ['app.py'])

    def test_files_git_calls_carry_the_fsmonitor_and_no_lock_flags(self):
        self.put('app.py')
        real = subprocess.run
        calls = []

        def spy(argv, *args, **kw):
            calls.append(list(argv))
            return real(argv, *args, **kw)

        with mock.patch.object(subprocess, 'run', side_effect=spy):
            code_version.files(self.project)
        self.assertTrue(calls, 'no git call was made, so nothing was checked')
        for argv in calls:
            self.assertEqual(argv[:3], FSMONITOR_OFF, argv)
            if 'status' in argv or 'diff' in argv:
                self.assertIn('--no-optional-locks', argv)


if __name__ == '__main__':
    unittest.main()
