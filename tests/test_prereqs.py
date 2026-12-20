"""Prerequisite check: versions, find_python / find_node and platform detection. Fake programs only."""
from __future__ import annotations
import sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from installer import prereqs  # noqa: E402
from installer.runner import Result, Runner  # noqa: E402
from installer.steps import Context, Options, Status  # noqa: E402
from installer.ui import Ui  # noqa: E402


class Fake(Runner):
    """Answers by full command line, then by program name; `sh` can optionally go to the real runner."""
    def __init__(self, answers, real_sh=False):
        self.answers, self.real_sh, self.calls = answers, real_sh, []

    def run(self, argv, *, changes=False, timeout=600, env=None):
        self.calls.append((argv, env))
        if self.real_sh and argv[0] == 'sh': return super().run(argv, timeout=timeout, env=env)
        return self.answers.get(' '.join(argv), self.answers.get(argv[0], Result(127, '', 'not found')))


GOOD = {'git': Result(0, 'git version 2.50.1', ''), 'python3': Result(0, 'Python 3.13.1', ''),
        'node': Result(0, 'v24.3.0', ''), 'claude': Result(0, '2.1.334 (Claude Code)', '')}
MISE_PY = {'mise which python': Result(0, '/m/python\n', ''), '/m/python': Result(0, 'Python 3.14.6', '')}
NOTE = 'Node.js 24 or newer was not found; it is optional (only two extra helpers need it).'


def ctx(run, env=None):
    return Context(Ui(True, False, out=lambda s: None), run, env or {}, Options())


class VersionTest(unittest.TestCase):
    def test_parse_version(self):
        self.assertEqual(prereqs.parse_version('Python 3.13.14'), (3, 13, 14))
        self.assertEqual(prereqs.parse_version('v26.5.0'), (26, 5, 0))
        self.assertEqual(prereqs.parse_version('2.1.334 (Claude Code)'), (2, 1, 334))
        self.assertIsNone(prereqs.parse_version('nonsense'))

    def test_python_too_old_is_missing(self):
        for v in ('Python 3.8.18', 'Python 3.7.3'):
            got = prereqs.check(Fake({**GOOD, 'python3': Result(0, v, '')}))
            self.assertIsNone(got['python'], v)

    def test_python_3_9_is_the_floor_and_present(self):
        self.assertEqual(prereqs.check(Fake({**GOOD, 'python3': Result(0, 'Python 3.9.0', '')}))['python'], (3, 9, 0))

    def test_store_stub_python_is_missing(self):
        stub = Result(9009, '', 'Python was not found; run without arguments to install from the Microsoft Store')
        got = prereqs.check(Fake({**GOOD, 'python3': stub, 'python': stub, 'py': stub}))
        self.assertIsNone(got['python'])

    def test_node_below_24_is_missing(self):
        self.assertIsNone(prereqs.check(Fake({**GOOD, 'node': Result(0, 'v22.1.0', '')}))['node'])
        self.assertEqual(prereqs.check(Fake(GOOD))['node'], (24, 3, 0))

    def test_mise_node_wins_over_an_older_one_first_on_path(self):
        # a Node installed for all users comes first on the Windows Path (seen on CI)
        fake = Fake({**GOOD, 'node': Result(0, 'v22.1.0', ''), 'mise': Result(0, '/m/node\n', ''),
                     '/m/node': Result(0, 'v24.1.0', '')})
        self.assertEqual(prereqs.find_node(fake), ('/m/node', (24, 1, 0)))
        self.assertEqual(prereqs.check(fake)['node'], (24, 1, 0))
        self.assertEqual(prereqs.find_node(Fake(GOOD)), ('node', (24, 3, 0)))  # no mise: node on PATH

    def test_mise_python_wins_over_an_older_one_first_on_path(self):
        # a Python installed for all users comes first on the Windows Path
        fake = Fake({**GOOD, 'python3': Result(0, 'Python 3.12.1', ''), 'python': Result(0, 'Python 3.12.1', ''),
                     'mise': Result(0, '/m/python\n', ''), '/m/python': Result(0, 'Python 3.14.0', '')})
        self.assertEqual(prereqs.find_python(fake), ('/m/python', (3, 14, 0)))
        self.assertEqual(prereqs.check(fake)['python'], (3, 14, 0))

    def test_find_python_falls_back_to_path_in_order_and_gives_none_when_too_old(self):
        self.assertEqual(prereqs.find_python(Fake(GOOD)), ('python3', (3, 13, 1)))
        self.assertEqual(prereqs.find_python(Fake({**GOOD, 'python3': Result(127, '', ''),
                                                   'py': Result(0, 'Python 3.14.0', '')})), ('py', (3, 14, 0)))
        self.assertIsNone(prereqs.find_python(Fake({**GOOD, 'python3': Result(0, 'Python 3.8.0', '')})))


