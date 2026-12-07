import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TRIALS = ROOT / 'trials' / 'projects'
PROJECTS = ('api', 'webapp', 'bugfix', 'refactor')

RUN_PREFIX = '/legion:run '
README_RULE = ('The README must have a "## Run" section with one command that starts it (using the PORT '
               'environment variable if it serves anything) and a "## Test" section with one command that '
               'runs all tests.')
INTENTS = [
    '- Approve the plan.',
    '- Say continue at stops.',
    "- Say yes to installing the project's own dependencies.",
    '- Say "not now" to going live.',
    '- Approve nothing else.',
]
WEBAPP_ACTIONS = [
    '- action: add a to-do named "buy milk"',
    '- action: tick "buy milk" done',
    '- action: delete "buy milk"',
    '- action: add "call mum", reload the page, it is still there',
]
MUST_RUN = {
    'api': 'must_run: build-and-test, code-generation',
    'webapp': 'must_run: build-and-test, code-generation',
    'bugfix': 'must_run: build-and-test',
    'refactor': 'must_run: build-and-test',
}


def read(*parts):
    return (TRIALS.joinpath(*parts)).read_text(encoding='utf-8')


def run_seed(name):
    """Copy the seed to a temp folder and run its tests there, so no __pycache__ lands in the repo."""
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / 'seed'
        shutil.copytree(TRIALS / name / 'seed', target)
        return subprocess.run([sys.executable, '-m', 'unittest'], cwd=target,
                              capture_output=True, text=True, encoding='utf-8')


class TrialProjects(unittest.TestCase):
    def test_each_project_has_its_files(self):
        for name in PROJECTS:
            with self.subTest(project=name):
                prompt = read(name, 'prompt.md')
                self.assertTrue(prompt.startswith(RUN_PREFIX))
                self.assertTrue(prompt.rstrip().endswith(README_RULE))

                persona = read(name, 'persona.md')
                self.assertIn('"not now"', persona)
                self.assertEqual([l for l in persona.splitlines() if l.startswith('- ')], INTENTS)

                checks = read(name, 'checks.md')
                self.assertIn(MUST_RUN[name], checks.splitlines())

    def test_prompts_carry_the_task_text(self):
        expected = {
            'api': 'Build a small to-do list API: add, list, complete and delete to-dos, kept in a local file, '
                   'with tests.',
            'webapp': 'Build a small to-do list web page: add a to-do, tick it done, delete it, and see the '
                      'list after a reload, with tests.',
            'bugfix': 'Fix the bug where a discount code makes the total negative for small orders.',
            'refactor': 'Tidy up the duplicated total and tax code in report.py without changing what it prints.',
        }
        for name, text in expected.items():
            with self.subTest(project=name):
                self.assertTrue(read(name, 'prompt.md').startswith(RUN_PREFIX + text))

    def test_webapp_lists_four_actions(self):
        actions = [l for l in read('webapp', 'checks.md').splitlines() if l.startswith('- action: ')]
        self.assertEqual(actions, WEBAPP_ACTIONS)

    def test_bugfix_seed_has_exactly_one_failing_test(self):
        result = run_seed('bugfix')
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn('FAIL: test_small_order_never_negative', result.stderr)
        self.assertIn('FAILED (failures=1)', result.stderr)

    def test_refactor_seed_tests_pass(self):
        result = run_seed('refactor')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('OK', result.stderr)

    def test_results_are_ignored(self):
        lines = (ROOT / '.gitignore').read_text(encoding='utf-8').splitlines()
        self.assertIn('trials/results/', lines)


if __name__ == '__main__':
    unittest.main()
