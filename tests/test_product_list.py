"""The product list for its own repository names the same plugins as this one; --check builds it from Solis's released files."""
import contextlib, copy, http.client, io, json, os, subprocess, sys, tempfile, unittest, urllib.error
from pathlib import Path
from unittest import mock

from tools.product_list import check, fetch, product_list

ROOT = Path(__file__).resolve().parents[1]
OWN = json.loads((ROOT / '.claude-plugin' / 'marketplace.json').read_text(encoding='utf-8'))
SOLIS = 'subhash1208/legion-solis'
PUBLIC = 'subhash1208/legion-marketplace'
RENAMES = {'legion': 'solis', 'legion-full': 'solis-full'}
PSTACK = {'source': 'git-subdir', 'url': 'https://github.com/michael-denyer/pstack-claude.git', 'path': 'plugins/pstack', 'sha': 'a' * 40}
MANIFEST = '.claude-plugin/plugin.json'
LIST = '.claude-plugin/marketplace.json'
INSTALLER = 'installer/data/plugins.json'
PASS = 'The public list and Solis both say 0.9.2.\n'


def read_version(folder):
    """The version in a plugin's own manifest, read straight from the file."""
    return json.loads((ROOT / folder / MANIFEST).read_text(encoding='utf-8'))['version']


def put(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding='utf-8')


def http_error(code, reason):
    return urllib.error.HTTPError(f'https://api.github.com/{code}', code, reason, None, io.BytesIO(b''))


def snapshot(root):
    return {p: p.read_bytes() for p in root.rglob('*') if p.is_file()}


def market(pstack_sha='a' * 40):
    """The marketplace file as this repository and Solis's released main keep it, source addresses unwritten."""
    return {'name': 'legion', 'description': 'd', 'renames': dict(RENAMES), 'plugins': [
        {'name': 'solis', 'description': 's', 'source': './'},
        {'name': 'solis-full', 'description': 'f', 'source': './bundles/solis-full'},
        {'name': 'pstack', 'description': 'p', 'source': {**PSTACK, 'sha': pstack_sha}}]}


def published():
    """The public list as GitHub would serve it, with each Solis entry at 0.9.2."""
    return {'name': 'legion', 'description': 'd', 'renames': dict(RENAMES), 'plugins': [
        {'name': 'solis', 'description': 's', 'version': '0.9.2', 'source': {'source': 'github', 'repo': SOLIS, 'ref': 'main'}},
        {'name': 'solis-full', 'description': 'f', 'version': '0.9.2',
         'source': {'source': 'git-subdir', 'url': f'https://github.com/{SOLIS}.git', 'path': 'bundles/solis-full', 'ref': 'main'}},
        {'name': 'pstack', 'description': 'p', 'source': dict(PSTACK)}]}


class Truncated:
    """A GitHub reply cut short while it was read."""
    def __enter__(self): return self
    def __exit__(self, *exc): return False
    def read(self): raise http.client.IncompleteRead(b'{"plugins"')


