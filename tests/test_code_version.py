"""Code fingerprints without git: what counts as code, key-like files are never opened, big files by size and time."""
import io, os, re, shutil, sys, tempfile, unittest
from contextlib import ExitStack
from pathlib import Path
from unittest import mock

from engine import code_version, setup, state
from documents_support import Project
from link_support import make_link


def refuse(name, exc):
    """Every open of a file with this name raises exc, in builtins.open and io.open."""
    real = io.open

    def fake(file, *args, **kw):
        if isinstance(file, (str, os.PathLike)) and Path(file).name == name:
            raise exc
        return real(file, *args, **kw)
    stack = ExitStack()
    stack.enter_context(mock.patch('builtins.open', fake))
    stack.enter_context(mock.patch('io.open', fake))
    return stack

KEYS = ['.env', '.env.local', '.env.example', 'config/.env.production', '.envrc', 'credentials.json', 'aws_credentials.py',
        'API_SECRET.py', 'service-account.json', 'prod_secret.yaml', 'config/db-credentials.py', 'secrets.py',
        'private_key.py', 'apikey.py', 'keystore.py', 'adminsdk.py', 'tokens.json', 'password.json', 'token.yaml',
        'my-secrets/settings.json', 'Credentials/config.yaml']
READ = ['token.py', 'password_reset.js', 'environment.py', 'envfile.py', 'tokenizer.py']
EXTRA_SUFFIXES = ['.html', '.htm', '.css', '.scss', '.less', '.json', '.yaml', '.yml', '.toml', '.xml', '.gradle',
                  '.csproj', '.graphql', '.proto', '.prisma']
NEW_SUFFIXES = ['.lua', '.kts', '.r', '.zig', '.astro', '.razor', '.cshtml', '.bat', '.cmd', '.psm1', '.ipynb', '.m',
                '.mm', '.pl', '.groovy', '.clj', '.fs', '.vb', '.sass', '.mdx']
EXTRA_NAMES = ['Dockerfile', 'Makefile', 'requirements.txt', 'Gemfile', 'go.mod']
LOCKS = ['package-lock.json', 'yarn.lock', 'Cargo.lock', 'poetry.lock', 'pnpm-lock.yaml', 'Gemfile.lock', 'x.lock.json']
HEX16 = re.compile(r'^[0-9a-f]{16}$')


