import tempfile
import unittest
from pathlib import Path

from engine import graph


def stage(root, phase, slug, lead='lead', mode='inline', requires=(), scopes=('feature',), reviewer=None, fname=None, iters=None):
    d = Path(root) / 'stages' / phase
    d.mkdir(parents=True, exist_ok=True)
    lines = ['---', f'slug: {slug}', f'lead_agent: {lead}', f'mode: {mode}']
    if reviewer:
        lines.append(f'reviewer: {reviewer}')
    if iters is not None:
        lines.append(f'reviewer_max_iterations: {iters}')
    lines += ['requires_stage:'] + [f'  - {r}' for r in requires] if requires else ['requires_stage: []']
    lines += ['scopes:'] + [f'  - {s}' for s in scopes] + ['---', 'body']
    (d / f'{fname or slug}.md').write_text('\n'.join(lines), encoding='utf-8')


class Graph(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()

    def test_plan_order(self):
        r = self.root
        stage(r, 'operation', 'ship')
        stage(r, 'inception', 'a-second', requires=['z-first'])
        stage(r, 'inception', 'z-first')
        stage(r, 'ideation', 'idea')
        stage(r, 'construction', 'build', requires=['a-second'])
        stage(r, 'construction', 'other', scopes=('bugfix',))
        self.assertEqual(graph.plan_for('feature', graph.load_stages(r)),
                         ['idea', 'z-first', 'a-second', 'build', 'ship'])

    def test_plan_ignores_requirements_outside_the_work_type(self):
        stage(self.root, 'inception', 'a', requires=['elsewhere'])
        stage(self.root, 'inception', 'elsewhere', scopes=('bugfix',))
        self.assertEqual(graph.plan_for('feature', graph.load_stages(self.root)), ['a'])

    def test_load_fields_and_work_types(self):
        stage(self.root, 'inception', 'a', reviewer='rev')
        s = graph.load_stages(self.root)['a']
        self.assertEqual((s.phase, s.lead, s.reviewer, s.scopes, s.summary_confirmation), ('inception', 'lead', 'rev', ['feature'], False))
        wt = Path(self.root) / 'work-types'
        wt.mkdir()
        (wt / 'feature.md').write_text('---\nname: feature\n---\nBuild a thing.\n', encoding='utf-8')
        self.assertEqual(graph.load_work_types(self.root)['feature'], {'name': 'feature', 'description': 'Build a thing.'})

    def test_problems(self):
        r = self.root
        stage(r, 'inception', 'bad-lead', lead='ghost')
        stage(r, 'inception', 'bad-rev', reviewer='ghost')
        stage(r, 'inception', 'bad-mode', mode='remote')
        stage(r, 'inception', 'orphan', scopes=('mystery',))
        stage(r, 'inception', 'c1', requires=['c2'])
        stage(r, 'inception', 'c2', requires=['c1'])
        stage(r, 'construction', 'dup', fname='one')
        stage(r, 'operation', 'dup', fname='two')
        found = '\n'.join(graph.problems(graph.load_stages(r), {'feature': {}}, {'lead'}))
        for needle in ["bad-lead: unknown lead role 'ghost'", "bad-rev: unknown reviewer role 'ghost'",
                       "bad-mode: mode must be", "work type 'mystery'", 'cycle among: c1, c2', 'duplicate slug: dup']:
            self.assertIn(needle, found)
        self.assertNotIn('bad-lead: mode', found)

    def test_reviewer_max_iterations(self):
        r = self.root
        stage(r, 'inception', 'none', reviewer='lead')
        stage(r, 'inception', 'two', reviewer='lead', iters=2)
        stage(r, 'inception', 'word', reviewer='lead', iters='two')
        stage(r, 'inception', 'frac', reviewer='lead', iters='2.5')
        stage(r, 'inception', 'zero', reviewer='lead', iters=0)
        stage(r, 'inception', 'yes', reviewer='lead', iters='true')
        stage(r, 'inception', 'norev')
        stages = graph.load_stages(r)
        self.assertEqual({k: s.reviewer_max_iterations for k, s in stages.items()},
                         {'none': 1, 'two': 2, 'word': 1, 'frac': 1, 'zero': 1, 'yes': 1, 'norev': None})
        found = '\n'.join(graph.problems(stages, {'feature': {}}, {'lead'}))
        for bad in ('word', 'frac', 'zero', 'yes'):
            self.assertIn(f'{bad}: reviewer_max_iterations must be a positive whole number', found)
        for ok in ('none', 'two', 'norev'):
            self.assertNotIn(f'{ok}: reviewer_max_iterations', found)

    def test_no_review_must_name_a_stage_of_the_work_type(self):
        stage(self.root, 'inception', 'a', scopes=('feature',))
        stage(self.root, 'inception', 'b', scopes=('bugfix',))
        wts = {'feature': {'no_review': ['a', 'b', 'ghost']}, 'bugfix': {}}
        found = '\n'.join(graph.problems(graph.load_stages(self.root), wts, {'lead'}))
        self.assertIn("feature: no_review names 'b', which is not a stage of this work type", found)
        self.assertIn("feature: no_review names 'ghost'", found)
        self.assertNotIn("names 'a'", found)

    def test_clean_graph_has_no_problems(self):
        stage(self.root, 'inception', 'a', reviewer='lead')
        self.assertEqual(graph.problems(graph.load_stages(self.root), {'feature': {}}, {'lead'}), [])

    def test_real_lifecycle_plans(self):
        root = Path(__file__).resolve().parent.parent
        life = root / 'lifecycle'
        stages = graph.load_stages(life)
        roles = {p.stem for p in (root / 'agent-templates').glob('*.md')} | {'conductor'}
        self.assertEqual(graph.problems(stages, graph.load_work_types(life), roles), [])
        self.assertEqual(graph.plan_for('setup', stages),
                         ['workspace-scaffold', 'workspace-detection', 'state-init', 'reverse-engineering',
                          'stack-selection', 'practices-discovery', 'skill-generation', 'tool-suggestions'])
        self.assertEqual(graph.plan_for('feature', stages),
                         ['workspace-scaffold', 'workspace-detection', 'state-init', 'intent-capture',
                          'market-research', 'feasibility', 'scope-definition', 'team-formation', 'rough-mockups',
                          'approval-handoff', 'reverse-engineering', 'practices-discovery', 'requirements-analysis',
                          'user-stories', 'refined-mockups', 'domain-design', 'units-generation', 'contract-design',
                          'delivery-planning', 'functional-design', 'nfr-requirements', 'nfr-design',
                          'infrastructure-design', 'code-generation', 'build-and-test', 'ci-pipeline', 'go-live-offer',
                          'hosting-choice', 'deploy-ready', 'go-live', 'watch-setup'])


if __name__ == '__main__':
    unittest.main()
