import unittest

from engine import miniyaml
from engine.miniyaml import YamlError

AWS = """---
slug: requirements-analysis
phase: inception
execution: ALWAYS
condition: Always executes — depth scales with project complexity
lead_agent: aidlc-product-agent
support_agents: []
mode: inline
summary_confirmation: required
reviewer: aidlc-product-lead-agent
review_artifact: requirements
reviewer_max_iterations: 2
review_class: advisory
produces:
  - requirements
  - requirements-analysis-questions
optional_produces:
  - traceability
consumes:
  - artifact: intent-statement
    required: false
    cited: true
  - artifact: scope-document
    required: false
    cited: true
  - artifact: business-overview
    required: false
    conditional_on: brownfield
  - artifact: architecture
    required: false
    conditional_on: brownfield
  - artifact: code-structure
    required: false
    conditional_on: brownfield
  - artifact: team-practices
    required: false
requires_stage:
  - approval-handoff
  - reverse-engineering
sensors:
  - required-sections
  - upstream-coverage
scopes:
  - enterprise
  - feature
  - mvp
inputs: RE artifacts (if brownfield), authoritative project description (project-description utility)
outputs: requirements.md, traceability.json (Step 10: an `ids` list with one entry per FR and NFR ID) (under this stage's record dir, engine-resolved)
---

# Requirements Analysis
"""


class MiniYaml(unittest.TestCase):
    def test_round_trip(self):
        x = {
            'name': 'Zoë ☃',
            'stages': [{'slug': 'a', 'done': True, 'n': 3, 'notes': []}, {'slug': 'b', 'meta': {}}],
            'empty': [], 'none': None,
            'tricky': ['a: b', 'has # hash', '- dash', 'true', '123', 'null', ' pad ', '', "it's", 'x:', '[a]',
                       'a b', 'a b', 'a\x85b', 'a\x0bb', 'a\x0cb', 'a\x1cb', 'a\x1eb'],
            'nested': {'a': {'b': {'c': ['1', 2]}}, 'colon': 'k: v', 'text_true': 'true', 'text_num': '42'},
        }
        self.assertEqual(miniyaml.load(miniyaml.dump(x)), x)

    def test_aws_frontmatter(self):
        fm, body = miniyaml.frontmatter(AWS)
        self.assertEqual(fm['consumes'][2], {'artifact': 'business-overview', 'required': False, 'conditional_on': 'brownfield'})
        self.assertIn('(Step 10: an `ids` list', fm['outputs'])
        self.assertEqual((fm['support_agents'], fm['reviewer_max_iterations']), ([], 2))
        self.assertTrue(body.strip().startswith('# Requirements Analysis'))

    def test_bom(self):
        self.assertEqual(miniyaml.frontmatter('﻿---\na: 1\n---\nbody'), ({'a': 1}, 'body'))

    def test_flow_list_and_quotes(self):
        self.assertEqual(miniyaml.load("a: [x, 'y, z', \"w\"]\nb: ~\nc: 'it''s'\n"),
                         {'a': ['x', 'y, z', 'w'], 'b': None, 'c': "it's"})

    def test_rejects(self):
        for text, line in [('a:\n\tb: 1\n', 2), ('a: |\n  x\n', 1), ('a: 1\nb: 2\na: 3\n', 3),
                           ('a:\n  b: 1\n    c: 2\n', 3), ('a: &x 1\n', 1)]:
            with self.assertRaises(YamlError, msg=text) as cm:
                miniyaml.load(text)
            self.assertEqual(cm.exception.line_no, line, text)


if __name__ == '__main__':
    unittest.main()
