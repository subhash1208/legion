import unittest
from pathlib import Path

from engine import graph

ROOT = Path(__file__).resolve().parent.parent
LIFE = ROOT / 'lifecycle'
BANNED = ('bun ', '{{HARNESS_DIR}}', '{{INVOKE}}', 'aidlc-utility', 'aidlc-orchestrate', 'aidlc-state',
          'codekb', 'aidlc-docs', 'aidlc/spaces', '--scope ', '/aidlc', 'AIDLC_')


class LifecycleContent(unittest.TestCase):
    def test_graph_is_valid(self):
        roles = {p.stem for p in (ROOT / 'agent-templates').glob('*.md')} | {'conductor'}
        stages = graph.load_stages(LIFE)
        self.assertEqual(graph.problems(stages, graph.load_work_types(LIFE), roles), [])

    def test_every_work_type_has_a_plan(self):
        stages = graph.load_stages(LIFE)
        work_types = graph.load_work_types(LIFE)
        self.assertEqual(len(work_types), 12)
        for w in work_types:
            plan = graph.plan_for(w, stages)
            self.assertTrue(plan, w)
            for slug in plan:
                for req in stages[slug].requires_stage:
                    if req in plan:
                        self.assertLess(plan.index(req), plan.index(slug), f'{w}: {req} before {slug}')

    def test_36_stages_12_work_types_8_protocols(self):
        self.assertEqual(len(graph.load_stages(LIFE)), 36)
        self.assertEqual(len(graph.load_work_types(LIFE)), 12)
        self.assertEqual(len(list((LIFE / 'protocols').glob('*.md'))), 8)

    def test_setup_stages_say_how_they_finish(self):
        stages = graph.load_stages(LIFE)
        for slug in ('stack-selection', 'skill-generation', 'tool-suggestions'):
            text = stages[slug].path.read_text(encoding='utf-8')
            self.assertIn(f'legion run done {slug}', text, slug)
        skills = stages['skill-generation'].path.read_text(encoding='utf-8')
        self.assertIn('<!-- legion-skill:', skills)
        self.assertIn('legion setup install-skills', skills)
        self.assertIn('legion run approve install', stages['tool-suggestions'].path.read_text(encoding='utf-8'))
        self.assertIn('kind: brownfield', (LIFE / 'stages' / 'initialization' / 'workspace-detection.md').read_text(encoding='utf-8'))

    def test_no_engine_left(self):
        hits = []
        for d in (LIFE, ROOT / 'agent-templates', ROOT / 'skills' / 'run'):
            for p in d.rglob('*.md'):
                text = p.read_text(encoding='utf-8')
                hits += [f'{p.relative_to(ROOT).as_posix()}: {b!r}' for b in BANNED if b in text]
        self.assertEqual(hits, [])

    def test_produces_have_templates_that_exist(self):
        produced = {a for s in graph.load_stages(LIFE).values() for a in s.produces + s.optional_produces}
        templates = list((LIFE / 'templates').glob('*.md'))
        self.assertTrue(templates, 'lifecycle/templates is missing or empty')
        for t in templates:
            self.assertIn(t.stem, produced)
            self.assertIn('## ', t.read_text(encoding='utf-8'), t.name)

    def test_workspace_detection_writes_its_result(self):
        stage = graph.load_stages(LIFE)['workspace-detection']
        self.assertEqual(stage.produces, ['workspace-detection'])
        self.assertIn('workspace-detection.md', stage.path.read_text(encoding='utf-8'))

    def test_dropped_files_are_not_imported(self):
        import sys
        sys.path.insert(0, str(ROOT / 'tools'))
        import import_aidlc
        src = ROOT.parent / 'reference-repos' / 'aidlc-workflows'
        if not src.exists():
            self.skipTest('aidlc-workflows checkout not present')
        generated = {rel for rel, _ in import_aidlc.jobs(src)}
        self.assertTrue(import_aidlc.DROPPED)
        for rel in import_aidlc.DROPPED:
            self.assertNotIn(rel, generated)
            self.assertFalse((LIFE / rel).exists(), rel)

    def test_credits(self):
        text = (ROOT / 'docs' / 'credits.md').read_text(encoding='utf-8')
        for word in ('AWS AI-DLC', 'b79f4317188f597e4f43def9483647dcaa8e0a0f', 'MIT-0'):
            self.assertIn(word, text)


if __name__ == '__main__':
    unittest.main()