class Walk(Project):
    """Folders without git: the walk of setup.code_files is the whole list."""

    def fingerprint(self):
        """files() and the names of every file it opened while it ran."""
        opened, real = [], io.open

        def spy(file, *args, **kw):
            if isinstance(file, (str, os.PathLike)):
                opened.append(Path(file).name)
            return real(file, *args, **kw)

        with mock.patch('builtins.open', spy), mock.patch('io.open', spy):
            got = code_version.files(self.project)
        return got, opened

    def test_files_crlf_and_lf_give_the_same_fingerprint(self):
        self.put('a.py', b'x = 1\r\ny = 2\r\n')
        self.put('b.py', b'x = 1\ny = 2\n')
        got = code_version.files(self.project)
        self.assertEqual(got['a.py'], got['b.py'])

    def test_files_fingerprint_is_sixteen_hex_digits_and_keys_are_posix(self):
        self.put('pkg/mod.py')
        got = code_version.files(self.project)
        self.assertEqual(list(got), ['pkg/mod.py'])
        self.assertRegex(got['pkg/mod.py'], HEX16)

    def test_files_changed_content_changes_the_fingerprint(self):
        self.put('app.py', b'x = 1\n')
        before = code_version.files(self.project)['app.py']
        self.put('app.py', b'x = 2\n')
        self.assertNotEqual(code_version.files(self.project)['app.py'], before)

    def test_files_keeps_code_suffixes_in_any_case_and_names(self):
        names = [f'app{s}' for s in sorted(setup.CODE_SUFFIXES | set(EXTRA_SUFFIXES) | set(NEW_SUFFIXES))]
        names += [f'UPPER{s.upper()}' for s in NEW_SUFFIXES[:3]] + EXTRA_NAMES
        for n in names:
            self.put(n)
        got = code_version.files(self.project)
        for n in names:
            with self.subTest(name=n):
                self.assertIn(n, got)

    def test_files_more_languages_count_as_code(self):
        names = ['main.cob', 'prog.cbl', 'Main.hs', 'app.dart', 'app.ex', 'app.exs', 'x.erl', 'x.jl']
        for n in names:
            self.put(n)
        got = code_version.files(self.project)
        for n in names:
            with self.subTest(name=n):
                self.assertIn(n, got)

    def test_files_leaves_out_other_files_and_lock_files(self):
        names = ['README.md', 'notes.txt', 'picture.png', 'module.pyc'] + LOCKS
        for n in names:
            self.put(n)
        got = code_version.files(self.project)
        for n in names:
            with self.subTest(name=n):
                self.assertNotIn(n, got)

    def test_files_skips_folders_that_are_never_code(self):
        skipped = sorted(setup.SKIP_DIRS | {'.mypy_cache', '.pytest_cache', '.ruff_cache', '.nuxt', '.turbo',
                                            '.svelte-kit', '.cache', 'coverage', '.idea', '.vscode', 'obj', 'bin', 'out', 'tmp'})
        for d in skipped:
            with self.subTest(folder=d):
                self.put(f'{d}/inside.py')
        self.put('app.py')
        self.assertEqual(list(code_version.files(self.project)), ['app.py'])

    def test_files_walk_goes_forty_folders_deep_without_git(self):
        inside = '/'.join(f'd{i}' for i in range(40)) + '/ok.py'
        too_deep = '/'.join(f'd{i}' for i in range(41)) + '/no.py'
        self.put(inside)
        self.put(too_deep)
        got = code_version.files(self.project)
        self.assertIn(inside, got)
        self.assertNotIn(too_deep, got)

    def test_files_java_file_twelve_folders_deep_is_listed_without_git(self):
        rel = '/'.join(f'src{i}' for i in range(12)) + '/Main.java'
        self.put(rel)
        self.assertIn(rel, code_version.files(self.project))

    def test_files_source_in_a_credentials_folder_is_read_but_its_config_is_not(self):
        self.put('src/credentials/login.ts', b'export const x = 1;\n')
        self.put('src/credentials/prod.yaml', b'TOKEN: abc\n')
        got, opened = self.fingerprint()
        self.assertIn('login.ts', opened)
        self.assertNotIn('prod.yaml', opened)
        self.assertIn('src/credentials/login.ts', got)
        self.assertNotIn('src/credentials/prod.yaml', got)

    def test_files_broken_cache_file_is_ignored(self):
        self.put('app.py', b'x = 1\n')
        good = code_version.files(self.project)
        cache = state.folder(self.project) / 'code-versions' / 'cache.json'
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text('{broken', encoding='utf-8')
        self.assertEqual(code_version.files(self.project), good)

    def test_files_over_one_megabyte_counts_by_size_and_time_and_is_not_opened(self):
        self.put('big.py', b'#' * (1024 * 1024 + 1))
        got, opened = self.fingerprint()
        self.assertIn('big.py', got)
        self.assertNotIn('big.py', opened)
        path = self.project / 'big.py'
        st = path.stat()
        os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 10**9))
        self.assertNotEqual(code_version.files(self.project)['big.py'], got['big.py'])

    def test_files_links_are_not_followed(self):
        outside = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, outside, True)
        (outside / 'secret_code.py').write_text('x = 1\n', encoding='utf-8')
        make_link(self, self.project / 'linked', outside)
        try:
            os.symlink(outside / 'secret_code.py', self.project / 'file_link.py')
        except OSError as e:
            self.skipTest(f'no file symlink rights here: {e}')
        self.put('app.py')
        self.assertEqual(list(code_version.files(self.project)), ['app.py'])

    def test_files_key_like_names_are_never_opened_or_listed(self):
        for k in KEYS:
            self.put(k, b'TOKEN=abc\n')
        self.put('app.py')
        got, opened = self.fingerprint()
        self.assertIn('app.py', opened)
        self.assertFalse({Path(k).name for k in KEYS} & set(opened))
        self.assertEqual(sorted(got), ['app.py'])

    def test_files_names_that_only_look_like_keys_are_read(self):
        for r in READ:
            self.put(r)
        got, opened = self.fingerprint()
        for r in READ:
            with self.subTest(name=r):
                self.assertIn(r, opened)
                self.assertIn(r, got)

    def test_files_over_the_file_cap_is_unknown_not_a_partial_list(self):
        self.assertEqual(code_version.MAX_FILES, 20000)
        for i in range(12):
            self.put(f'f{i:02d}.py')
        with mock.patch.object(code_version, 'MAX_FILES', 5):
            self.assertIsNone(code_version.files(self.project))
        with mock.patch.object(code_version, 'MAX_FILES', 20):
            self.assertEqual(len(code_version.files(self.project)), 12)

    def test_files_an_unreadable_code_file_makes_the_version_unknown(self):
        self.put('app.py')
        self.put('bad.py')
        with refuse('bad.py', OSError('locked')):
            self.assertIsNone(code_version.files(self.project))

    def test_files_a_file_that_vanished_while_listed_counts_as_deleted(self):
        self.put('app.py')
        self.put('gone.py')
        with refuse('gone.py', FileNotFoundError('gone')):
            got = code_version.files(self.project)
        self.assertEqual(list(got), ['app.py'])

    def test_files_the_walk_stops_at_max_files_plus_one_paths(self):
        for i in range(30):
            self.put(f'f{i:02d}.py')
        with mock.patch.object(code_version, 'MAX_FILES', 5):
            got, opened = self.fingerprint()
        self.assertIsNone(got)
        self.assertLessEqual(len(opened), 6)

    def test_files_empty_project_is_empty_dict(self):
        self.assertEqual(code_version.files(self.project), {})

    def test_files_keeps_working_when_git_is_missing_or_times_out(self):
        self.put('app.py')
        for exc in (FileNotFoundError('git'), OSError('no git')):
            with self.subTest(error=type(exc).__name__), mock.patch('subprocess.run', side_effect=exc):
                self.assertEqual(list(code_version.files(self.project)), ['app.py'])

    def test_files_a_non_utf8_name_is_kept_as_backslash_escaped_utf8(self):
        if not sys.platform.startswith('linux'):
            self.skipTest('only Linux lets a file name hold bytes that are not UTF-8')
        (self.project / os.fsdecode(b'bad\xff.py')).write_bytes(b'x = 1\n')
        got = code_version.files(self.project)
        self.assertEqual(list(got), ['bad\\udcff.py'])
        list(got)[0].encode('utf-8')

    def test_utf8_escape_keeps_a_non_utf8_name_as_backslash_escapes_on_every_system(self):
        name = b'bad\xff.py'.decode('utf-8', 'surrogateescape')
        self.assertEqual(code_version._utf8(name), 'bad\\udcff.py')
        self.assertEqual(code_version._utf8('h\u00e9.py'), 'h\u00e9.py')
        code_version._utf8(name).encode('utf-8')


if __name__ == '__main__':
    unittest.main()