class ProductList(unittest.TestCase):
    def test_same_marketplace_and_plugins_only_the_local_sources_differ(self):
        made = product_list()
        self.assertEqual({k: v for k, v in made.items() if k != 'plugins'}, {k: v for k, v in OWN.items() if k != 'plugins'})
        self.assertEqual(len(made['plugins']), len(OWN['plugins']))
        for m, o in zip(made['plugins'], OWN['plugins']):
            with self.subTest(plugin=o['name']):
                if isinstance(o['source'], str):
                    self.assertEqual(m.pop('version', None), read_version(o['source'][2:]))
                    self.assertIsInstance(m.pop('source'), dict)
                    o = {k: v for k, v in o.items() if k != 'source'}
                else:
                    self.assertNotIn('version', m)
                self.assertEqual(m, o)

    def test_own_marketplace_has_no_versions(self):
        self.assertEqual([p['name'] for p in OWN['plugins'] if 'version' in p], [])

    def test_plugins_that_live_here_get_the_code_address(self):
        sources = {p['name']: p['source'] for p in product_list()['plugins']}
        self.assertEqual(sources['solis'], {'source': 'github', 'repo': 'subhash1208/legion-solis', 'ref': 'main'})
        self.assertEqual(sources['solis-full'], {'source': 'git-subdir', 'url': 'https://github.com/subhash1208/legion-solis.git',
                                                 'path': 'bundles/solis-full', 'ref': 'main'})
        self.assertTrue((ROOT / 'bundles' / 'solis-full' / '.claude-plugin' / 'plugin.json').is_file())
        self.assertFalse([n for n, s in sources.items() if isinstance(s, str)])

    def test_written_list_has_no_old_plugin_names_and_keeps_the_renames_map(self):
        made = product_list()
        self.assertFalse({'legion', 'legion-full'} & {p['name'] for p in made['plugins']})
        self.assertEqual(made['renames'], RENAMES)
        self.assertEqual(made['renames'], OWN['renames'])

    def test_renames_target_listed_plugins_and_old_names_are_gone(self):
        names = {p['name'] for p in OWN['plugins']}
        renames = OWN['renames']
        self.assertIn('legion', renames)
        self.assertIn('legion-full', renames)
        self.assertTrue(set(renames.values()) <= names)
        self.assertFalse(set(renames) & names)

    def test_command_writes_the_list_as_plain_utf8(self):
        with tempfile.TemporaryDirectory() as tmp:
            made = Path(tmp) / 'marketplace.json'
            subprocess.run([sys.executable, str(ROOT / 'tools' / 'product_list.py'), str(made)], capture_output=True, check=True)
            self.assertEqual(json.loads(made.read_bytes().decode('utf-8')), product_list())
            self.assertNotIn(b'\r', made.read_bytes())


class Usage(unittest.TestCase):
    def test_bad_arguments_exit_2_print_usage_and_write_no_file(self):
        for args in ([], ['--bogus'], ['-x'], ['--check', 'extra'], ['out.json', 'extra']):
            with self.subTest(args=args), tempfile.TemporaryDirectory() as tmp:
                r = subprocess.run([sys.executable, str(ROOT / 'tools' / 'product_list.py'), *args], cwd=tmp, capture_output=True)
                self.assertEqual((r.returncode, r.stdout[:6]), (2, b'usage:'))
                self.assertEqual(os.listdir(tmp), [])


