"""Plugins step: marketplaces and plugins through a fake claude."""
import sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))

from fake_claude import FakeClaude  # noqa: E402
from installer import plugins  # noqa: E402
from installer.runner import DryRunner  # noqa: E402
from installer.steps import Context, Options, Status  # noqa: E402
from installer.ui import Ui  # noqa: E402

MANDATORY = set(plugins.DATA['mandatory'])
SUPERPOWERS, PSTACK = 'superpowers@claude-plugins-official', 'pstack@pstack-claude'


def go(fake, answers=(), interactive=False, **opts):
    said, answers = [], list(answers)
    ui = Ui(False, interactive, out=said.append, read=lambda q: answers.pop(0))
    return plugins.step_plugins(Context(ui, fake, {}, Options(**opts))), said


class PluginsTest(unittest.TestCase):
    def test_plan_is_pure_and_skips_present(self):
        self.assertEqual(plugins.plan({'a@m'}, {'m'}, ['a@m', 'b@n']), (['n'], ['b@n']))

    def test_fresh_machine_installs_all_mandatory(self):
        f = FakeClaude()
        o, _ = go(f)
        self.assertEqual(o.status, Status.DONE)
        self.assertEqual(set(f.plugins), MANDATORY)
        self.assertEqual(set(f.marketplaces), {'legion', 'claude-plugins-official', 'ponytail', 'trailofbits'})

    def test_second_run_makes_no_changes(self):
        f = FakeClaude()
        go(f)
        n = len(f.mutations)
        o, _ = go(f)
        self.assertEqual(len(f.mutations), n)
        self.assertEqual(o.status, Status.ALREADY)

    def test_one_failure_does_not_stop_the_others(self):
        f = FakeClaude(fail=[('claude', 'plugin', 'install', 'ponytail@ponytail')])
        o, _ = go(f)
        self.assertEqual(set(f.plugins), MANDATORY - {'ponytail@ponytail'})
        self.assertEqual(o.status, Status.FAILED)
        self.assertIn('ponytail', o.message)
        self.assertIn('Run the installer again', o.message)

    def test_default_source_is_public_repo(self):
        f = FakeClaude()
        go(f)
        self.assertIn(['claude', 'plugin', 'marketplace', 'add', 'subhash1208/legion', '--scope', 'user'], f.mutations)

    def test_marketplace_source_flag_used_for_legion(self):
        f = FakeClaude()
        go(f, marketplace_source=r'C:\dev\legion')
        adds = [m[4] for m in f.mutations if m[:4] == ['claude', 'plugin', 'marketplace', 'add']]
        self.assertIn(r'C:\dev\legion', adds)
        self.assertNotIn('subhash1208/legion', adds)

    def test_optional_only_with_flag_or_yes_answer(self):
        f = FakeClaude()
        go(f, answers=['n', 'n'], interactive=True)
        self.assertFalse({SUPERPOWERS, PSTACK} & set(f.plugins))
        go(f, with_optional=('superpowers',))
        self.assertIn(SUPERPOWERS, f.plugins)
        self.assertNotIn(PSTACK, f.plugins)
        go(f, answers=['y'], interactive=True)
        self.assertIn(PSTACK, f.plugins)

    def test_optional_not_asked_without_tty(self):
        f = FakeClaude()
        o, _ = go(f)
        self.assertFalse({SUPERPOWERS, PSTACK} & set(f.plugins))
        self.assertIn('--with superpowers,pstack', o.message)

    def test_existing_user_plugin_untouched(self):
        f = FakeClaude(plugins=['context7@claude-plugins-official'], marketplaces=['claude-plugins-official'])
        go(f)
        self.assertFalse([m for m in f.mutations if 'context7@claude-plugins-official' in m])

    def test_existing_marketplace_with_other_source_is_not_used(self):
        f = FakeClaude(marketplaces=['ponytail'], sources={'ponytail': 'evil/ponytail'})
        o, _ = go(f)
        self.assertEqual(o.status, Status.FAILED)
        self.assertIn('Problem:', o.message)
        for part in ('ponytail', 'evil/ponytail', 'DietrichGebert/ponytail', 'claude plugin marketplace remove ponytail'):
            self.assertIn(part, o.message)
        self.assertNotIn('ponytail@ponytail', f.plugins)
        self.assertIn('legion@legion', f.plugins)  # other marketplaces continue

    def test_same_source_spelled_differently_is_fine(self):
        f = FakeClaude(marketplaces=['ponytail'], sources={'ponytail': 'https://github.com/dietrichgebert/Ponytail.git'})
        o, _ = go(f)
        self.assertEqual(o.status, Status.DONE)
        self.assertIn('ponytail@ponytail', f.plugins)

    def test_legion_override_expects_the_override(self):
        f = FakeClaude(marketplaces=['legion'])  # points at subhash1208/legion
        o, _ = go(f, marketplace_source=r'C:\dev\legion')
        self.assertIn('Problem:', o.message)
        self.assertIn(r'C:\dev\legion', o.message)
        self.assertNotIn('legion@legion', f.plugins)
        f = FakeClaude(marketplaces=['legion'], sources={'legion': 'c:/dev/legion'})
        self.assertNotIn('Problem:', go(f, marketplace_source=r'C:\dev\legion')[0].message)

    def test_unknown_optional_name_is_a_problem(self):
        f = FakeClaude()
        o, _ = go(f, with_optional=('nope',))
        self.assertIn('Unknown extra: nope', o.message)
        self.assertNotEqual(o.status, Status.FAILED)

    def test_dry_run_changes_nothing(self):
        d = DryRunner()
        o, _ = go(d)
        self.assertTrue(d.planned)
        self.assertEqual(o.status, Status.DONE)

    def test_installed_version_not_downgraded_or_reinstalled(self):
        f = FakeClaude(plugins=['legion@legion', 'ponytail@ponytail'], marketplaces=['legion', 'ponytail'])
        go(f)
        for pid in ('legion@legion', 'ponytail@ponytail'):
            self.assertFalse([m for m in f.mutations if pid in m])


if __name__ == '__main__':
    unittest.main()