class CandidatesTest(unittest.TestCase):
    def test_candidates_put_mise_first_only_when_it_answers(self):
        self.assertEqual(prereqs._candidates(Fake(GOOD), 'python'), ['python3', 'python', 'py'])
        self.assertEqual(prereqs._candidates(Fake({**GOOD, 'mise which python': Result(1, '/m/python', '')}), 'python'),
                         ['python3', 'python', 'py'])
        self.assertEqual(prereqs._candidates(Fake({**GOOD, **MISE_PY}), 'python'),
                         ['/m/python', 'python3', 'python', 'py'])


class OthersFoundTest(unittest.TestCase):
    def test_others_found_drops_chosen_and_repeats_in_candidate_order(self):
        answers = {**GOOD, **MISE_PY, 'python3': Result(0, 'Python 3.13.14', ''), 'python': Result(0, 'Python 3.13.14', '')}
        self.assertEqual(prereqs.others_found(Fake(answers), 'python', (3, 14, 6)), [(3, 13, 14)])

    def test_old_python_is_listed_because_there_is_no_minimum(self):
        run = Fake({**GOOD, 'python3': Result(0, 'Python 3.8.10', '')})
        self.assertEqual(prereqs.others_found(run, 'python', None), [(3, 8, 10)])

    def test_candidate_with_non_zero_exit_is_not_listed(self):
        run = Fake({**GOOD, 'python': Result(9009, 'Python 3.12.0', '')})
        self.assertEqual(prereqs.others_found(run, 'python', (3, 13, 1)), [])


class InUseMessageTest(unittest.TestCase):
    def message(self, answers):
        return prereqs.step_prereqs(ctx(Fake(answers))).message

    def test_success_lists_each_version_in_use(self):
        self.assertEqual(self.message(GOOD), 'In use: Git 2.50.1, Python 3.13.1 (Legion uses this one), '
                                             'Node 24.3.0, Claude Code 2.1.334.')

    def test_missing_node_has_no_node_part_and_keeps_the_note(self):
        self.assertEqual(self.message({**GOOD, 'node': Result(127, '', '')}),
                         'In use: Git 2.50.1, Python 3.13.1 (Legion uses this one), Claude Code 2.1.334. ' + NOTE)

    def test_old_node_on_path_is_listed_as_also_and_keeps_the_note(self):
        self.assertEqual(self.message({**GOOD, 'node': Result(0, 'v22.1.0', '')}),
                         'In use: Git 2.50.1, Python 3.13.1 (Legion uses this one), Claude Code 2.1.334. '
                         'Also on this computer: Node 22.1.0. ' + NOTE)

    def test_second_python_on_path_is_listed_as_also(self):
        answers = {**GOOD, **MISE_PY, 'python3': Result(0, 'Python 3.13.14', '')}
        self.assertEqual(self.message(answers),
                         'In use: Git 2.50.1, Python 3.14.6 (Legion uses this one), Node 24.3.0, Claude Code 2.1.334. '
                         'Also on this computer: Python 3.13.14.')

    def test_repeated_version_is_listed_once_and_chosen_version_is_not_listed(self):
        answers = {**GOOD, **MISE_PY, 'python3': Result(0, 'Python 3.14.6', ''),
                   'python': Result(0, 'Python 3.13.14', ''), 'py': Result(0, 'Python 3.13.14', '')}
        self.assertEqual(self.message(answers),
                         'In use: Git 2.50.1, Python 3.14.6 (Legion uses this one), Node 24.3.0, Claude Code 2.1.334. '
                         'Also on this computer: Python 3.13.14.')

    def test_chosen_version_alone_adds_no_also_line(self):
        answers = {**GOOD, **MISE_PY, 'python3': Result(0, 'Python 3.14.6', '')}
        self.assertNotIn('Also on this computer', self.message(answers))