class Check(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        put(self.root / INSTALLER, {'solis_source': f'{SOLIS}#main', 'legion_marketplace_source': f'{PUBLIC}#main'})
        put(self.root / LIST, market())
        put(self.root / MANIFEST, {'name': 'solis', 'version': '0.9.2'})
        self.public = published()
        self.github = {(PUBLIC, LIST, 'main'): self.public, (SOLIS, LIST, 'main'): market(),
                       (SOLIS, INSTALLER, 'main'): {'solis_source': f'{SOLIS}#main'},
                       (SOLIS, MANIFEST, 'main'): {'name': 'solis', 'version': '0.9.2'},
                       (SOLIS, f'bundles/solis-full/{MANIFEST}', 'main'): {'version': '0.9.2'}}

    def entry(self, name):
        return next(p for p in self.public['plugins'] if p['name'] == name)

    def changes(self):
        """Each way the public list can differ from the release, with the names --check must report."""
        return {
            'community version': (lambda: self.entry('pstack').__setitem__('version', '1.2.3'), 'pstack'),
            'moved pin': (lambda: self.entry('pstack')['source'].__setitem__('sha', 'b' * 40), 'pstack'),
            'missing plugin': (lambda: self.public.__setitem__('plugins', self.public['plugins'][:2]), 'pstack'),
            'extra plugin': (lambda: self.public['plugins'].append({'name': 'ponytail', 'source': {'source': 'github', 'repo': 'x/y', 'sha': 'c' * 40}}), 'ponytail'),
            'renames': (lambda: self.public.__setitem__('renames', {'legion': 'solis'}), 'renames'),
            'renames and pin': (lambda: (self.public.__setitem__('renames', {'legion': 'solis'}), self.entry('pstack')['source'].__setitem__('sha', 'b' * 40)), 'renames, pstack'),
            'nameless': (lambda: self.public['plugins'].append({'description': 'x', 'version': '0.9.1'}), 'an entry without a name'),
            'duplicate community': (lambda: self.public['plugins'].append(dict(self.entry('pstack'))), 'pstack'),
            'duplicate solis': (lambda: self.public['plugins'].append(dict(self.entry('solis'))), 'solis'),
            'null key': (lambda: self.public.__setitem__('note', None), 'note'),
            'plugin order': (lambda: self.public['plugins'].reverse(), 'the order of its plugins'),
            'list name': (lambda: self.public['plugins'].append({'name': ['x']}), None),
        }

    def fake_fetch(self, repo, path, ref):
        if (repo, path, ref) not in self.github:
            error = http_error(404, 'Not Found')
            self.addCleanup(error.close)
            raise error
        return copy.deepcopy(self.github[(repo, path, ref)])  # product_list edits what it reads

    def replying(self, key, value):
        return lambda repo, path, ref: value if (repo, path, ref) == key else self.fake_fetch(repo, path, ref)

    def run_check(self, fetch_fn=None):
        out = io.StringIO()
        with mock.patch('tools.product_list.fetch', fetch_fn or self.fake_fetch), mock.patch('tools.product_list.ROOT', self.root), \
                contextlib.redirect_stdout(out):
            code = check()
        return code, out.getvalue()

    def whats(self, out):
        return [line for line in out.splitlines() if line.startswith('WHAT:')]

    def assertWhatWhyFix(self, out):
        for block in [b for b in out.split('\n\n') if b]:
            self.assertRegex(block, r'^WHAT: .+\nWHY:  .+\nFIX:  .+\n?$')

    def assertPlainFailure(self, fetch_fn):
        code, out = self.run_check(fetch_fn)
        self.assertEqual(code, 1)
        self.assertRegex(out, r'^Could not compare the lists: .+\. Check the network and this checkout, or wait if GitHub says rate limit, then run the check again\.\n$')

    def test_check_matching_list_and_release_passes_in_one_line_and_writes_nothing(self):
        before = snapshot(self.root)
        self.assertEqual(self.run_check(), (0, PASS))
        self.assertEqual(snapshot(self.root), before)

    def test_check_pass_line_names_the_main_plugin_not_the_bundle(self):
        self.entry('solis-full')['version'] = '0.9.1'
        self.github[(SOLIS, f'bundles/solis-full/{MANIFEST}', 'main')] = {'version': '0.9.1'}
        self.assertEqual(self.run_check(), (0, PASS))

    def test_check_checkout_only_version_does_not_affect_check(self):
        put(self.root / MANIFEST, {'name': 'solis', 'version': '0.9.3'})
        self.assertEqual(self.run_check(), (0, PASS))

    def test_check_pin_only_in_checkout_and_list_fails_against_the_release(self):
        put(self.root / LIST, market('b' * 40))
        self.entry('pstack')['source']['sha'] = 'b' * 40
        code, out = self.run_check()
        self.assertEqual((code, self.whats(out)), (1, ['WHAT: the public list differs from released Solis in pstack.']))

    def test_check_listed_solis_version_older_than_release_fails_with_one_what(self):
        self.entry('solis')['version'] = '0.9.1'
        code, out = self.run_check()
        self.assertEqual((code, self.whats(out)), (1, ["WHAT: the public list says 0.9.1 for solis, but Solis's released plugin.json says 0.9.2."]))
        self.assertWhatWhyFix(out)

    def test_check_listed_version_missing_and_bundle_stale_each_name_their_plugin(self):
        for key, change, what in (('solis', lambda e: e.pop('version'), 'says no version for solis'),
                                  ('solis-full', lambda e: e.__setitem__('version', '0.9.1'), 'says 0.9.1 for solis-full')):
            with self.subTest(plugin=key):
                self.setUp()
                change(self.entry(key))
                code, out = self.run_check()
                self.assertEqual((code, self.whats(out)), (1, [f"WHAT: the public list {what}, but Solis's released plugin.json says 0.9.2."]))

    def test_check_each_difference_is_named_once_on_its_own_line(self):
        for label, (change, names) in self.changes().items():
            if names is None: continue
            with self.subTest(change=label):
                self.setUp()
                change()
                self.assertEqual(self.run_check(), (1, f'WHAT: the public list differs from released Solis in {names}.\n'
                                                       'WHY:  users install what the public list names, so a new plugin or a moved pin must go there too.\n'
                                                       f'FIX:  {self.fix()}\n\n'))

    def fix(self):
        return ('on an up-to-date main, run python tools/product_list.py ../legion-marketplace/.claude-plugin/marketplace.json, '
                f'look at the difference, and open a pull request on {PUBLIC}.')

    def test_check_extra_public_entry_at_missing_solis_folder_is_named_and_not_fetched(self):
        self.public['plugins'].append({'name': 'solis-old', 'description': 'o', 'version': '0.9.2',
                                       'source': {'source': 'git-subdir', 'url': f'https://github.com/{SOLIS}.git', 'path': 'bundles/old', 'ref': 'main'}})
        fetch_fn = mock.Mock(side_effect=self.fake_fetch)
        code, out = self.run_check(fetch_fn)
        self.assertEqual((code, self.whats(out)), (1, ['WHAT: the public list differs from released Solis in solis-old.']))
        self.assertNotIn(f'bundles/old/{MANIFEST}', [c.args[1] for c in fetch_fn.call_args_list])

    def test_check_unequal_lists_never_exit_zero_or_print_nothing(self):
        for label, (change, _) in self.changes().items():
            with self.subTest(change=label):
                self.setUp()
                change()
                code, out = self.run_check()
                self.assertEqual(code, 1)
                self.assertTrue(out.strip())

    def test_check_released_plugin_json_without_version_fails_with_one_plain_line(self):
        for bad in ({'name': 'solis'}, {'name': 'solis', 'version': ''}):
            with self.subTest(bad=bad):
                self.assertPlainFailure(self.replying((SOLIS, MANIFEST, 'main'), bad))

    def test_check_released_files_of_wrong_shape_fail_with_one_plain_line(self):
        cases = [((SOLIS, LIST, 'main'), value) for value in ([], None, {'name': 'legion'})]
        cases += [((SOLIS, MANIFEST, 'main'), value) for value in ([], None)]
        for key, value in cases:
            with self.subTest(path=key[1], value=value):
                self.assertPlainFailure(self.replying(key, value))

    def test_check_public_list_of_wrong_shape_names_the_shape(self):
        cases = [[], {'name': 'legion', 'plugins': ['pstack']}, {'name': 'legion', 'plugins': [{'name': n} for n in (['x'], {'a': 1}, 5)]}]
        for value in cases:
            with self.subTest(value=value):
                code, out = self.run_check(self.replying((PUBLIC, LIST, 'main'), value))
                self.assertEqual(code, 1)
                self.assertIn('the public list does not have the expected shape', out)

    def test_check_incomplete_read_from_github_fails_with_one_plain_line(self):
        with mock.patch('urllib.request.urlopen', return_value=Truncated()):
            self.assertPlainFailure(fetch)

    def test_check_damaged_local_installer_list_fails_with_one_plain_line(self):
        for text in ('{not json', json.dumps({'legion_marketplace_source': f'{PUBLIC}#main'})):
            with self.subTest(text=text):
                (self.root / INSTALLER).write_text(text, encoding='utf-8')
                self.assertPlainFailure(self.fake_fetch)

    def test_check_network_http_and_json_failures_fail_with_one_plain_line(self):
        for error in (urllib.error.URLError('timed out'), http_error(403, 'rate limit'), TimeoutError('timed out')):
            with self.subTest(error=type(error).__name__):
                if hasattr(error, 'close'): self.addCleanup(error.close)
                self.assertPlainFailure(mock.Mock(side_effect=error))
        with mock.patch('urllib.request.urlopen', return_value=io.BytesIO(b'{not json')):
            self.assertPlainFailure(fetch)


class Fetch(unittest.TestCase):
    def test_fetch_asks_github_for_raw_contents_at_ref_with_timeout(self):
        with mock.patch('urllib.request.urlopen', return_value=io.BytesIO(b'{"version": "0.9.2"}')) as opened:
            data = fetch(SOLIS, f'bundles/solis-full/{MANIFEST}', 'main')
        request, = opened.call_args.args
        self.assertEqual(request.full_url, f'https://api.github.com/repos/{SOLIS}/contents/bundles/solis-full/{MANIFEST}?ref=main')
        self.assertEqual(request.get_header('Accept'), 'application/vnd.github.raw')
        self.assertEqual(opened.call_args.kwargs, {'timeout': 20})
        self.assertEqual(data, {'version': '0.9.2'})


if __name__ == '__main__':
    unittest.main()
