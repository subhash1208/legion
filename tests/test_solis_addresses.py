"""G2 and G3: Legion's two addresses are one source; the version check tries the new one only after the old one fails."""
import io, json, tempfile, unittest
from pathlib import Path
from unittest import mock

from installer import plugins, update_check as uc

OLD, NEW = uc.OWN_REPOS
ROOT = Path(__file__).resolve().parents[1]


def spellings(repo):
    owner, name = repo.split('/')
    return (repo, repo.upper(), f'{owner.title()}/{name.title()}', repo + '.git', repo + '/', repo + '#main', repo + '@main',
            f'https://github.com/{repo}', f'HTTPS://GitHub.com/{repo}.git', f'https://github.com/{repo}.git#main', f' {repo} ',
            repo.replace('/', '\\'))


class SameSource(unittest.TestCase):
    def test_own_repos_are_exactly_these_two(self):
        self.assertEqual(uc.OWN_REPOS, ('subhash1208/legion', 'subhash1208/legion-solis'))

    def test_both_addresses_match_in_every_accepted_spelling_both_ways(self):
        for a in spellings(OLD):
            for b in spellings(NEW):
                with self.subTest(a=a, b=b):
                    self.assertTrue(plugins.same_source(a, b))
                    self.assertTrue(plugins.same_source(b, a))

    def test_no_other_address_passes(self):
        others = ['someone/legion', 'someone/legion-solis', 'subhash1208x/legion-solis', 'subhash1208/solis',
                  'subhash1208/legion-solis-x', 'subhash1208/legion-soli', 'subhash1208/legion-x', 'subhash1208/legion-solis/x',
                  'subhash1208/legion/x', 'x/subhash1208/legion-solis', 'https://gitlab.com/subhash1208/legion-solis',
                  'https://github.com.evil.example/subhash1208/legion-solis', 'https://evil.example/github.com/subhash1208/legion',
                  'http://github.com/subhash1208/legion-solis', 'C:/src/legion-solis', 'C:/src/subhash1208/legion-solis',
                  '/home/me/subhash1208/legion-solis', './subhash1208/legion-solis', 'legion-solis', '']
        for other in others:
            for own in (OLD, NEW, OLD + '#main'):
                with self.subTest(other=other, own=own):
                    self.assertFalse(plugins.same_source(other, own))

    def test_unrelated_sources_still_compare_as_before(self):
        self.assertTrue(plugins.same_source('o/r.git', 'https://github.com/O/R'))
        self.assertFalse(plugins.same_source('o/r', 'o/r-solis'))


class LatestVersion(unittest.TestCase):
    def setUp(self):
        self.urls = []

    def url(self, repo, ref='main'):
        return uc.URL.format(repo=repo, ref=ref)

    def latest(self, replies, repo=OLD, ref='main'):
        def fetch(url):
            self.urls.append(url)
            reply = replies[len(self.urls) - 1]
            if isinstance(reply, Exception): raise reply
            return reply
        return uc._latest(repo, ref, fetch)

    def test_good_first_answer_is_one_request(self):
        self.assertEqual(self.latest(['{"version": "1.0.0"}']), '1.0.0')
        self.assertEqual(self.urls, [self.url(OLD)])

    def test_failure_or_bad_reply_tries_the_new_address_once_with_the_same_ref(self):
        for bad in (OSError('404'), ValueError('x'), 'not json', '{}', '[]', 'null'):
            with self.subTest(bad=bad):
                self.urls.clear()
                self.assertEqual(self.latest([bad, '{"version": "1.0.0"}'], ref='dev'), '1.0.0')
                self.assertEqual(self.urls, [self.url(OLD, 'dev'), self.url(NEW, 'dev')])

    def test_two_failures_give_nothing_after_exactly_two_tries(self):
        self.assertIsNone(self.latest([OSError('a'), OSError('b'), '{"version": "9.9.9"}']))
        self.assertEqual(len(self.urls), 2)

    def test_other_sources_are_tried_once_at_their_own_address(self):
        for repo in ('someone/legion', 'subhash1208/legion-solis', 'subhash1208/legion-x'):
            with self.subTest(repo=repo):
                self.urls.clear()
                self.assertIsNone(self.latest([OSError('x')], repo=repo))
                self.assertEqual(self.urls, [self.url(repo)])

    def timed(self, first_takes):
        clock, timeouts = [100.0], []

        def fetch(url, timeout):
            timeouts.append(timeout)
            clock[0] += first_takes
            raise OSError('slow')
        with mock.patch.object(uc.time, 'monotonic', lambda: clock[0]), mock.patch.object(uc, '_fetch', fetch):
            self.assertIsNone(uc._latest(OLD, 'main', None))
        return timeouts

    def test_second_try_gets_only_the_time_that_is_left(self):
        first, second = self.timed(0.5)
        self.assertEqual((first, second), (uc.TIMEOUT, uc.TIMEOUT - 0.5))

    def test_used_up_budget_means_no_second_try(self):
        for took in (uc.TIMEOUT, uc.TIMEOUT + 3):
            with self.subTest(took=took):
                self.assertEqual(self.timed(took), [uc.TIMEOUT])

    def test_check_through_the_real_fetch_announces_from_the_new_address_and_prints_nothing(self):
        def opener(url, timeout):
            self.urls.append(url)
            if url == self.url(OLD): raise OSError('404')
            return io.BytesIO(b'{"version": "9.0.0"}')
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(uc.urllib.request, 'urlopen', opener), \
                mock.patch('sys.stdout', new_callable=io.StringIO) as out, mock.patch('sys.stderr', new_callable=io.StringIO) as err:
            lines = uc.check(ROOT, Path(tmp), {}, now=1_000_000.0)
        self.assertIn('Legion 9.0.0 is out', lines[0])
        self.assertNotIn('solis', lines[0])
        self.assertEqual((out.getvalue(), err.getvalue()), ('', ''))
        self.assertEqual(self.urls, [self.url(OLD), self.url(NEW)])


class NameNotShownYet(unittest.TestCase):
    """Nothing a user reads today names the new product: only the code that needs solis to exist may."""

    def test_only_these_code_files_name_it(self):
        allowed = {'hooks/_hooklib.py', 'installer/legion_cli.py', 'installer/update_check.py'}
        found = set()
        for path in ROOT.rglob('*'):
            parts = path.relative_to(ROOT).parts
            if not path.is_file() or parts[0] in ('tests', 'mutants', 'node_modules') or '__pycache__' in parts or \
                    any(p.startswith('.') and p not in ('.claude-plugin', '.github') for p in parts[:-1]):
                continue
            if b'solis' in path.read_bytes().lower():
                found.add('/'.join(parts))
        self.assertEqual(found, allowed)


if __name__ == '__main__':
    unittest.main()
