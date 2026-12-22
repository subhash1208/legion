"""Stage text: every artifact the engine requires gets a "Not needed" line when empty, and performance-validation names its results file."""
import re, unittest
from pathlib import Path

from engine import graph

LIFE = Path(__file__).resolve().parents[1] / 'lifecycle'
# conditional artifacts only: the always-written ones (functional-spec, tech-stack-decisions, logical-components) are exempt
CONDITIONAL = {
    'nfr-requirements': ['performance-requirements', 'security-requirements', 'scalability-requirements',
                         'reliability-requirements', 'observability-requirements'],
    'nfr-design': ['performance-design', 'security-design', 'scalability-design', 'reliability-design',
                   'observability-design'],
    'functional-design': ['entities', 'rules'],
}
# the NFR stages write one file per category, and say so in one sentence rather than naming each file
CATEGORY_SUFFIX = {'nfr-requirements': '-requirements', 'nfr-design': '-design'}


def body(stage):
    return stage.path.read_text(encoding='utf-8').split('\n---\n', 1)[1]  # everything after the frontmatter


def covered(name, slug, text):
    """True when one sentence that holds "Not needed" names this artifact, or names its category."""
    for sentence in re.split(r'(?<=[.;])\s+', text):
        if '"Not needed' not in sentence:
            continue
        if f'{name}.md' in sentence:
            return True
        if 'category' in sentence and name.endswith(CATEGORY_SUFFIX.get(slug, '\0')):
            return True
    return False


class NotNeeded(unittest.TestCase):
    def test_each_conditional_artifact_has_a_not_needed_line(self):
        stages = graph.load_stages(LIFE)
        for slug, names in CONDITIONAL.items():
            self.assertTrue(set(names) <= set(stages[slug].produces), slug)  # the engine still requires them
            text = body(stages[slug])
            missing = [a for a in names if not covered(a, slug, text)]
            with self.subTest(stage=slug):
                self.assertEqual(missing, [], f'no "Not needed" sentence names: {missing}')

    def test_traceability_is_the_only_required_json_artifact(self):
        stages = graph.load_stages(LIFE)
        for slug in CONDITIONAL:
            json_names = [a for a in stages[slug].produces if graph.artifact_file(a).endswith('.json')]
            self.assertEqual(json_names, ['traceability'], slug)

    def test_performance_validation_names_load_test_results(self):
        stage = graph.load_stages(LIFE)['performance-validation']
        self.assertIn('load-test-results.md', body(stage))


if __name__ == '__main__':
    unittest.main()
