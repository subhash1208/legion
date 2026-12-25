"""The settings guard stays fast on long commands: a hook that runs too long lets the call through. In process."""
import tempfile, time, unittest

from test_update_ask import guard
from _hooklib import Ask, AskOnce
from _askbox import DONT, RUN_ONCE, ask_box


class Speed(unittest.TestCase):
    def test_long_commands_stay_fast(self):
        inputs = {'semicolons': 'a;' * 10000, 'continuations': 'a \\\n' * 7000, 'backtick continuations': 'a `\n' * 7000,
                  'substitutions': 'echo ' + '$(pwd) ' * 3000, 'nested substitutions': '$(' * 2000 + ')' * 2000,
                  'comments': '# legion update\n' * 1500, 'quotes': 'echo "a # b"; ' * 1500, 'pipes to sh': 'x | sh;' * 3000,
                  'mentions': 'echo legion update; ' * 1000, 'find exec': 'find . -exec legion x \\; ' * 800,
                  'words': 'a ' * 10000, 'odd quote': "it's " * 4000, 'functions': 'f () { :; }; ' * 1500}
        with tempfile.TemporaryDirectory() as cwd:
            for name, command in inputs.items():
                with self.subTest(name):
                    self.timed(command, cwd)

    def test_nested_shells_stay_fast_and_still_block_what_follows(self):
        with tempfile.TemporaryDirectory() as cwd:
            for shell in ('ksh -c ', 'bash -c ', 'cmd /c '):
                nested = shell * 300 + 'echo legion #x'
                with self.subTest(shell):
                    self.timed(nested, cwd)
                    reason = self.timed(nested + '\ncp x ~/.legion/python', cwd)
                    self.assertTrue(reason)
                    self.assertNotIsInstance(reason, Ask)

    def many_cds(self, cds, words):
        return ''.join(f'cd d{i}; ' for i in range(cds)) + 'touch ' + ' '.join(f'a{i}/legion' for i in range(words))

    def test_many_folders_and_names_stay_fast_and_still_block_what_follows(self):
        with tempfile.TemporaryDirectory() as cwd:
            for cds, words in ((20, 250), (20, 2800), (1, 2800)):
                command = self.many_cds(cds, words)
                with self.subTest(cds=cds, words=words):
                    alone = self.timed(command, cwd)
                    if words > 250:
                        self.assertIsInstance(alone, AskOnce)
                        record = {'id': 'ab12', 'reason': alone, 'tool': 'Bash', 'target': command, 'once': True}
                        options = ask_box(record)['questions'][0]['options']
                        self.assertEqual([o['label'] for o in options], [RUN_ONCE, DONT])
                    reason = self.timed(command + '; echo x > ~/.legion/python', cwd)
                    self.assertTrue(reason)
                    self.assertNotIsInstance(reason, Ask)

    def test_a_few_cds_and_paths_ending_in_legion_are_silent(self):
        with tempfile.TemporaryDirectory() as cwd:
            command = 'cd src && cd app; cd ../lib; touch docs/legion a/b/legion.cmd; cp vendor/solis ./x/legion'
            self.assertIsNone(self.timed(command, cwd))

    def timed(self, command, cwd):
        took = 99
        for _ in range(3):  # best of 3, as in test_approvals
            start = time.perf_counter()
            reason = guard.check('Bash', {'command': command}, {'cwd': cwd})
            took = min(took, time.perf_counter() - start)
            if took < 5: break
        self.assertLess(took, 5.0)
        return reason


if __name__ == '__main__':
    unittest.main()
