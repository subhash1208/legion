import sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from routing import table  # noqa: E402

H, S, O = 'claude-haiku-5-5', 'claude-sonnet-5-6', 'claude-opus-5-6'


class RoutingTest(unittest.TestCase):
    def test_pro_table(self):
        self.assertEqual(table('pro'), {
            'main': (S, 'high'),
            'implementer': (H, 'medium'), 'tester': (H, 'medium'), 'scribe': (H, 'medium'),
            'memory-updater': (H, 'medium'), 'researcher': (H, 'medium'),
            'reviewer': (O, 'medium'),
            'aws-derived': (S, 'medium'), 'plan-reviewer': (S, 'medium'),
        })

    def test_max_table(self):
        self.assertEqual(table('max'), {
            'main': (O, 'medium'),
            'implementer': (S, 'medium'), 'tester': (S, 'medium'),
            'memory-updater': (S, 'medium'), 'researcher': (S, 'medium'),
            'scribe': (H, 'medium'),
            'reviewer': (O, 'high'),
            'aws-derived': (S, 'high'), 'plan-reviewer': (O, 'high'),
        })

    def test_unknown_plan(self):
        for plan in ('free', '', 'Pro'):
            with self.assertRaises(ValueError):
                table(plan)


if __name__ == '__main__':
    unittest.main()