class StepTest(unittest.TestCase):
    def test_all_present_is_already(self):
        self.assertEqual(prereqs.step_prereqs(ctx(Fake(GOOD))).status, Status.ALREADY)

    def test_missing_git_is_a_problem_with_how_to_fix(self):
        o = prereqs.step_prereqs(ctx(Fake({**GOOD, 'git': Result(127, '', '')})))
        self.assertEqual(o.status, Status.FAILED)
        for s in ('Git', 'install.ps1', 'install.sh'): self.assertIn(s, o.message)

    def test_missing_or_old_node_is_only_a_note(self):
        o = prereqs.step_prereqs(ctx(Fake({**GOOD, 'node': Result(0, 'v22.1.0', '')})))
        self.assertEqual(o.status, Status.ALREADY)
        self.assertIn('Node.js 24 or newer was not found', o.message)
        self.assertIn('optional', o.message)

    def test_step_says_what_skipping_node_costs(self):
        self.assertIn('(Node is optional: without it the memory and thinking helpers are skipped)', prereqs.STEP.why)

    def test_python_3_9_and_3_10_work_with_one_note_and_no_prompt(self):
        for v in ('3.9.18', '3.10.14'):
            run = Fake({**GOOD, 'python3': Result(0, f'Python {v}', '')})
            o = prereqs.step_prereqs(ctx(run))
            xy = '.'.join(v.split('.')[:2])
            self.assertEqual(o.status, Status.ALREADY)
            self.assertIn(f'Your Python {xy} works with Legion. Python 3.14 is recommended, because {xy} no longer '
                          'gets security fixes.', o.message)
            self.assertFalse([a for a, _ in run.calls if a[0] in ('npm', 'curl', 'bash', 'powershell', 'winget')])

    def test_python_3_11_and_newer_get_no_note(self):
        for v in ('3.11.9', '3.12.4', '3.14.0'):
            o = prereqs.step_prereqs(ctx(Fake({**GOOD, 'python3': Result(0, f'Python {v}', '')})))
            self.assertNotIn('recommended', o.message)

    def test_missing_claude_is_a_problem_with_how_to_fix(self):
        run = Fake({k: v for k, v in GOOD.items() if k != 'claude'})
        o = prereqs.step_prereqs(ctx(run))
        self.assertEqual(o.status, Status.FAILED)
        for s in ('install.ps1', 'install.sh', 'npm install -g @anthropic-ai/claude-code',
                  'https://code.claude.com/docs/en/setup'): self.assertIn(s, o.message)
        self.assertFalse([a for a, _ in run.calls if a[0] in ('npm', 'curl', 'bash', 'powershell')])  # installs nothing

    def test_python_below_3_9_is_a_problem(self):
        o = prereqs.step_prereqs(ctx(Fake({**GOOD, 'python3': Result(0, 'Python 3.8.10', '')})))
        self.assertEqual(o.status, Status.FAILED)
        self.assertIn('3.9 or newer', o.message)

    def test_no_pipe_to_shell_anywhere(self):
        text = (ROOT / 'installer' / 'prereqs.py').read_text(encoding='utf-8')
        for bad in ('| sh', '| iex', 'shell=True'): self.assertNotIn(bad, text)


class PlatformTest(unittest.TestCase):
    def test_each_kind(self):
        pk = prereqs.platform_kind
        self.assertEqual(pk({}, system='Windows'), 'windows')
        self.assertEqual(pk({}, system='Darwin'), 'macos')
        self.assertEqual(pk({}, 'Linux version 6.1 generic', 'Linux'), 'linux')
        self.assertEqual(pk({}, 'Linux version 5.15.0-microsoft-standard-WSL2', 'Linux'), 'wsl2')
        self.assertEqual(pk({'WSL_INTEROP': '/run/WSL/1_interop'}, 'Linux version 6.1', 'Linux'), 'wsl2')

    def test_wsl1_is_linux(self):
        self.assertEqual(prereqs.platform_kind({}, 'Linux version 4.4.0-19041-Microsoft', 'Linux'), 'linux')


if __name__ == '__main__':
    unittest.main()
