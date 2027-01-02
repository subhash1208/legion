"""stack-selection asks for the problem only when the run's then_request does not already say what to build."""
import unittest
from pathlib import Path

from engine import graph

LIFE = Path(__file__).resolve().parents[1] / 'lifecycle'


class StackSelectionAsk(unittest.TestCase):
    def step2(self):
        text = graph.load_stages(LIFE)['stack-selection'].path.read_text(encoding='utf-8')
        return text[text.find('### Step 2'):text.find('### Step 3')]

    def test_step2_reads_then_request_before_it_asks(self):
        step = self.step2()
        self.assertIn('solis run status --json', step)
        self.assertIn('then_request', step)
        self.assertIn('solis run wait', step)
        self.assertLess(step.find('then_request'), step.find('solis run wait'))

    def test_step2_asks_only_when_nothing_says_what_to_build(self):
        step = self.step2()
        self.assertIn('only when', step)
        self.assertIn('then_request', step)


if __name__ == '__main__':
    unittest.main()
