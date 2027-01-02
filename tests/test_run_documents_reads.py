"""Each run command reads the code at most as often as its rule allows: start once, done at most once, the rest never."""
import unittest
from unittest import mock

from engine import code_version
from documents_support import Project, REQ


class Reads(Project):
    def counted(self, *argv):
        """Runs one command and returns how many times it read the code."""
        with mock.patch.object(code_version, 'files', wraps=code_version.files) as calls:
            code, out, err = self.cli(*argv)
        self.assertEqual(code, 0, out + err)
        return calls.call_count

    def test_start_reads_the_code_once(self):
        self.put('app.py')
        self.doc(REQ)
        self.assertEqual(self.counted('start', '--work-type', 'bugfix', '--request', 'fix', '--without-setup'), 1)

    def test_next_and_next_json_never_read_the_code(self):
        self.put('app.py')
        self.doc(REQ)
        self.start()
        self.assertEqual(self.counted('next'), 0)
        self.assertEqual(self.counted('next', '--json'), 0)

    def test_wait_continue_and_pause_never_read_the_code(self):
        self.put('app.py')
        self.start()
        self.reach('requirements-analysis')
        self.assertEqual(self.counted('wait', 'Which page?'), 0)
        self.assertEqual(self.counted('continue'), 0)
        self.assertEqual(self.counted('pause', '--reason', 'break'), 0)

    def test_skip_and_reopen_never_read_the_code(self):
        self.put('app.py')
        self.start()
        self.reach('reverse-engineering')
        self.assertEqual(self.counted('skip', 'reverse-engineering', '--reason', 'no legacy code'), 0)
        self.reach('requirements-analysis')
        self.write_requirements()
        self.assertEqual(self.cli('done', 'requirements-analysis')[0], 0)
        self.assertEqual(self.counted('reopen', 'requirements-analysis', '--reason', 'missing case'), 0)

    def test_done_including_the_last_stage_never_reads_the_code(self):
        self.put('app.py')
        self.start()
        self.reach('requirements-analysis')
        self.write_requirements()
        self.assertEqual(self.counted('done', 'requirements-analysis'), 0)
        self.reach('code-generation')
        self.complete('code-generation')
        self.edit_stages(lambda s: s.update(status='done') if s['slug'] in self.after('code-generation') else None)
        self.assertEqual(self.counted('done', 'code-generation'), 0)

    def after(self, slug):
        names = [s['slug'] for s in self.run_state()['stages']]
        return names[names.index(slug) + 1:]


if __name__ == '__main__':
    unittest.main()
