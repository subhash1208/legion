import io, json, tempfile, unittest, urllib.error
from pathlib import Path
from unittest import mock

from installer import update_check as uc

NOW = 1_000_000.0
DAY = uc.DAY
REPO_URL = 'https://raw.githubusercontent.com/subhash1208/legion/main/.claude-plugin/plugin.json'


class Fake:
    """Stands in for the network: returns `reply` or raises `error`, and records every URL asked for."""

    def __init__(self, reply='{"version": "0.2.0"}', error=None):
        self.reply, self.error, self.urls = reply, error, []

    def __call__(self, url):
        self.urls.append(url)
        if self.error is not None: raise self.error
        return self.reply


class UpdateCheck(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.plugin, self.home = Path(tmp.name) / 'plugin', Path(tmp.name) / 'legion'
        (self.plugin / '.claude-plugin').mkdir(parents=True)
        (self.plugin / 'installer' / 'data').mkdir(parents=True)
        self.home.mkdir()
        (self.home / 'app').mkdir()  # a full install: the installer's app folder makes `legion update` the command
        self.state_path = self.home / 'update-check.json'
        self.set_version('0.1.0')
        self.set_repo('subhash1208/legion')

    def set_version(self, version):
        (self.plugin / '.claude-plugin' / 'plugin.json').write_text(json.dumps({'name': 'legion', 'version': version}), encoding='utf-8')

    def set_repo(self, value):
        (self.plugin / 'installer' / 'data' / 'plugins.json').write_text(json.dumps({'legion_marketplace_source': value}), encoding='utf-8')

    def check(self, fake=None, now=NOW, env=None):
        return uc.check(self.plugin, self.home, {} if env is None else env, now=now, fetch=Fake() if fake is None else fake)

    def state(self):
        return json.loads(self.state_path.read_text(encoding='utf-8'))

    def test_check_newer_release_says_once_per_version(self):
        fake = Fake()
        lines = self.check(fake)
        self.assertEqual(len(lines), 1)
        self.assertIn('Legion 0.2.0 is out', lines[0])
        self.assertIn('you have 0.1.0', lines[0])
        self.assertIn('To update, run legion update in your own terminal.', lines[0])
        self.assertNotIn('claude plugin update', lines[0])
        self.assertEqual(fake.urls, [REPO_URL])
        self.assertEqual(self.check(fake, now=NOW + 60), [])  # same day: no fetch
        self.assertEqual(len(fake.urls), 1)
        self.assertEqual(self.check(fake, now=NOW + DAY), [])  # next day, same release: already said
        self.assertEqual(len(fake.urls), 2)

    def test_check_plugin_only_install_names_plugin_commands(self):
        (self.home / 'app').rmdir()
        lines = self.check(Fake())
        self.assertEqual(len(lines), 1)
        self.assertIn('To update, run claude plugin marketplace update legion, then claude plugin update legion@legion.', lines[0])
        self.assertNotIn('run legion update', lines[0])

    def test_check_python_pin_counts_as_full_install(self):
        (self.home / 'app').rmdir()
        (self.home / 'python').write_text('pin', encoding='utf-8')
        self.assertIn('To update, run legion update in your own terminal.', self.check(Fake())[0])

    def test_check_fetch_waits_a_full_day(self):
        fake = Fake()
        self.check(fake)
        self.check(fake, now=NOW + DAY - 1)
        self.assertEqual(len(fake.urls), 1)
        self.check(fake, now=NOW + DAY)
        self.assertEqual(len(fake.urls), 2)

    def test_check_next_release_says_again(self):
        self.check(Fake())
        lines = self.check(Fake('{"version": "0.3.0"}'), now=NOW + DAY)
        self.assertEqual(len(lines), 1)
        self.assertIn('Legion 0.3.0 is out', lines[0])

    def test_check_same_or_older_release_says_nothing(self):
        for reply in ('0.1.0', '0.0.9', '0.0.1'):
            self.state_path.unlink(missing_ok=True)
            self.assertEqual(self.check(Fake(json.dumps({'version': reply}))), [], reply)

    def test_check_compares_numbers_not_text(self):
        self.set_version('0.9.0')
        lines = self.check(Fake('{"version": "0.10.0"}'))
        self.assertIn('Legion 0.10.0 is out', lines[0])

    def test_check_fetch_error_is_quiet_and_waits_a_day(self):
        for error in (OSError('offline'), urllib.error.URLError('dns'), TimeoutError('slow'), ValueError('bad')):
            self.state_path.unlink(missing_ok=True)
            fake = Fake(error=error)
            self.assertEqual(self.check(fake), [], repr(error))
            self.assertEqual(self.state()['checked'], NOW)
            self.assertEqual(self.check(fake, now=NOW + 60), [], repr(error))
            self.assertEqual(fake.urls, [REPO_URL, REPO_URL.replace('/legion/', '/legion-solis/')], repr(error))

    def test_check_fetch_error_keeps_last_known_release(self):
        self.check(Fake())
        self.assertEqual(self.check(Fake(error=OSError('offline')), now=NOW + DAY), [])
        self.assertEqual(self.state(), {'checked': NOW + DAY, 'latest': '0.2.0', 'said': '0.2.0'})

    def test_check_off_var_skips_check_and_fetch(self):
        for var in uc.OFF_VARS:
            fake = Fake()
            self.assertEqual(self.check(fake, env={var: '1'}), [], var)
            self.assertEqual(fake.urls, [], var)
        self.assertFalse(self.state_path.exists())

    def test_check_empty_off_var_does_not_disable(self):
        for var in uc.OFF_VARS:
            self.state_path.unlink(missing_ok=True)
            fake = Fake()
            self.assertEqual(len(self.check(fake, env={var: ''})), 1, var)
            self.assertEqual(len(fake.urls), 1, var)

    def test_check_bad_repo_is_ignored_without_fetch(self):
        for repo in ('', 'legion', 'a/b/c', 'a b/c', 'a/b;c', '../legion', './x', 'a/..', 'subhash1208/', '/legion', None, 3, ['a/b']):
            self.set_repo(repo)
            self.state_path.unlink(missing_ok=True)
            fake = Fake()
            self.assertEqual(self.check(fake), [], repr(repo))
            self.assertEqual(fake.urls, [], repr(repo))

    def test_check_plain_repo_names_are_fetched(self):
        self.set_repo('my.org/legion-tools_2')
        fake = Fake()
        self.check(fake)
        self.assertEqual(fake.urls, [uc.URL.format(repo='my.org/legion-tools_2', ref='main')])

    def test_check_pinned_source_fetches_its_ref(self):
        self.set_repo('subhash1208/legion#dev')
        fake = Fake()
        self.check(fake)
        self.assertEqual(fake.urls, [uc.URL.format(repo='subhash1208/legion', ref='dev')])

    def test_check_pinned_source_with_bad_ref_is_ignored_without_fetch(self):
        for source in ('subhash1208/legion#a b', 'subhash1208/legion#a..b'):
            self.set_repo(source)
            fake = Fake()
            self.assertEqual(self.check(fake), [], source)
            self.assertEqual(fake.urls, [], source)

    def test_check_missing_or_broken_plugins_json_is_ignored(self):
        plugins = self.plugin / 'installer' / 'data' / 'plugins.json'
        for text in (None, '{bad', '[]', '{}'):
            if text is None: plugins.unlink(missing_ok=True)
            else: plugins.write_text(text, encoding='utf-8')
            fake = Fake()
            self.assertEqual(self.check(fake), [], repr(text))
            self.assertEqual(fake.urls, [], repr(text))

    def test_check_corrupt_state_counts_as_empty(self):
        for raw in ('{bad', '[1, 2]', '"text"', '{"checked": "yesterday"}', '{"checked": 1, "latest": 5}',
                    '{"checked": 1, "said": ["0.2.0"]}'):
            self.state_path.write_text(raw, encoding='utf-8')
            fake = Fake()
            lines = self.check(fake)
            self.assertEqual(len(fake.urls), 1, raw)
            self.assertIn('Legion 0.2.0 is out', lines[0], raw)

    def test_check_nan_checked_counts_as_empty(self):
        self.state_path.write_text('{"checked": NaN}', encoding='utf-8')
        fake = Fake()
        self.assertEqual(len(self.check(fake)), 1)
        self.assertEqual(len(fake.urls), 1)

    def test_check_bad_fetch_reply_is_quiet(self):
        for reply in ('not json', '', '[]', 'null', '{"name": "legion"}', '{"version": 2}', '{"version": null}'):
            self.state_path.unlink(missing_ok=True)
            self.assertEqual(self.check(Fake(reply)), [], reply)
            self.assertEqual(self.state()['checked'], NOW, reply)

    def test_check_unknown_plugin_version_is_quiet(self):
        for text in (None, '{"version": "abc"}'):
            if text is None: (self.plugin / '.claude-plugin' / 'plugin.json').unlink()
            else: (self.plugin / '.claude-plugin' / 'plugin.json').write_text(text, encoding='utf-8')
            self.state_path.unlink(missing_ok=True)
            self.assertEqual(self.check(Fake()), [], repr(text))

    def test_check_fresh_state_uses_stored_release_without_fetch(self):
        self.state_path.write_text(json.dumps({'checked': NOW - 60, 'latest': '0.2.0', 'said': None}), encoding='utf-8')
        fake = Fake()
        lines = self.check(fake)
        self.assertIn('Legion 0.2.0 is out', lines[0])
        self.assertEqual(fake.urls, [])

    def test_check_writes_state_after_announcing(self):
        self.check(Fake())
        self.assertEqual(self.state(), {'checked': NOW, 'latest': '0.2.0', 'said': '0.2.0'})

    def test_check_leaves_state_alone_when_unchanged(self):
        self.state_path.write_text(json.dumps({'checked': NOW, 'latest': '0.1.0', 'said': None}), encoding='utf-8')
        with mock.patch.object(uc, 'write_json_atomic') as write:
            self.assertEqual(self.check(Fake()), [])
        write.assert_not_called()

    def test_check_unwritable_home_still_announces(self):
        blocked = self.home / 'not-a-folder'
        blocked.write_text('x', encoding='utf-8')
        lines = uc.check(self.plugin, blocked, {}, now=NOW, fetch=Fake())
        self.assertIn('Legion 0.2.0 is out', lines[0])

    def test_check_unexpected_error_returns_nothing(self):
        self.assertEqual(uc.check(self.plugin, self.home, None, now=NOW, fetch=Fake()), [])

    def test_fetch_reads_at_most_64k_with_two_second_timeout(self):
        with mock.patch.object(uc.urllib.request, 'urlopen', return_value=io.BytesIO(b'x' * 70000)) as opener:
            text = uc._fetch('https://example.invalid/plugin.json')
        opener.assert_called_once_with('https://example.invalid/plugin.json', timeout=2)
        self.assertEqual(len(text), 65536)

    def test_fetch_non_utf8_raises(self):
        with mock.patch.object(uc.urllib.request, 'urlopen', return_value=io.BytesIO(b'\xff\xfe')):
            with self.assertRaises(UnicodeDecodeError):
                uc._fetch('https://example.invalid/plugin.json')


class SplitRef(unittest.TestCase):
    def test_split_ref_bare_repo_has_no_ref(self):
        self.assertEqual(uc.split_ref('o/r'), ('o/r', None))

    def test_split_ref_hash_or_at_names_the_ref(self):
        self.assertEqual(uc.split_ref('o/r#main'), ('o/r', 'main'))
        self.assertEqual(uc.split_ref('o/r@main'), ('o/r', 'main'))

    def test_split_ref_https_url_with_hash(self):
        self.assertEqual(uc.split_ref('https://github.com/o/r#main'), ('https://github.com/o/r', 'main'))

    def test_split_ref_ssh_url_is_not_split_on_at(self):
        ssh = 'git' + '@' + 'github.com:o/r.git'
        self.assertEqual(uc.split_ref(ssh), (ssh, None))

    def test_split_ref_windows_path_is_not_split(self):
        for path in (r'C:\dev\legion', r'D:\Work\app\legion@main'):
            self.assertEqual(uc.split_ref(path), (path, None), path)

    def test_split_ref_local_path_with_hash_is_not_split(self):
        self.assertEqual(uc.split_ref('D:/w/C#/legion'), ('D:/w/C#/legion', None))

    def test_split_ref_two_hashes_or_empty_ref_is_not_split(self):
        self.assertEqual(uc.split_ref('a#b#c'), ('a#b#c', None))
        self.assertEqual(uc.split_ref('o/r#'), ('o/r#', None))


class RefPattern(unittest.TestCase):
    def test_ref_accepts_branch_and_tag_names(self):
        for ref in ('main', 'develop', 'release/0.3', 'v1.2.3', 'feat_x-1'):
            self.assertIsNotNone(uc.REF.match(ref), ref)

    def test_ref_rejects_dotdot_spaces_and_leading_slash(self):
        for ref in ('a..b', '..', 'ma in', 'a b/c', '/main'):
            self.assertIsNone(uc.REF.match(ref), repr(ref))


if __name__ == '__main__':
    unittest.main()
