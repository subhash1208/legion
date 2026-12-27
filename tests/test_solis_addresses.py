"""Solis's own addresses are one source; the version check asks the address the code lives at, once."""
import io, itertools, tempfile, unittest
from pathlib import Path
from unittest import mock

from installer import plugins, update_check as uc

OLD, NEW, _ = uc.OWN_REPOS
ROOT = Path(__file__).resolve().parents[1]


def spellings(repo):
    owner, name = repo.split('/')
    return (repo, repo.upper(), f'{owner.title()}/{name.title()}', repo + '.git', repo + '/', repo + '#main', repo + '@main',
            f'https://github.com/{repo}', f'HTTPS://GitHub.com/{repo}.git', f'https://github.com/{repo}.git#main', f' {repo} ',
            repo.replace('/', '\\'))


class SameSource(unittest.TestCase):
    def test_own_repos_are_exactly_these_three(self):
        self.assertEqual(uc.OWN_REPOS, ('subhash1208/legion', 'subhash1208/legion-solis', 'subhash1208/legion-marketplace'))

    def test_own_addresses_match_in_every_accepted_spelling_both_ways(self):
        for one, two in itertools.permutations(uc.OWN_REPOS, 2):
            for a in spellings(one):
                for b in spellings(two):
                    with self.subTest(a=a, b=b):
                        self.assertTrue(plugins.same_source(a, b))

    def test_no_other_address_passes(self):
        others = ['someone/legion', 'someone/legion-solis', 'subhash1208x/legion-solis', 'subhash1208/solis',
                  'subhash1208/legion-solis-x', 'subhash1208/legion-soli', 'subhash1208/legion-x', 'subhash1208/legion-solis/x',
                  'subhash1208/legion/x', 'x/subhash1208/legion-solis', 'https://gitlab.com/subhash1208/legion-solis',
                  'https://github.com.evil.example/subhash1208/legion-solis', 'https://evil.example/github.com/subhash1208/legion',
                  'http://github.com/subhash1208/legion-solis', 'C:/src/legion-solis', 'C:/src/subhash1208/legion-solis',
                  '/home/me/subhash1208/legion-solis', './subhash1208/legion-solis', 'legion-solis', 'someone/legion-marketplace',
                  'subhash1208/legion-marketplace-x', 'subhash1208/marketplace', 'legion-marketplace', '']
        for other in others:
            for own in (*uc.OWN_REPOS, OLD + '#main'):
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

    def test_failure_or_bad_reply_gives_nothing_after_one_try(self):
        for repo in (OLD, NEW, 'someone/legion'):
            for bad in (OSError('404'), ValueError('x'), 'not json', '{}', '[]', 'null'):
                with self.subTest(repo=repo, bad=bad):
                    self.urls.clear()
                    self.assertIsNone(self.latest([bad, '{"version": "9.9.9"}'], repo=repo, ref='dev'))
                    self.assertEqual(self.urls, [self.url(repo, 'dev')])

    def test_check_through_the_real_fetch_asks_the_code_address_within_the_time_limit_and_prints_nothing(self):
        def opener(url, timeout):
            self.urls.append(url)
            self.assertEqual(timeout, uc.TIMEOUT)
            return io.BytesIO(b'{"version": "9.0.0"}')
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(uc.urllib.request, 'urlopen', opener), \
                mock.patch('sys.stdout', new_callable=io.StringIO) as out, mock.patch('sys.stderr', new_callable=io.StringIO) as err:
            lines = uc.check(ROOT, Path(tmp), {}, now=1_000_000.0)
        self.assertIn('Solis 9.0.0 is out', lines[0])
        self.assertIn('claude plugin update solis@legion', lines[0])
        self.assertEqual((out.getvalue(), err.getvalue()), ('', ''))
        self.assertEqual(self.urls, [self.url(NEW)])


if __name__ == '__main__':
    unittest.main()
